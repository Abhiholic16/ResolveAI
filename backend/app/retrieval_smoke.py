"""Compare retrieval on known development queries with live Gemini embeddings."""

import json
from statistics import median
from time import monotonic

from app.ai_provider import GeminiProvider, SyntheticText
from app.database import make_engine
from app.evidence import Citation, EvidenceScope, read_citation, search
from app.seed_demo import SLUG, fixture_id
from app.settings import Settings

CASES = (
    ("Linden VPN LV-104 before the sign-in screen on a new network", "linden-vpn-guide"),
    ("Willow Sign-In WS-228 when an approval prompt has expired", "willow-sign-in-guide"),
    ("Juniper Mail JM-312 and no new messages in the desktop window", "juniper-mail-guide"),
    ("Cedar Sketch CS-417 while opening a project in read-only preview", "cedar-sketch-guide"),
)
MODES = ("lexical", "vector", "hybrid")


def summarize(observations):
    count = len(observations)
    hits = sum(rank is not None for rank, _, _, _ in observations)
    return {
        "n": count,
        "hits_at_5": hits,
        "recall_at_5": hits / count,
        "mrr_at_5_chunks": sum(1 / rank for rank, _, _, _ in observations if rank) / count,
        "search_median_ms": round(median(ms for _, ms, _, _ in observations), 2),
        "retrieved_citations_resolved": sum(valid for _, _, valid, _ in observations),
        "retrieved_citations_checked": sum(total for _, _, _, total in observations),
    }


def main():
    settings = Settings()
    provider = GeminiProvider(settings)
    engine = make_engine(settings)
    scope = EvidenceScope(fixture_id(SLUG), fixture_id("employee"), "employee")
    results = {mode: [] for mode in MODES}
    embedding_times = []
    try:
        vectors = []
        for query, _ in CASES:
            start = monotonic()
            vectors.append(provider.embed(SyntheticText(query), start + 21))
            embedding_times.append(round((monotonic() - start) * 1000, 2))

        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as db:
            with db.begin():
                for (query, gold), vector in zip(CASES, vectors, strict=True):
                    for mode in MODES:
                        start = monotonic()
                        ranked = search(
                            db, scope, query, mode=mode, model=settings.gemini_embedding_model,
                            embedding=None if mode == "lexical" else vector,
                        )
                        duration = (monotonic() - start) * 1000
                        versions = list(dict.fromkeys((row.source_id, row.version) for row in ranked))
                        expected = (gold, 1)
                        rank = versions.index(expected) + 1 if expected in versions else None
                        checks = [
                            read_citation(db, scope, Citation(row.source_id, row.version, row.id)) is not None
                            for row in ranked
                        ]
                        results[mode].append((rank, duration, sum(checks), len(checks)))

        print(json.dumps({
            "run": "development-smoke",
            "embedding_mode": "live",
            "embedding_ms": embedding_times,
            "modes": {mode: summarize(observations) for mode, observations in results.items()},
        }))
    finally:
        provider.close()
        engine.dispose()


if __name__ == "__main__":
    main()
