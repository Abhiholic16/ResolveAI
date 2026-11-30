"""Authorized lexical, vector and fused reads for reviewed synthetic evidence."""

from dataclasses import dataclass
import math
import re
from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, text

from app.ai_provider import EMBEDDING_FORMAT

RETRIEVAL_VERSION = "hybrid-v1"
DEFAULT_CANDIDATES = 20
DEFAULT_RRF_K = 60
DEFAULT_EVIDENCE_LIMIT = 5
Audience = Literal["employee", "staff"]
Mode = Literal["lexical", "vector", "hybrid"]
TERM_PATTERN = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*", re.IGNORECASE)


@dataclass(frozen=True)
class EvidenceScope:
    organization_id: UUID
    user_id: UUID
    audience: Audience
    queue_id: UUID | None = None


@dataclass(frozen=True)
class Citation:
    source_id: str
    version: int
    chunk_id: UUID


def exact_terms(value: str) -> list[str]:
    return sorted(set(TERM_PATTERN.findall(value.lower())))


ELIGIBLE = """
    SELECT c.*, d.kind, d.category, d.policy
    FROM evidence_documents d
    JOIN evidence_chunks c USING (organization_id, source_id, version)
    JOIN users u ON u.organization_id = d.organization_id AND u.id = :user_id AND u.active
    WHERE d.organization_id = :organization_id
      AND d.current AND d.revoked_at IS NULL
      AND ((:audience = 'employee' AND u.role = 'employee' AND d.policy = 'self_help')
        OR (:audience = 'staff' AND u.role = 'engineer' AND d.policy = 'staff_reference'
            AND (CAST(:queue_id AS uuid) IS NULL OR d.queue_id = :queue_id)
            AND EXISTS (
                SELECT 1 FROM grants g
                WHERE g.organization_id = d.organization_id AND g.user_id = u.id
                  AND g.queue_id = d.queue_id AND g.capability = 'queue.read'
                  AND g.revoked_at IS NULL AND g.valid_from <= statement_timestamp()
                  AND (g.expires_at IS NULL OR g.expires_at > statement_timestamp())
            )))
"""

CITATION_READ = text(f"""
    SELECT id, source_id, version, section_id, title, body, payload, kind, category, policy
    FROM ({ELIGIBLE}) eligible
    WHERE id = :chunk_id AND source_id = :source_id AND version = :version
""")

SEARCH = text(f"""
    WITH eligible AS MATERIALIZED ({ELIGIBLE}),
    query AS (
        SELECT websearch_to_tsquery('english', :query) AS terms,
               CAST(:exact AS text[]) AS exact
    ),
    lexical_scores AS (
        SELECT id, CASE WHEN exact_terms && exact THEN 1 ELSE 0 END AS exact_match,
               ts_rank_cd(search_text, terms) AS score
        FROM eligible CROSS JOIN query
        WHERE :mode <> 'vector' AND (search_text @@ terms OR exact_terms && exact)
        ORDER BY exact_match DESC, score DESC, id
        LIMIT :candidates
    ),
    vector_scores AS (
        SELECT c.id, e.embedding <=> CAST(:embedding AS vector(768)) AS distance
        FROM eligible c JOIN evidence_embeddings e ON e.chunk_id = c.id
        WHERE :mode <> 'lexical' AND CAST(:embedding AS vector(768)) IS NOT NULL
          AND e.model = :model AND e.format = :format
          AND e.dimensions = 768 AND e.content_hash = c.content_hash
        ORDER BY distance, c.id
        LIMIT :candidates
    ),
    ranks AS (
        SELECT id, row_number() OVER (ORDER BY exact_match DESC, score DESC, id) AS rank
        FROM lexical_scores
        UNION ALL
        SELECT id, row_number() OVER (ORDER BY distance, id) AS rank FROM vector_scores
    ),
    fused AS (
        SELECT id, sum(1.0 / (:rrf_k + rank)) AS rank_score FROM ranks GROUP BY id
    )
    SELECT c.id, c.source_id, c.version, c.section_id, c.title, c.body, c.payload,
           c.kind, c.category, c.policy
    FROM fused f JOIN eligible c USING (id)
    ORDER BY f.rank_score DESC, c.source_id, c.version, c.section_id, c.id
    LIMIT :limit
""")


def read_citation(connection: Connection, scope: EvidenceScope, citation: Citation):
    return connection.execute(CITATION_READ, vars(scope) | vars(citation)).mappings().one_or_none()


def unit_vector(values: list[float]) -> str:
    if len(values) != 768:
        raise ValueError("expected 768 dimensions")
    norm = math.hypot(*values)
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError("invalid embedding")
    return "[" + ",".join(str(value / norm) for value in values) + "]"


def search(
    connection: Connection,
    scope: EvidenceScope,
    query: str,
    *,
    mode: Mode = "hybrid",
    embedding: list[float] | None = None,
    model: str = "gemini-embedding-2",
    candidates: int = DEFAULT_CANDIDATES,
    rrf_k: int = DEFAULT_RRF_K,
    limit: int = DEFAULT_EVIDENCE_LIMIT,
):
    if not (1 <= limit <= candidates <= 40 and 1 <= rrf_k <= 120 and len(query) <= 2000):
        raise ValueError("invalid search settings")
    if mode not in ("lexical", "vector", "hybrid"):
        raise ValueError("invalid search mode")
    if mode == "vector" and embedding is None:
        raise ValueError("vector mode requires an embedding")
    terms = [term for term in exact_terms(query) if any(char.isdigit() for char in term)]
    params = vars(scope) | {
        "query": query,
        "exact": terms,
        "mode": mode,
        "embedding": unit_vector(embedding) if embedding is not None else None,
        "model": model,
        "format": EMBEDDING_FORMAT,
        "candidates": candidates,
        "rrf_k": rrf_k,
        "limit": limit,
    }
    rows = connection.execute(SEARCH, params).mappings().all()
    if len(rows) >= limit or mode == "vector":
        return rows

    # At most one wider lexical pass. Keep original ranks and match exact codes as before.
    query_terms = exact_terms(query)[:12]
    if len(query_terms) < 2:
        return rows
    expanded = connection.execute(SEARCH, params | {
        "mode": "lexical",
        "query": " OR ".join(f'"{term}"' for term in query_terms),
    }).mappings().all()
    unique = {row.id: row for row in [*rows, *expanded]}
    return list(unique.values())[:limit]
