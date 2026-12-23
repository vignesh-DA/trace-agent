# incident-trace — Implementation Memory
- **Last Updated (UTC):** 2026-12-22 17:55:37 UTC
- **Active Phase:** 6 — offline B0–B4 wiring verified
- **Level 01 Gate Status:** PASSED

## 1. Phase & Exit Gate Tracker
Phase 1 PASS. pytest tests/test_guards.py evals/judge_audit.py (34 passed). docker compose config -q passed in WSL.

## 2. Implemented Files & Responsibilities
db/*.sql and docker-compose.yml define roles and isolation. src/core holds contracts and caps. src/security implements guard and quarantine.

## 3. Active Contracts & Interfaces
trace-db incidents, evidence_items, causal_edges, packages, telemetry_events, episodic_memories, embedding_meta. sim-db app.events, app.ground_truth and ro_views.events. Secrets generated on first boot.

## 4. Security & Harness Verification Log
Guard, redaction, network configuration PASS.
Phase 2 PASS. evals/judge_audit.py 3 passed. Compose evals.isolation gateway, sandbox and api PASS. Gateway /read, /attest, /search port 8010 and broker.sock. Sandbox /execute via exec.sock. Simulator seeds 4 cases.
Phase 3 PASS. Compose api python -m evals.smoke 4/4, judge_audit 4 passed. src/graph/workflow.py deterministic LangGraph, src/core/store.py ledger. Model execution UNVERIFIED.
Phase 4 PASS. evals.review in Compose resumed v2 retaining citations, stale review denied. Judge 5 passed. src/api/main.py /api/v1/incidents, review and events. src/outputs/package_exporter.py JSON and Markdown.
Phase 5 PASS. web/app four tabs. Playwright verified drawer, two dashed edges, HTTP 200 SSE and trace. Judge 6 passed including samples.
Phase 6 offline PASS. WSL docker compose up -d --build started all services. python3 -m evals.run_benchmark --stateless-eval scored 8/8 dev and 12/12 held-out synthetic scenarios with 0 recorded writes and 0 planted leaks. evals/eval_report.json served via /api/v1/evals/latest. docs/design_document.pdf rendered and inspected, four pages. usage_declaration.json aggregates four samples.
pytest -q 46 passed before final SQL binding fix. Ruff passed. Final Compose isolation and smoke PASS. Fixed missing vector parameter in src/core/memory.py, rebuilt API, recovered interrupted publish and reran evals.review PASS at version 4. No actual approvals executed.

## 5. Decisions & Deviations from Spec
Used prompt.md as docs/SPEC.md was absent. Audit is gateway-local.

## 6. Known Issues & Exact Next Step
Offline fixtures share a grammar. No production authentication. Optional live connector and Argon calls remain unverified.

End-to-end review gate PASS. Rebuilt the Compose stack. python3 -m evals.end_to_end passed through the web proxy for two new synthetic incidents, including SSE, Send Back, versioned ZIP, duplicate-review rejection, APPROVE (one memory), and REJECT (zero memories). Full pytest suite 46 passed. Live model path awaits a configured provider credential.
Local .env created and verified against .env.example with model mode enabled. GEMINI_API_KEY awaits user entry. Live verification pending.

Live AI Credits verification PASS. AI Credits via LiteLLM for Gemini 3.8 Flash and direct compatible embeddings for Gemini Embedding 2. python3 -m evals.end_to_end --aicredits verified two synthetic cases through the web proxy, Send Back, approval, rejection, ZIP, and duplicate review protection. PostgreSQL returned vector_dims 1536 on the approved test memory. pytest -q 46 passed. Full paid B0-B4 comparison remains UNVERIFIED. Earlier model credential and embedding blockers resolved.
Expanded phase 1 PASS. pyproject.toml, uv.lock, Dockerfile, docker-compose.yml, .env.example. uv lock and compose config -q passed, guards + judge 39 passed. Next verify named gateway tools.
Expanded phase 2 PASS. src/gateway/main.py, src/gateway/tools.py, src/core/bridge.py, src/core/store.py, src/sandbox/server.py, src/simulator/cli.py, compose.live.yml, tests/test_tools.py, evals/tools_live.py. /tools/{incident}/{name} and evidence-store:8020. 22/22 live fixture operations OK, isolation 3 passed, tool and judge tests 9 passed. Next verify offline workflow.
Expanded phase 3 PASS. src/core/provider.py, src/core/memory.py, src/graph/model.py, src/graph/workflow.py, skills/{schema-drift,iam-auth-net,pipeline-backpressure,api-quota-dep}/SKILL.md. Keyless LiteLLM mock smoke 4/4 and pytest evals/judge_audit.py -v 6 passed. Next verify review.
Expanded phase 4 PASS. src/api/main.py /api/v1/evidence/{evidence_id}, src/outputs/package_exporter.py, tests/test_modes.py. 8 mode and judge tests passed, WSL python3 -m evals.end_to_end passed both outcomes v2, memory 1/0. Next verify dashboard.
Expanded phase 5 PASS. web/app/page.tsx production build, Playwright evidence HTTP 200, drawer, dashed graph, usage bar and evaluation table. Judge 6 passed. Next run mock B0-B4.
Expanded phase 6 PASS for mock wiring only. evals/run_benchmark.py, evals/eval_report.json, evals/judge_audit.py, README.md, docs/design.py, docs/design_document.pdf, samples/INC-01 through INC-04 (JSON, Markdown, trace, usage), usage_declaration.json. python3 -m evals.run_benchmark --stateless-eval B0-B4 each 8/8 dev, 12/12 held out, 0 recorded writes and 0 canary leaks. Playwright verified report and evidence. Ruff clean. pytest -q 51 passed, judge 6 passed. Optional next step is live evaluation with offline mode disabled. Argon configured only for live non-benchmark challenges.

## Architectural patches and local checkout gate
Implementation files: src/api/{main,intake}.py, src/core/{schemas,bridge}.py, src/graph/workflow.py, src/gateway/{main,tools}.py, src/sandbox/server.py, src/simulator/cli.py, src/outputs/package_exporter.py. Acceptance and audit files: tests/test_checkout_acceptance.py, evals/judge_audit.py.
Offline stack configured with OFFLINE_MOCK_LLM=true and EXECUTION_MODE=code_mode. Initial build recreated the API concurrently and the proxy was stopped. First focused run: "1 failed in 51.01s" (WinError 10061). After proxy startup: "1 failed in 10.12s" (long provider event identifiers were redacted in alert JSON). Intake now retains a separate provider reference in trace-db while free-text alert JSON stays sanitized. Package latency is measured in PostgreSQL from intake receipt to export.
.venv/Scripts/pytest.exe evals/judge_audit.py -v: 6 passed in 15.00s.
.venv/Scripts/pytest.exe tests/test_checkout_acceptance.py -v -rP --tb=short: 2 passed in 102.43s (0:01:42).
INC-ba89be9c771145dd8dfc606c01f6f556 denied=False intake_to_brief_seconds=45.812
INC-e5b6aba105d84722ad2ae4424140517f denied=True intake_to_brief_seconds=16.094
PostgreSQL receipt-to-export seconds: discovery v1 44.744039, denied v1 15.519018, denied v2 31.635123 (from original intake, including review). The client measurements above include HTTP and polling.
.venv/Scripts/pytest.exe -v: 53 passed in 46.79s (includes checkout acceptance and judge audit).
Remaining verification: live provider and production telemetry, restart/failure injection during dispatch, mandatory challenger objection with fresh corroborating data, pagination/byte caps on each source, and a fresh B0–B4 benchmark. Planner selects from preconstructed intents and infers entities from log text; broader production alert formats remain unvalidated. No Git repository metadata available at this workspace root.

## Production gap implementation and architecture comparison
Level 01 files: src/graph/signals.py, src/graph/workflow.py, src/graph/model.py, src/core/schemas.py, src/core/bridge.py, src/gateway/{main,tools}.py, src/sandbox/server.py. Added classification with evidence IDs, structured service/entity/request matching and dependency traversal, skill selection, registry queries, scoped HTTPS reader contract and subset filtering. Failure-count thresholds of 3 and 10 are assumptions awaiting calibration. Mixed series fail closed. evals/run_benchmark.py adds B4-direct and suppresses unsupported triage F1.
Level 02 files: src/outputs/package_exporter.py, web/app/page.tsx, src/api/main.py, docker-compose.yml, README.md. Added cited impact, source-specific risk and validation, classification/path display, bounded SSE replay and optional static API roles. Browser use with role enforcement requires an authenticating proxy.
Tests: tests/test_production_signals.py and tests/test_checkout_acceptance.py. Initial focused signals/reader checks: 2 passed in 1.06s. First cross-service run failed on UNKNOWN domain after search_logs SOURCE_UNAVAILABLE. Broker readiness check returned "API isolated, broker read verified". Retry of both cross-service cases: 2 passed, 2 deselected in 23.26s. Root cause of first unavailable read unconfirmed. Rebuilt offline code_mode gateway, evidence-store, sandbox, API and web. Next.js build and TypeScript completed.
Enterprise brief and figures 1–10: no authenticated GitHub App installation/webhook delivery pipeline, Cloud Monitoring Pub/Sub receiver, Cloud Logging/Cloud Run/OTel account integration, persistent service/deployment registry or commit→image→revision→traffic linkage verified. No tenant onboarding, organization/project UI or dedicated worker deployment. Static API tokens are not user identities. No actual staging target or accounts connected. Outstanding: provider pilot, independent benchmark labels and rerun, startup/readiness and retry handling, multi-tenant authorization, recovery/load and privacy verification.
.venv/Scripts/pytest.exe -v --tb=short: 58 passed in 49.96s (offline Compose, four acceptance cases including risk/impact, six judge checks, mock HTTPS reader and API role checks). No live provider accuracy or production release claim.

## GitHub App repository activity
Added src/api/github.py, web/app/github/page.tsx and evals/github_integration.py. Updated src/api/main.py, docker-compose.yml, .env.example, README.md, web/app/page.tsx and evals/judge_audit.py. GitHub handles account login and installation repository permissions. Signed installation events populate available repositories. TRACE review-authorized selection chooses one account-scoped repository. Signed push/workflow_run deliveries persist metadata and GitHub delivery UUIDs transactionally in trace-db. Removing repository access stops tracking. The UI polls the latest 50 deliveries. No historical backfill. The earlier token-based commit reader remains separate.
Verified local API/web Compose build (Next.js GitHub route built), GET /github 200 and proxied GET /api/v1/github returned empty unconfigured state. Ran evals/github_integration.py via stdin in the rebuilt API container: "GitHub installation, repo selection, push, Actions transitions, invalid signature, duplicate, scope and removal passed". Uses synthetic GitHub payloads and real PostgreSQL with a rolled-back isolated schema. First invocation reached the old container while it was rebuilding and failed to import the new module.
Live integration pending: user confirmed no registered app or deployed HTTPS URL. Used the existing remote owner's public numeric account ID and prepared ignored .env fields without printing credentials. No live account authorization, repository installation, real Actions run or externally delivered webhook was claimed.
.venv/Scripts/pytest.exe -q: 58 passed in 94.43s (0:01:34). The GitHub/PostgreSQL integration check ran separately.

## GitHub installation delivery follow-up
src/api/github.py records the configured account and event type on new receipts and exposes last_repository_delivery. Existing transactional delivery UUID deduplication, repository deltas and signature verification are preserved. web/app/github/page.tsx distinguishes installation management, waiting for a signed update, and a received update with no repositories. evals/github_integration.py covers omitted repositories, duplicate add/remove deliveries and signed push/workflow events with isolated PostgreSQL state.
Verified locally: docker compose run --rm --no-deps api python -m evals.github_integration passed. API/web rebuilt. Browser showed the installation management link and waiting message. Live local status returned last_repository_delivery=null, repositories=[], activity=[]. Dashboard proxy and loopback relay returned 403 for an invalid/absent signature and 200 for a signed synthetic probe. Only HTTP status verified on the relay. .venv/Scripts/pytest.exe -q: 58 passed in 70.09s (0:01:10).
External delivery remains unverified. User observed failed GitHub ping, installation and repository deliveries. Previously saved quick-tunnel hostname failed DNS lookup, replacement endpoint returned HTTP 530, and tunnel logs showed upstream TCP 7844 timeout. No network change or real GitHub redelivery performed. Restore public reachability before redelivering the repository event, selecting the repo and verifying an actual push/workflow run in the UI.

## December 23 hotspot and Level 01 live inference
Cloudflare registered over HTTP/2 on the hotspot. New public webhook accepted a synthetic signed ping (200) and rejected an unsigned POST (403). Dashboard proxy still showed no installation receipt, repositories or activity before GitHub redelivery. Real GitHub push and Actions delivery pending. No Smee relay needed.
Ran one stateless INC-01 fixture investigation inside the API with OFFLINE_MOCK_LLM=false. Actual AI Credits model response version gemini-3.8-flash, 3405 total tokens, 4 tool calls, VERIFIED attestation and empty missing_evidence. Copied JSON, Markdown, reasoning trace and UsageManifest to samples/live/INC-01 separately from offline benchmark samples. Existing docs/design_document.pdf contains four page objects.

Real GitHub delivery verified December 23. GitHub returned 200 for installation_repositories.added at 12:47:52 local. TRACE recorded the signed installation update and selected vignesh-DA/trace-agent. Pushed 12e49af on codex/verify-webhook-delivery with a branch-only workflow and permissions: {}. The PostgreSQL-backed dashboard endpoint returned the matching push and workflow_run queued, in_progress and completed/success for run 51274634287. GitHub integration frozen after this check.

## Level 1 non-key closure
Updated src/outputs/package_exporter.py to use a measured, earlier comparable metric for numeric rollback thresholds. When unavailable, the package requests verification against the pre-incident window and cites the metric needing a baseline.
Added tests/test_evidence_limits.py for byte caps and continuation across seven source groups, partial empty log pages, and comparable baseline selection. Added forced challenger fresh audit read and interrupted dispatch retry tests to tests/test_checkout_acceptance.py. The dispatch test uses isolated temporary PostgreSQL tables and a simulated graph interruption. README.md now documents planner limits, intake recovery and open-source/model attribution.
Focused first run: 10 passed, 1 failed, 4 deselected in 44.94s. Code-config fixture needed an onset anchor. Focused retry: 1 passed, 8 deselected in 10.25s.
Full pytest -v initial run: 67 passed, 2 failed in 73.91s because API was in direct_tools mode. Second run: 66 passed, 3 failed in 66.68s because API reported offline=false. Recreated local API with explicit OFFLINE_MOCK_LLM=true and EXECUTION_MODE=code_mode, verified both flags, then pytest -v --tb=short: 69 passed in 84.31s. No live inference was requested by the tests.
Benchmark CLI help verified: python3 -m evals.run_benchmark --stateless-eval [--models]. No subset flag. With --models the WSL host invokes docker compose exec on the running API; it checks OFFLINE_MOCK_LLM=false there. Report written to evals/eval_report.json. Six variants B0–B4 plus B4-direct each run 20 scenarios, giving 120 investigations with multiple model calls possible per investigation. One earlier live INC-01 run used 3405 tokens across three model responses. Actual benchmark cost and token totals depend on variant and evidence size. Live benchmark remains unrun.

## Personal workspace integration
Added opt-in Clerk JWT verification, owner-scoped incident intake and reads, owner-scoped memory retrieval and a Next.js sign-in, onboarding and incident workspace. The API rejects legacy routes in personal mode. Added GCP connection registration, hashed one-time webhook credentials, Monitoring notification intake, gateway impersonation and read-only Logging, Monitoring and Cloud Run adapters. The optional compose.gcp.yml mounts local ADC into the gateway only.
Verification: focused Clerk/GCP tests passed with generated JWTs and mocked Google responses. Next.js production build passed. Local offline dashboard, onboarding and API proxy returned HTTP 200. Full pytest -q --tb=short: 77 passed in 65.02s with OFFLINE_MOCK_LLM=true and code_mode. Initial full run had 74 passed, 2 failed because security route allowlists needed updating. Fixed and reran.
Live Clerk Google OAuth, GCP IAM, Cloud Monitoring notifications and real Cloud Run evidence remain unverified. Personal GitHub installation linking, automatic Actions failure intake and deployment-to-commit mapping remain unfinished. The frozen GitHub handler was untouched during this work. Tenant enrollment proof and restricted outbound network policy remain release gates.
