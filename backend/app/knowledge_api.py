"""Review and confirmation commands for the knowledge lifecycle."""
import json
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai_provider import GeminiProvider, ProviderError, SyntheticText
from app.evidence import EvidenceScope, search
from app.evidence_ingest import EvidenceDocument, ingest
from app.ticket_api import authorized, conflict, execute, fail, forbidden, missing, ticket

router = APIRouter(prefix="/api/v1/knowledge")


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: bool
    expected_version: int


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int
    action: Literal["save", "approve", "reject", "withdraw"]
    document: dict | None = None


def require_review(principal):
    if principal.actor.role not in {"engineer", "admin"} or not principal.allows("knowledge.review"):
        forbidden()
    return principal.actor.organization_id


def latest_case(db, ticket_id):
    return execute(db, """
        SELECT c.* FROM knowledge_cases c JOIN domain_events e ON e.id=c.event_id
        WHERE c.ticket_id=:ticket ORDER BY e.row_version DESC LIMIT 1
    """, ticket=ticket_id).mappings().one_or_none()


@router.post("/tickets/{id}/confirmation")
def confirm_resolution(id: UUID, payload: Confirmation, request: Request):
    with authorized(request, write=True) as (db, principal):
        if principal.actor.role != "employee":
            forbidden()
        row = ticket(db, principal, id, lock=True)
        case = latest_case(db, id)
        if row["status"] not in {"resolved", "closed"} or not case or case["outcome"] == "reopened":
            conflict("There is no current engineer resolution to confirm.")
        outcome = "confirmed" if payload.confirmed else "unsuccessful"
        if case["outcome"] == outcome:
            return {"outcome": outcome}
        if case["outcome"] != "unconfirmed" or row["row_version"] != payload.expected_version:
            conflict("The resolution has changed. Reload its current status.")
        execute(db, """UPDATE knowledge_cases SET outcome=:outcome, confirmed_at=now(),
            indexed_at=NULL, due_at=now(), lease=NULL WHERE event_id=:event""",
                outcome=outcome, event=case["event_id"])
        execute(db, """UPDATE evidence_documents SET current=false, revoked_at=now()
            WHERE organization_id=:org AND source_id=:source AND current""",
                org=row["organization_id"], source=f"case-{id.hex}")
        return {"outcome": outcome}


@router.get("/tickets/{id}/history")
def related_history(id: UUID, request: Request):
    with authorized(request) as (db, principal):
        row = ticket(db, principal, id)
        if principal.actor.role != "engineer" or not row["queue_id"]:
            forbidden()
        query = row["description"][:2000]
        slug = execute(db, "SELECT slug FROM organizations WHERE id=:org",
                       org=principal.actor.organization_id).scalar_one()
    settings = request.app.state.settings
    embedding = None
    if (settings.synthetic_knowledge_learning_enabled and settings.gemini_api_key
            and settings.auth_organization == slug):
        provider = None
        try:
            provider = GeminiProvider(settings)
            embedding = provider.embed(SyntheticText(query), monotonic() + 5)
        except ProviderError:
            pass
        finally:
            if provider:
                provider.close()
    with authorized(request) as (db, principal):
        row = ticket(db, principal, id)
        if principal.actor.role != "engineer" or not row["queue_id"]:
            forbidden()
        scope = EvidenceScope(principal.actor.organization_id, principal.actor.id, "staff", row["queue_id"])
        found = search(db, scope, query, embedding=embedding, model=settings.gemini_embedding_model)
        return {"mode": "hybrid" if embedding else "lexical",
                "cases": [dict(item) for item in found if item.kind == "historical"]}


@router.get("")
def workspace(request: Request, query: str = ""):
    with authorized(request) as (db, principal):
        org = require_review(principal)
        params = dict(org=org, query=f"%{query[:200]}%")
        articles = execute(db, """SELECT d.source_id, d.version, d.title, d.category, d.current, d.revoked_at,
                (SELECT string_agg(c.body,E'\n\n' ORDER BY c.section_id) FROM evidence_chunks c
                 WHERE c.organization_id=d.organization_id AND c.source_id=d.source_id AND c.version=d.version) AS content
            FROM evidence_documents d WHERE organization_id=:org AND kind='kb' AND policy='self_help'
              AND title ILIKE :query ORDER BY source_id,version DESC LIMIT 200""", **params).mappings()
        drafts = execute(db, """SELECT d.*, t.reference,
              t.id AS ticket_id,
              (SELECT string_agg(c.body, E'\n\n' ORDER BY c.section_id)
                FROM evidence_chunks c WHERE c.organization_id=d.organization_id
                  AND c.source_id=d.source_id AND c.version=d.base_version) AS previous_content
            FROM knowledge_drafts d LEFT JOIN knowledge_cases k ON k.event_id=d.case_event
              LEFT JOIN tickets t ON t.id=k.ticket_id
            WHERE d.organization_id=:org AND d.document->>'title' ILIKE :query
              AND (d.case_event IS NULL OR (k.queue_id=ANY(CAST(:queues AS uuid[]))
                    AND t.queue_id=ANY(CAST(:queues AS uuid[]))))
            ORDER BY d.created_at DESC LIMIT 100""",
                **params, queues=[g.queue_id for g in principal.grants
                                                  if principal.actor.role == "engineer"
                                                  and g.capability == "queue.read"]).mappings()
        return {"articles": list(articles), "drafts": list(drafts)}


