"""Import reviewed fictional evidence and backfill selected embedding versions."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError, model_validator
from sqlalchemy import Connection, Engine, text

from app.ai_provider import EMBEDDING_FORMAT, GeminiProvider, Provider, ProviderError, SyntheticText
from app.applicability import Applicability
from app.database import make_engine
from app.evidence import exact_terms, unit_vector
from app.settings import Settings

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
Category = Literal["connectivity", "identity_access", "email_collaboration", "software_apps", "unknown"]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    heading: ShortText
    paragraphs: list[Body] = Field(min_length=1, max_length=40)
    applicability: Applicability | None = None


class Outcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root_cause: Body
    resolution: Body
    observed_outcome: Body


class EvidenceDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: Identifier
    version: int = Field(ge=1, le=100000)
    title: ShortText
    category: Category
    kind: Literal["kb", "historical"]
    policy: Literal["self_help", "staff_reference", "blocked"]
    provenance: Literal["reviewed-fictional", "ticket-history", "reviewed-article"]
    queue: Identifier | None = None
    sections: list[Section] = Field(default_factory=list, max_length=40)
    problem: Body | None = None
    outcome: Outcome | None = None

    @model_validator(mode="after")
    def check_shape(self):
        if self.kind == "kb":
            if not self.sections or self.problem or self.outcome:
                raise ValueError("KB needs sections only")
            if len({section.id for section in self.sections}) != len(self.sections):
                raise ValueError("duplicate section ID")
        elif self.sections or not self.problem or not self.outcome:
            raise ValueError("historical cases need problem and outcome")
        if self.policy == "self_help" and (self.kind != "kb" or self.queue):
            raise ValueError("self-help policy requires a public KB article")
        if self.policy == "staff_reference" and not self.queue:
            raise ValueError("staff references require a queue")
        SyntheticText(self.title)
        for section in self.sections:
            if section.applicability:
                if self.policy != "self_help" or self.category == "unknown":
                    raise ValueError("action approval requires categorized employee knowledge")
                if len(list(section_chunks(section.paragraphs))) != 1:
                    raise ValueError("an approved procedure must fit in one complete chunk")
                if any(ref.source_id == self.source_id and ref.section_id == f"{section.id}:1"
                       for ref in section.applicability.supporting_sections):
                    raise ValueError("an approved procedure cannot cite itself as support")
                SyntheticText(section.applicability.model_dump_json())
            SyntheticText(section.heading)
            for paragraph in section.paragraphs:
                SyntheticText(paragraph)
        if self.problem:
            SyntheticText(self.problem)
        if self.outcome:
            for value in self.outcome.model_dump().values():
                SyntheticText(value)
        return self


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


CHUNK_TOKEN_PATTERN = re.compile(r"[\w]+|[^\w\s]")
CHUNK_TARGET_TOKENS = 450
CHUNK_MAX_TOKENS = 800
CHUNK_OVERLAP_TOKENS = 50


def chunk_token_count(value: str) -> int:
    """Count words and punctuation with a deterministic local tokenizer."""
    return len(CHUNK_TOKEN_PATTERN.findall(value))


def section_chunks(paragraphs: list[str]):
    pending: list[str] = []
    pending_tokens = 0
    for paragraph in paragraphs:
        tokens = chunk_token_count(paragraph)
        if tokens > CHUNK_MAX_TOKENS:
            raise ValueError("split overlong KB paragraphs at a procedure boundary")
        if pending and pending_tokens + tokens > CHUNK_TARGET_TOKENS:
            yield "\n\n".join(pending)
            overlap = pending[-1]
            overlap_tokens = chunk_token_count(overlap)
            if overlap_tokens <= CHUNK_OVERLAP_TOKENS and overlap_tokens + tokens <= CHUNK_TARGET_TOKENS:
                pending = [overlap]
                pending_tokens = overlap_tokens
            else:
                pending = []
                pending_tokens = 0
        pending.append(paragraph)
        pending_tokens += tokens
    if pending:
        yield "\n\n".join(pending)


def document_chunks(document: EvidenceDocument):
    if document.kind == "historical":
        yield "case", document.title, document.problem, document.outcome.model_dump()
        return
    for section in document.sections:
        for index, body in enumerate(section_chunks(section.paragraphs), 1):
            payload = {"applicability": approval_contents(section.applicability.model_dump())} if section.applicability else {}
            yield f"{section.id}:{index}", f"{document.title} — {section.heading}", body, payload


def approval_contents(metadata):
    # Adding an empty optional field must preserve existing immutable version hashes.
    if not metadata["supporting_sections"]:
        del metadata["supporting_sections"]
    return metadata


def ingest(connection: Connection, organization: str, documents: list[EvidenceDocument], *, activate=True) -> int:
    organization_id = connection.execute(text(
        "SELECT id FROM organizations WHERE slug=:slug FOR UPDATE"
    ), {"slug": organization}).scalar_one()
    inserted = 0
    for document in sorted(documents, key=lambda item: (item.source_id, -item.version)):
        scope = {
            "organization_id": organization_id, "source_id": document.source_id,
            "version": document.version,
        }
        content = document.model_dump(mode="json")
        for section in content["sections"]:
            if section["applicability"] is None:
                del section["applicability"]
            else:
                approval_contents(section["applicability"])
        content_hash = digest(content)
        existing = connection.execute(text("""
            SELECT content_hash FROM evidence_documents
            WHERE organization_id=:organization_id AND source_id=:source_id AND version=:version
        """), scope).scalar_one_or_none()
        if existing is not None:
            if existing != content_hash:
                raise ValueError(f"immutable evidence version changed: {document.source_id}")
            continue

        queue_id = None
        if document.queue:
            queue_id = connection.execute(text("""
                SELECT id FROM queues WHERE organization_id=:organization_id AND slug=:queue
            """), scope | {"queue": document.queue}).scalar_one()

        highest = connection.scalar(text("""
            SELECT max(version) FROM evidence_documents
            WHERE organization_id=:organization_id AND source_id=:source_id
        """), scope)
        current = activate and (highest is None or document.version > highest)
        if current:
            connection.execute(text("""
                UPDATE evidence_documents SET current=false
                WHERE organization_id=:organization_id AND source_id=:source_id AND current
            """), scope)
        connection.execute(text("""
            INSERT INTO evidence_documents
                (organization_id, source_id, version, kind, category, title,
                 queue_id, policy, provenance, content_hash, current)
            VALUES (:organization_id, :source_id, :version, :kind, :category, :title,
                    :queue_id, :policy, :provenance, :content_hash, :current)
        """), document.model_dump() | scope | {
            "queue_id": queue_id, "content_hash": content_hash, "current": current,
        })
        for section_id, title, body, payload in document_chunks(document):
            chunk_id = uuid5(
                NAMESPACE_URL, f"resolveai/{organization_id}/{document.source_id}/{document.version}/{section_id}"
            )
            connection.execute(text("""
                INSERT INTO evidence_chunks
                    (id, organization_id, source_id, version, section_id, title, body,
                     payload, exact_terms, content_hash)
                VALUES (:id, :organization_id, :source_id, :version, :section_id, :title, :body,
                        CAST(:payload AS jsonb), :exact_terms, :content_hash)
            """), scope | {
                "id": chunk_id, "section_id": section_id, "title": title, "body": body,
                "payload": json.dumps(payload), "exact_terms": exact_terms(title + " " + body),
                "content_hash": digest([title, body]),
            })
        inserted += 1
    return inserted


def backfill(engine: Engine, organization: str, provider: Provider, model: str, limit: int) -> int:
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT c.id, c.title, c.body, c.content_hash
            FROM evidence_chunks c JOIN evidence_documents d USING (organization_id, source_id, version)
            JOIN organizations o ON o.id=d.organization_id
            LEFT JOIN evidence_embeddings e ON e.chunk_id=c.id AND e.model=:model
                AND e.format=:format AND e.dimensions=768 AND e.content_hash=c.content_hash
            WHERE o.slug=:organization AND d.current AND d.revoked_at IS NULL
              AND d.policy <> 'blocked' AND e.chunk_id IS NULL
            ORDER BY c.id LIMIT :limit
        """), {"organization": organization, "model": model, "format": EMBEDDING_FORMAT, "limit": limit}
        ).mappings().all()
    written = 0
    for row in rows:
        with engine.connect() as connection:
            eligible = connection.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM evidence_chunks c
                    JOIN evidence_documents d USING (organization_id, source_id, version)
                    WHERE c.id=:id AND c.content_hash=:content_hash AND d.current
                      AND d.revoked_at IS NULL AND d.policy <> 'blocked'
                )
            """), dict(row))
        if not eligible:
            continue
        embedding = provider.embed(SyntheticText(row.body), monotonic() + 21, title=row.title)
        with engine.begin() as connection:
            written += connection.execute(text("""
                INSERT INTO evidence_embeddings (chunk_id, model, format, dimensions, content_hash, embedding)
                SELECT c.id, :model, :format, 768, c.content_hash, CAST(:embedding AS vector(768))
                FROM evidence_chunks c JOIN evidence_documents d USING (organization_id, source_id, version)
                WHERE c.id=:id AND c.content_hash=:content_hash AND d.current
                  AND d.revoked_at IS NULL AND d.policy <> 'blocked'
                ON CONFLICT (chunk_id, model, format, dimensions) DO UPDATE
                SET embedding=EXCLUDED.embedding, content_hash=EXCLUDED.content_hash
                WHERE evidence_embeddings.content_hash <> EXCLUDED.content_hash
            """), dict(row) | {
                "model": model, "format": EMBEDDING_FORMAT, "embedding": unit_vector(embedding),
            }).rowcount
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization", required=True)
    parser.add_argument("--import-file", type=Path)
    parser.add_argument("--backfill", type=int, choices=range(1, 501), metavar="1-500")
    args = parser.parse_args()
    if not (args.import_file or args.backfill):
        parser.error("provide --import-file or --backfill")
    settings = Settings()
    engine = make_engine(settings)
    try:
        if args.import_file:
            try:
                documents = TypeAdapter(list[EvidenceDocument]).validate_json(args.import_file.read_bytes())
            except (ValidationError, ProviderError):
                parser.error("evidence file failed schema or synthetic content validation")
            with engine.begin() as connection:
                inserted = ingest(connection, args.organization, documents)
            print(f"Imported {inserted} evidence versions")
        if args.backfill:
            provider = GeminiProvider(settings)
            try:
                written = backfill(engine, args.organization, provider, settings.gemini_embedding_model, args.backfill)
            finally:
                provider.close()
            print(f"Backfilled {written} embeddings")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
