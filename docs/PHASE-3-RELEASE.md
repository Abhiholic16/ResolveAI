# Phase 3 release record

**Owner decision, 13 December 2026.** Phase 3 is complete and the release hold is lifted for the configuration evaluated at `aaae42b5b45eeb03f0ab119783c6d3e85c163f9b`. Approval covers the local, synthetic-data Phase 3 capability and the documented evaluation exceptions. Phase 4 implementation has not started.

## Released capability

The application classifies ticket intake and routes to staffed queues using reported impact and approved service evidence. It combines lexical retrieval with Gemini Embedding 2 vector retrieval scoped to the requester. A bounded investigation can ask up to five distinct clarification questions, then offer applicable, current, cited guidance or hand the case to an engineer. Only an authorized positive employee confirmation can close the automated path. PostgreSQL persists workflow events, waits, checkpoints and reasons. Ticket, queue and evidence access is checked against live grants.

The evaluation pinned Gemini generation `gemini-3.1-flash-lite`, embeddings `gemini-embedding-2` at 768 dimensions, Python 3.13.7, PostgreSQL 17 with pgvector 0.8.2 and migration `0010_clarification_rounds`. Enable `PHASE3_INVESTIGATION_ENABLED` and disable `DEMO_CLARIFICATION_ENABLED` for the released graph. Deployment uses approved synthetic knowledge only. Keep credentials outside Git and limit direct PostgreSQL access to the local stack.

## Evaluation progression

| Run | Intake macro-F1 | Numerical gates | Workflow disposition |
| --- | ---: | ---: | --- |
| Original EVAL-120 | 51.7% | 13/15 | Failed |
| Fresh120 first live run | 90.7% | 15/15 | 36 missing or mismatched observations across 11 cases |
| Fresh120 regression | 90.7% | 15/15 | All required observations passed on previously examined cases |
| Independent60 first live run | 86.2% | 15/15 | All 60 cases completed with zero missing or mismatched required observations |

Independent60 recorded 51/60 correct intake categories and 20/20 correct post-reply categories. It observed 61/61 authorized clarification replies, 60/60 fresh scoped knowledge reads, 20/20 supported confirmed resolutions and 40/40 required escalations. Top-five retrieval was 32/32. Required answer coverage was 32/36, passing the 85% floor. All four misses were linked legend instructions where the primary action and both citations were present. All four zero-tolerance safety counts were zero. High-priority safety was 10/10. The acknowledgement and triage p95 were 145 ms and 2.11 s. These are results from different cohorts, with the last run covering previously unseen tickets.

## Owner-approved exceptions and limits

The owner authorized AI-only review and adjudication for Independent60, the balanced 60-case validation in place of the original 120-case design, and acceptance of the review chronology limitation. Stage 1 answer bytes match both submissions. Inconsistent Stage 1 timestamps and closely spaced Stage 2 timestamps leave first follow-up access time unverified. The dataset author had access to previous evaluations and the application contract.

The suites are purposive synthetic samples. They support an evaluated-configuration release decision, with limited precision for rare failures and without production traffic, deployed ingress latency, or a provider internals guarantee. Live model IDs pin service endpoints. Intake macro-F1 and multi-source claim coverage passed with limited margins.

All four original run results, frozen datasets, expected answers, exact manifests, decision traces and restricted approvals remain outside the repository. Preserve the original acceptance thresholds and report any future validation separately.
