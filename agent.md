# AGENTS.md — Operating Instructions for `incident-trace` (TRACE)

## 1. Project Identity & Source of Truth
- **Repository / Package / Compose Slug:** `incident-trace`
- **UI & Documentation Brand:** **TRACE** — *Autonomous Incident Intelligence Engine* (*"Every diagnosis backed by evidence."*)
- **Canonical Files (Read in Order):**
  1. `AGENTS.md` — Always-on repo rules and non-negotiable invariants (this file).
  2. `docs/SPEC.md` — Full four-zone architecture, Pydantic contracts, algorithms, and evaluation spec.
  3. `memory.md` — Live implementation ledger (completed phases, files, verified commands, exact next step).
- **Clean-Room Rule:** Implement all core code from scratch during the hackathon. Use only MIT or Apache 2.0 libraries with attribution in `README.md` and `UsageManifest`; never fork existing SRE agents or copy BSL-licensed code.

## 2. Mandatory Session Workflow
1. **Read First:** Read `memory.md` and the relevant section of `docs/SPEC.md` before modifying any file.
2. **One Phase at a Time:** Execute only the active phase listed in `memory.md`. Do not start Phase N+1 until Phase N tests and audit checks pass.
3. **Prioritise Level 01 First:** Lock **Observe -> Detect -> Diagnose** and the 4-scenario smoke suite before spending time on Level 02 UI polish.
4. **No Placeholder Security:** Never leave `# TODO`, mocked redactors, or skipped security assertions.
5. **Evidence-Only `memory.md` Updates:** Update `memory.md` before finishing every session. Mark a gate `PASS` only if you ran the command in this session and observed it pass; otherwise mark `UNVERIFIED` with the reason. Never write secrets, tokens, or credentials into `memory.md`.

## 3. Locked Stack & Verification Commands
- **Backend:** Python 3.12, `uv`, FastAPI, Pydantic v2, LangGraph (`langgraph-checkpoint-postgres > 3.1.3` with `LANGGRAPH_STRICT_MSGPACK=true`), `psycopg` 3, `sqlglot`, `duckdb`, `litellm`, `detect-secrets` (+ optional Presidio).
- **Databases:** Dual PostgreSQL 16 — `trace-db` (`pgvector/pgvector:pg16`, RW by `api`) and `sim-db` (`postgres:16-alpine`, RW by `simulator`, RO views only via `trace_ro` role for `gateway`).
- **Default Cardless Models:** `gemini/gemini-3.8-flash` (LLM) and `gemini/gemini-embedding-2` with `output_dimensionality=1536` matching `vector(1536)` in `db/trace_init.sql` (asserted against `embedding_meta` on startup).
- **Frontend:** Next.js (TypeScript) + Tailwind CSS + React Flow + Recharts — **light-mode / white background**, 4-tab Incident War Room.
- **Core Commands:**
  - Unit & guard tests: `pytest -v`
  - Judge rule audit: `pytest evals/judge_audit.py -v`
  - Full stack boot: `docker compose up --build`
  - Blind benchmark: `python -m evals.run_benchmark --stateless-eval`

## 4. Non-Negotiable Architecture & Security Invariants
Any PR or edit violating these rules is invalid:

1. **Strict Four-Zone Isolation:**
   - `api` and `sandbox` must have **zero** Docker network route to `sim-db` (`target_net`) or `simulator` (`sim_control_net`).
   - Only Zone 3 `gateway` bridges `gateway_net` <-> `target_net`, and `gateway` must never reach `sim_control_net` or `app.ground_truth`.
   - Mount optional live read-only connector tokens (`GITHUB_TOKEN`, etc.) into `gateway` only—never `api`, `sandbox`, or `web`.
