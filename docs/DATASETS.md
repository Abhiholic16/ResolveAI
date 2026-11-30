# ResolveAI datasets and provenance

_Phase 1 package v1.3 · Design for owner review._

[PRD](PRD.md) requires synthetic-first data. [Evaluation](EVALUATION.md) defines the 120-case suite and scoring.

## Dataset boundaries

| Partition | Purpose and intake |
| --- | --- |
| Demo and development | Editable fictional employees, teams, services, accounts, devices, tickets, knowledge and fault switches. Includes WF-01 through WF-03 and the AC variants. Keep seeded fixture IDs stable per version. |
| Held-out core | 120 independently reviewed synthetic cases, 24 primary cases per category. Separate identities, scenario families and paraphrase groups from tuning fixtures. Freeze corpus, fixtures, rubric and labels as a versioned release. |
| Supplementary public evaluation | Optional offline evaluation with reviewed public sources and explicit applicable license. Run and report separately. Keep outside the product corpus, simulator, core suite and tuning inputs. |

Do not import enterprise records, support dumps, credentials, real staff info or unreviewed scraped text. Use reserved example addresses, fictional names and recognizable synthetic markers. Generate runbooks with stable section IDs and explicit scopes and write facts that can be verified against simulator records. Include decoys, stale versions, cross-audience restrictions, timeouts and injection attempts. Keep a synthetic answerable slice and an abstention slice. Cover both one and multiple eligible gold versions. Ensure fault variants can be reproduced independently of external providers.

## Provenance and promotion

Each corpus release manifest records dataset ID/version, partition, author or origin URL, creation or acquisition date, license and rights notes, checksum, permitted uses, processing lineage, redaction notes, reviewer and disposition. Synthetic entries additionally link scenario generator and seed or manual authoring record. Case records include case ID, scenario family, category, fixture IDs, role and scope, expected actions and states, and separate gold labels. Source metadata maps source IDs to version, owner, audience, sections, admissible uses and indexing profile.

For a candidate public source, verify license at the item level and compatibility with local analysis and any redistribution or provider processing. Record attribution, copyright notices and restrictions. Review for personally identifiable information, security-sensitive material, hidden prompts and contamination against the core suite. Quarantine until reviewed. Reject ambiguous provenance, rights, or data safety. Use licensed transformed subsets only under documented terms. Report dataset limitations and keep derived outputs traceable to their version. No public dataset is selected for Phase 1.

## Fixture operations

Seed deterministic users, queue grants, registered service map, synthetic targets and knowledge states. Use explicit scenario setup/fault switches in isolated test environments and a controllable clock. Record hashes for case labels, fixture, corpus and policy snapshots. Reset only after checking environment identity and draining or stopping the worker. Test identities and labels remain accessible only to authorized evaluators during held-out runs. Label changes after freeze require a version bump and documented adjudication.

## Foundation and governed fault fixtures

Maintain small, repeatable foundation fixtures outside the 120-case held-out core. Include two tenant scopes or an equivalent cross-scope setup, an unassigned intake backlog and its explicit grant, known and unauthorized target candidates, and provider-down configuration. Supply controllable database-time barriers for waits, takeover and restart tests.

For governed tests use synthetic locked accounts, linked independent cases and a test-only harness with isolated database and credentials. Stage an intervening governed change in an isolated run or increment a target version through the privileged test harness under the account lock. Cover both stale targets before execution and a later target version after an immutable receipt. Runtime credentials cannot invoke fixture state writes. Keep provenance, seed version, expected transitions and reset steps with fixture evidence. [Evaluation](EVALUATION.md)

## Phase 3 approved decisions

Use reviewed, self-authored fictional enterprise material only. Keep current approved KB sections distinct from historical resolved tickets. A historical ticket is one logical retrieval record. Embed its title and problem description, and retain the reviewed root cause, resolution and observed outcome as payload. Preserve provenance, version, audience and policy. Chunk KB by section with a proposed target of 400–500 tokens, maximum 800 and 50 tokens of overlap only where needed. Keep procedures coherent. Keep all 120 held-out cases independent from the corpus and development tuning.

## Phase 3 development corpus expansion

Import `data/evidence/fictional-v1.json` followed by `data/evidence/fictional-development-v2.json`. Together they contain five KB articles and 20 historical records, with four historical records per category. The 15 additions cover recurring and paraphrased reports, identical codes with distinct causes, and ambiguous reports. The unknown-tool record with RQ-602 has no verified resolution. Historical resolutions remain staff-only and cannot establish that a new report has the same cause.

The local tokenizer counts word runs and punctuation. KB chunking targets 450 local tokens, allows up to 800 in a single intact paragraph, and repeats the preceding paragraph only if it fits within the target and is at most 50 tokens. Split oversized paragraphs during editorial review. Existing imported versions keep their stored chunk IDs and contents. Publish a new document version when an existing article requires rechunking. The local counts approximate model tokens.

## EVAL-120 review draft

The review draft contains 120 proposed cases across 20 fictional scenario families, with 24 primary cases per category. It includes provisional labels, proposed public articles, per-case setup plans and draft checksums. The packet is held outside runtime and development data. Draft provenance prevents accidental ingestion. Fifty proposed labels are marked for independent adjudication. Two independent human reviews, completed fixture setup, final threshold approval and a signed freeze record are pending. No held-out metrics have been calculated.

## Knowledge-owned procedure fixtures

The development corpus in `data/evidence/phase3-generalization-dev.json` introduces four services and staff-scoped histories that are independent of the held-out partition. `fictional-approved-v2.json` is an additive update to the four earlier demo guides. Older document content and its hash remain valid for the original versions. A section with no approval metadata is searchable within its scope and cannot newly authorize guidance. Importing the same JSON with the same source/version is idempotent. An approval change requires a new source version.

Use a new Compose project and unique local port. Install the backend test requirements and run the evaluation harness against the isolated database server. Run from `backend` with `python -m evaluation.runner <development-bundle> --mode deterministic --output <result.json>`. The harness creates and drops separately named databases per case. Use live mode only with synthetic fixtures and the configured Gemini project. Controlled fault hooks and an actual adapter network outage are distinct proofs.

The separate EVAL-120 review draft contains 120 cases across 20 scenario families. It is held outside the repository. A fixture draft carries executable knowledge, actor replies, expiry, grants and revocation hooks. Trusted triage and candidate multi-source behavior need additional runtime verification. Review status and scoring inputs require explicit owner approval and two independent reviews before a held-out run.