def record(db, org, draft, actor, action):
    execute(db, """INSERT INTO knowledge_audit (organization_id,draft_id,actor_id,action)
        VALUES (:org,:draft,:actor,:action)""", org=org, draft=draft, actor=actor, action=action)


def document_for(payload, source_id, version):
    try:
        document = EvidenceDocument.model_validate(payload | {
            "source_id": source_id, "version": version, "kind": "kb", "policy": "self_help",
            "provenance": "reviewed-article", "queue": None, "problem": None, "outcome": None,
        })
    except (ValidationError, ValueError, ProviderError):
        fail(422, "invalid_document", "Check the article content and applicability fields.")
    return document


@router.post("")
def new_draft(request: Request, document: dict, source_id: str | None = None):
    with authorized(request, write=True) as (db, principal):
        org = require_review(principal)
        id = uuid4()
        base = None
        if source_id:
            base = execute(db, """SELECT version FROM evidence_documents
                WHERE organization_id=:org AND source_id=:source AND current AND kind='kb'
                AND policy='self_help' AND revoked_at IS NULL""", org=org, source=source_id).scalar()
            if base is None:
                missing()
        source = source_id or f"article-{id.hex}"
        verified = document_for(document, source, (base or 0) + 1)
        execute(db, """INSERT INTO knowledge_drafts(id,organization_id,source_id,base_version,document)
            VALUES (:id,:org,:source,:base,CAST(:document AS jsonb))""",
                id=id, org=org, source=source, base=base, document=verified.model_dump_json())
        record(db, org, id, principal.actor.id, "created")
        return {"id": id}


@router.post("/{id}")
def review(id: UUID, payload: Review, request: Request):
    with authorized(request, write=True) as (db, principal):
        org = require_review(principal)
        row = execute(db, """SELECT * FROM knowledge_drafts
            WHERE id=:id AND organization_id=:org FOR UPDATE""", id=id, org=org).mappings().one_or_none()
        if not row:
            missing()
        if row["case_event"]:
            source_case = execute(db, "SELECT ticket_id,queue_id FROM knowledge_cases WHERE event_id=:event",
                                  event=row["case_event"]).mappings().one()
            if principal.actor.role != "engineer" or not principal.allows("queue.read", source_case["queue_id"]):
                missing()
            ticket(db, principal, source_case["ticket_id"], lock=True)
        if row["revision"] != payload.revision:
            conflict("This draft changed. Reload it before reviewing.")
        valid = row["status"] in {"published", "indexing"} if payload.action == "withdraw" else row["status"] == "draft"
        if not valid:
            conflict("This review action is unavailable.")
        document = row["document"]
        params = dict(id=id, org=org, source=row["source_id"], version=row["version"])
        if payload.action == "withdraw":
            execute(db, """UPDATE evidence_documents SET current=false,revoked_at=now()
                WHERE organization_id=:org AND source_id=:source AND version=:version""", **params)
            state = "withdrawn"
        elif payload.action == "reject":
            state = "rejected"
        else:
            if payload.document is not None:
                document = payload.document
            state = "draft"
            if payload.action == "approve":
                current = execute(db, """SELECT version FROM evidence_documents
                    WHERE organization_id=:org AND source_id=:source AND current""", **params).scalar()
                if current != row["base_version"] or execute(db, """SELECT 1 FROM knowledge_drafts
                        WHERE organization_id=:org AND source_id=:source AND status='indexing'""", **params).scalar():
                    conflict("The published article changed or has another version indexing.")
                if row["case_event"] and execute(db, """SELECT outcome FROM knowledge_cases
                        WHERE event_id=:event""", event=row["case_event"]).scalar() != "confirmed":
                    conflict("The source resolution is no longer confirmed.")
                params["version"] = 1 + (execute(db, """SELECT max(version) FROM evidence_documents
                    WHERE organization_id=:org AND source_id=:source""", **params).scalar() or 0)
                state = "indexing"
            verified = document_for(document, row["source_id"], params["version"] or (row["base_version"] or 0) + 1)
            document = verified.model_dump(mode="json")
            if state == "indexing":
                slug = execute(db, "SELECT slug FROM organizations WHERE id=:org", org=org).scalar_one()
                ingest(db, slug, [verified], activate=False)
        execute(db, """UPDATE knowledge_drafts SET status=:status, version=:version,
            document=CAST(:document AS jsonb), revision=revision+1, lease=NULL, due_at=now()
            WHERE id=:id AND organization_id=:org""", **params, status=state, document=json.dumps(document))
        record(db, org, id, principal.actor.id, payload.action)
        return {"status": state}