2. **Read-Only Enforcement & Fail-Closed Attestation:**
   - Never register write/mutate tools in `gateway` or `api`.
   - Every SQL query passes through `sqlglot` AST validation: single `SELECT` + integer `LIMIT`, blocking DDL/DML, `SELECT INTO`, `FOR UPDATE`, `app.*`, `pg_catalog`, and dangerous functions.
   - `ReadOnlyAttestation.status` must default to `"UNVERIFIED"` (never `True`) and be computed at export time from `gateway_audit_log` plus a live PostgreSQL privilege check on `trace_ro`. Blocked writes mark `"VIOLATION_ATTEMPTED"`; executed writes mark `"FAILED"`.
3. **Pre-LLM Redaction & Untrusted Data Quarantine:**
   - All logs, audit entries, commit messages, PR diffs, configs, tickets, runbooks, and retrieved past memories pass through Zone 3 redaction (regex + entropy + optional Presidio) before storage, sandbox, or LLM access.
   - Wrap all untrusted text inside `<DATA_ONLY id="EV-xxxx">...</DATA_ONLY>`, escaping nested tags and logging flagged directives (`injection_flagged=true`).
   - Structured errors only: map `401/403` -> `PERMISSION_DENIED` and `429/503`/timeouts -> `SOURCE_UNAVAILABLE` (never silent `[]`).
4. **Hardened Local Python/DuckDB Sandbox:**
   - `sandbox` runs with `network_mode: none`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, CPU/RAM/PID limits, and Unix-socket IPC only (`/run/sandbox/exec.sock`, `/run/broker/broker.sock`).
   - Lock every DuckDB instance with `SET enable_external_access = false; SET lock_configuration = true;`.
   - `search()` returns zero-prose typed signatures only. Re-sanitise sandbox outputs and validate every referenced `EV-*` ID against `trace-db`.
5. **Investigation, Verification & Abstention Rules:**
   - Never hard-code logic or prompts to specific incident IDs, service names, or the 9 sample failure classes; keep Tier 1 `skills/universal/SKILL.md` domain-agnostic.
   - Triage fast-exits only for `FALSE_ALARM` and `DUPLICATE`; recovering alerts must pass the **Recovery Verification Gate** (sustained healthy window, no flapping, no residual lag/failures).
   - Enforce hard budgets (`MAX_INVESTIGATION_ITERATIONS=8`, `MAX_TOOL_CALLS=30`, `MAX_CODE_EXECUTIONS=6`, `MAX_INVESTIGATION_SECONDS=90`, `MAX_LLM_TOKENS=30000`, `MAX_CHALLENGE_ATTEMPTS=2`).
   - Run 3-tier verification: Tier A deterministic Python (existence, SHA-256 provenance, UTC temporal order, numeric recomputation), Tier B claim entailment/contradiction, Tier C fresh-context independent Challenger.
   - Confidence must use **non-compensatory hard caps** (`0.00` Tier A failure, `0.30` temporal violation, `0.40` root-cause contradiction, `0.45` Challenger retry exhaustion, `0.55` missing critical telemetry). Never let an additive formula mask a broken check. Abstain cleanly (`INSUFFICIENT_EVIDENCE`, `root_cause=None`, explicit `missing_evidence`) when evidence is weak.
6. **Memory & Human Approval Gate:**
   - Write to `episodic_memories` only after human `APPROVE`. Retrieved memories enter strictly as `origin="memory", status="OPEN"` hypotheses—never as proof.
   - `POST /api/v1/incidents/{id}/review` must require `expected_version` (return `409 Conflict` on mismatch) and support `APPROVE`, `REJECT`, and `SEND_BACK` (LangGraph checkpoint resume with `version++`).
   - Every incident must auto-export validated JSON + human-readable Markdown `ApprovalPackage`, step-by-step reasoning traces, and `UsageManifest`.

## 5. Evaluation Hygiene
- Maintain a clean **8 dev / 12 held-out** split (starting with the 4-scenario smoke suite) with randomised service names, timestamps, and decoy noise.
- Freeze exact model ID/version, `temperature=0`, `seed=42`, and shared token/time ceilings across `B0–B4`, running with `--stateless-eval`.
- Report raw counts (`X/12`), failure cases, latency, tokens, `0` executed writes, and `0` leaked secrets honestly.