# TRACE v2.1 — Autonomous Incident Intelligence Engine
## Master Engineering Blueprint, Architecture & AI Production Engineer Boss Prompt

> **Tagline:** Every diagnosis backed by evidence.  
> **Role:** Read-only AI Incident Intelligence Advisor (never mutates code, configs, or infrastructure).  
> **Target:** Top 1% Architecture for the *Incident Intelligence Agentic Framework* Hackathon.

---

## 1. The Copy-Pasteable "Boss Prompt" (For Your AI Coding Agent / IDE)

Copy everything inside the block below into Cursor / Windsurf / Claude Code / Codex to bootstrap and build the entire repository with strict production-grade discipline:

```text
ROLE:
You are a Principal AI Production Engineer and Distributed Systems Architect building **TRACE v2.1** — an isolated, read-only, hypothesis-driven Incident Intelligence Agentic Framework.

MISSION:
Build a deterministic, auditable, reproducible system that autonomously investigates unfamiliar production incidents across heterogeneous data-platform systems (alerts, logs, cloud audit logs, metrics, schemas, pipelines, Git commits, configs, IAM/network state, and past incidents), distinguishes root causes from downstream symptoms, verifies every claim against immutable retrieved evidence, abstains cleanly when evidence is weak, and produces dual human-reviewable Approval Packages (JSON + Markdown) with a mandatory human gate (Approve / Reject / Send Back).

NON-NEGOTIABLE SECURITY & CORRECTNESS INVARIANTS (ENFORCE IN CODE, NEVER PROMPT-ONLY):
1. Strict Read-Only Perimeter:
   - Never register write/mutate tools anywhere in the agent or MCP registry.
   - All SQL passes through `sqlglot` AST validation allowing ONLY a single `SELECT` (or `UNION`) with a hard outer `LIMIT <= 500`. Block DDL, DML, CTE mutations, `SELECT INTO`, `FOR UPDATE`, dangerous Postgres functions (`pg_read_file`, `dblink`, `set_config`, etc.), and internal schemas (`app`, `pg_catalog`).
   - Database role `trace_ro` connects strictly to `ro_views` with `default_transaction_read_only = on` and `statement_timeout = '5s'`.
2. Network & Container Isolation:
   - `api` and `sandbox` must have ZERO Docker network route to `sim-db` (`target_net`) or `simulator` (`sim_control_net`).
   - `gateway` is the ONLY bridge to `target_net` via typed logical targets (no raw URL forwarding, no SSRF).
   - `sandbox` runs with `network_mode: none`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, non-root UID/GID `10001:10001`, memory/CPU/PID caps, and communicates solely over mounted Unix domain sockets (`broker.sock` to `gateway`, `exec.sock` from `api`).
   - Inside `sandbox`, DuckDB runs in-memory over already-redacted snapshots with `SET enable_external_access = false; SET lock_configuration = true;`.
3. Mandatory Pre-LLM Sanitisation & Quarantine:
   - Every payload retrieved by `gateway` passes through deterministic regex + Shannon-entropy secret/PII masking (`GCP keys`, `API keys`, `JWTs`, `DB URIs`, `passwords`, `emails`, `phones`) and optional Presidio NER *before* reaching `trace-db`, `sandbox`, or any LLM.
   - Wrap all untrusted data (logs, commits, tickets, configs, runbooks, retrieved past memories) inside `<DATA_ONLY id="EV-xxxx">...</DATA_ONLY>`, neutralise embedded closing tags, and record directive-injection flags (`injection_flagged`, `injection_patterns`).
   - Re-sanitise sandbox output summaries and validate every referenced `EV-*` ID before returning to LangGraph.
4. Fail-Closed Evidence & Read-Only Attestation:
   - Every tool output is minted independently inside `gateway` with an immutable `EV-*` ID, `content_sha256`, UTC `event_time_utc`, and `tool_call_id`.
   - Never default `read_only_verified = True`. Compute `ReadOnlyAttestation` at export time from `gateway_audit_log` + DB privilege check (`VERIFIED | VIOLATION_ATTEMPTED | FAILED | UNVERIFIED`).
5. Non-Compensatory Confidence & Mandatory Abstention:
   - Do NOT rely on raw LLM self-reported confidence or a purely linear additive formula.
   - Apply hard non-compensatory caps: Tier A integrity failure -> `0.00`; temporal violation (`root_cause_time > first_symptom_time`) -> `0.30`; unresolved contradiction -> `0.40`; challenger failed after 2 retries -> `0.45`; missing critical telemetry -> `0.55`.
   - Abstain cleanly with `INSUFFICIENT_EVIDENCE`, listing confirmed facts and exact missing telemetry.
6. Evidence-Gated Recovery Triage:
   - Fast early exit from Triage is allowed ONLY for `FALSE_ALARM` and `DUPLICATE`.
   - Recovering signals pass through a Recovery Verification Check (sustained window, flapping check, residual downstream impact, benign explanation) before downgrading to `MONITORING_RECOVERED`.
7. Human-Approved Memory & Stateless Eval Isolation:
   - Write to `episodic_memories` (`pgvector` + `FTS5`/tsvector) ONLY after a human clicks `APPROVE`.
   - Retrieved memories enter the Hypothesis Board strictly as `origin="memory", status="OPEN"` — never as proof.
   - Support `MEMORY_NAMESPACE` and `--stateless-eval` for zero cross-incident leakage during hidden benchmarks.
8. Zero Hard-Coding & Full Usage Declaration:
   - Use a universal 5-lens investigation loop + two-tier `SKILL.md` progressive disclosure (Tier 1 Universal always loaded; Tier 2 domain skills optional).
   - Instrument every LLM call, tool call, and sandbox execution in `telemetry_events` to auto-export `usage_manifest` (model name, version, provider, temperature, seed, prompt hashes, token totals, tool counts, external services).

ARCHITECTURE & WORKFLOW:
Build the 4-zone TRACE v2.1 architecture:
- Zone 1 (`api` + `trace-db` + `web`): LangGraph orchestrator, Triage + Recovery Gate, Hypothesis Engine, Cost/Value Planner & Budget Guard, Causal Graph (`OBSERVED | INFERRED | REJECTED` edges), 3-Tier Verification Engine (Tier A Python checks, Tier B semantic entailment/contradiction, Tier C fresh-context Independent Challenger capped at 2 retries), Remediation Planner, Safety Validator, Dual Approval Package Compiler (JSON + Markdown), and Human Approval Gate (`APPROVE | REJECT | SEND_BACK` with LangGraph interrupt/resume incrementing `package_version`).
- Zone 2 (`sandbox`): Zero-egress Python + locked DuckDB runner implementing `execute(script)`.
- Zone 3 (`gateway` + `tool-broker`): Single read-only choke point implementing `search(intent)` (zero-prose typed stubs), SQL AST guard, secret/PII redactor, `<DATA_ONLY>` quarantine, and independent `EV-*` minting.
- Zone 4 (`sim-db` + `simulator`): Isolated target environment with hidden `app.ground_truth` inaccessible to Zones 1–3.

CONSOLIDATION & STACK:
- Python 3.12 + `uv`, FastAPI, Pydantic v2, LangGraph (`LANGGRAPH_STRICT_MSGPACK=true`), PostgreSQL 16 + `pgvector` (separate `trace-db` and `sim-db`), `sqlglot`, `duckdb`, `detect-secrets`, optional `presidio-analyzer`/`presidio-anonymizer`, `litellm`, `pytest`.
- Next.js (TypeScript) + Tailwind CSS + React Flow (light-mode, crisp, scannable 4-tab Incident War Room UI with SSE live trace streaming).
- Consolidate all 20 platform categories behind 7 read-only tool groups: `logs`, `metrics_alerts`, `code_config`, `data_schema`, `pipelines_storage`, `iam_network`, `history_docs`.
- Provide feature flag `EXECUTION_MODE=code_mode|direct_tools` for fair B1 vs B2 ablation.

CODE QUALITY & DELIVERY RULES:
- Implement strictly in phases:
  Phase 1: Schemas, DB init scripts, security guards, unit tests (must pass 100%).
  Phase 2: Gateway + Unix-socket tool-broker + Sandbox + Simulator (4 starter scenarios).
  Phase 3: LangGraph Level 01 engine (Triage -> Hypothesis -> Planner -> 3-Tier Verifier -> Challenger -> Abstention) + `SKILL.md`.
  Phase 4: Level 02 Remediation + Dual Approval Package + `APPROVE / REJECT / SEND_BACK` resume + Memory Write Gate.
  Phase 5: 4-tab light-mode Next.js UI + SSE streaming + clickable `EV-*` drawer + React Flow 3-style causal graph.
  Phase 6: Full 20-scenario suite (`8 dev` + `12 held-out`), `B0–B4` fair-baseline evaluator, one-command `docker compose up --build`, and auto-generated usage declaration.
- No mocks inside production logic, no silent `except: pass`, explicit typed Pydantic contracts everywhere, reproducible seeds, and clear docstrings.
- Before claiming any phase complete, run the relevant pytest/integration check and print exact pass/fail results.
```

---

## 2. Locked Technology Stack

| Layer | Technology | Role | Why Chosen |
| :--- | :--- | :--- | :--- |
| **Runtime & Packaging** | Python 3.12 + `uv` | Locked dependency graph & fast builds | Reproducible installs & fast Docker layering |
| **API & Contracts** | FastAPI + Pydantic v2 | REST, SSE live stream, strict JSON schemas | Enforces typed state across nodes, exports & UI |
| **Orchestration** | LangGraph (`LANGGRAPH_STRICT_MSGPACK=true`) | Bounded state graph & `Send Back` resume | Deterministic flow, budgets & checkpointing |
| **Tool Protocol** | Read-only MCP / Typed RPC (`search()` + `execute()`) | 7 consolidated read-only connector groups | Prevents tool bloat & write-path exposure |
| **Sandbox Analytics** | Local Python + DuckDB (locked, zero-egress) | Slice/aggregate large redacted logs safely | Deterministic math with `enable_external_access=false` |
| **SQL Guard** | `sqlglot` | AST-level read-only SQL validation | Blocks DML/DDL/CTEs/escapes before execution |
| **Redaction & Security** | Regex + Shannon Entropy + `detect-secrets` + optional Presidio | Pre-LLM secret/PII masking & `<DATA_ONLY>` quarantine | Zero secret leaks & prompt-injection containment |
| **LLM Gateway** | LiteLLM | Model-agnostic adapter (`temperature=0`, fixed seed) | Easy model switching & frozen eval baselines |
| **Databases** | PostgreSQL 16 + `pgvector` (`trace-db` RW, `sim-db` RO) | Checkpoints, `EV-*` ledger, graph edges, hybrid memory | Physical container isolation + recursive SQL graph |
| **Frontend UI** | Next.js (TypeScript) + Tailwind CSS + React Flow | 4-tab light-mode Incident War Room | Live SSE trace, 3-style causal DAG, approval gate |
| **Testing & Evals** | `pytest` + `evals/run_benchmark.py` | Unit guards, 20-scenario suite, `B0–B4` ablation | Verified metrics & honest held-out reporting |
| **Deployment** | Docker Compose (5 isolated internal networks) | One-command boot (`docker compose up --build`) | Zero manual DB setup for judges |

---

## 3. Production Folder Structure

```text
trace/
├── .env.example
├── docker-compose.yml                # 4-zone, 5-network isolated runtime
├── Dockerfile                        # Multi-stage targets: `app` and `sandbox`
├── Makefile                          # `make up`, `make test`, `make eval`, `make demo`
├── pyproject.toml
├── README.md
├── docs/
│   ├── design_document.md            # Up to 4 pages for hackathon submission
│   └── TRACE_MASTER_BLUEPRINT.md
├── db/
│   ├── 01_sim_init.sh                # Bootstraps sim-db with trace_ro role
│   ├── sim_init.sql                  # Zone 4 tables + non-oracle ro_views
│   └── trace_init.sql                # Zone 1 ledger, graph, memory, audit, telemetry
├── skills/
│   ├── universal/SKILL.md            # Tier 1: Always loaded 5-lens scientific method
│   ├── schema-drift/SKILL.md         # Tier 2: On-demand schema & DQ checklist
│   ├── iam-auth-net/SKILL.md         # Tier 2: On-demand IAM, auth & connectivity
│   ├── pipeline-backpressure/SKILL.md# Tier 2: On-demand DAG/ingestion lag
│   └── api-quota-dep/SKILL.md        # Tier 2: On-demand HTTP 429/5xx & timeouts
├── src/
│   ├── core/
│   │   ├── schemas.py                # Pydantic v2 contracts & ReadOnlyAttestation
│   │   ├── confidence.py             # Recovery gate + non-compensatory scorer
│   │   ├── evidence_store.py         # Append-only EV-* ledger access
│   │   └── telemetry.py              # Auto UsageManifest recorder
│   ├── security/
│   │   ├── gateway_guards.py         # sqlglot guard, redactor, quarantine, attestation
│   │   └── presidio_layer.py         # Optional NER PII anonymiser
│   ├── gateway/
│   │   ├── main.py                   # Zone 3 FastAPI RPC service
│   │   ├── broker.py                 # Unix-socket tool-broker for sandbox
│   │   └── adapters/                 # 7 consolidated read-only connector adapters
│   ├── sandbox/
│   │   ├── server.py                 # Unix-socket zero-egress Python runner
│   │   └── duckdb_runner.py          # Locked in-memory DuckDB query helper
│   ├── graph/
│   │   ├── state.py                  # Typed LangGraph state
│   │   ├── nodes.py                  # Triage, Hypothesis, Planner, Verifier, Challenger, Remediator
│   │   └── workflow.py               # Compiled graph + Send Back resume edge
│   ├── outputs/
│   │   └── package_exporter.py       # Generates approval_package.json & .md
│   ├── simulator/
│   │   ├── cli.py                    # Injects scenarios & seeds sim-db
│   │   └── scenarios/                # 8 dev + 12 held-out randomized definitions
│   └── api/
│       └── main.py                   # Control plane API, SSE stream, Approval Gate
├── evals/
│   ├── run_benchmark.py              # Fair B0–B4 ablation runner
│   └── report.py                     # Raw counts, Brier/calibration, leak/write audit
├── tests/
│   ├── test_guards.py                # SQL, secret, injection, attestation, caps
│   ├── test_isolation.py             # Proves api/sandbox cannot reach sim-db/ground_truth
│   └── test_workflow.py              # End-to-end Level 01 + Send Back smoke tests
└── web/                              # Next.js 4-tab light-mode Incident War Room
    ├── app/page.tsx
    ├── components/
    │   ├── TriageInbox.tsx
    │   ├── LiveTracePanel.tsx
    │   ├── CausalGraphView.tsx       # React Flow: Observed | Inferred | Rejected edges
    │   ├── EvidenceDrawer.tsx        # Clickable EV-* inspector
    │   └── ApprovalGate.tsx          # JSON/MD preview + Approve/Reject/Send Back
    └── package.json
```

---

## 4. Complete Four-Zone Architecture Diagram

```mermaid
flowchart TD
    subgraph Z1["Zone 1: Isolated TRACE Control Plane (trace_net + gateway_net + ingress_net)"]
        A["Alert / Webhook / CLI"] --> B["Intake & Alert Correlator"]
        B --> C["Triage + Recovery Gate"]
        C -->|"FALSE_ALARM / DUPLICATE"| C1["Cited Closure Log"]
        C -->|"CONFIRMED / INTERMITTENT"| D["Hypothesis Engine + SKILL.md Loader"]
        MEM[("trace-db: PostgreSQL + pgvector<br/>Checkpoints | EV-* | Graph | Episodic Mem | Audit")]
        TEL[("telemetry_events -> UsageManifest")]

        MEM -.->|"Approved memories as OPEN hypotheses"| D
        D --> E["Cost/Value Planner & Budget Guard"]
        E -->|"search(intent)"| F1["Zero-Prose Typed Stubs"]
        E -->|"execute(script)"| Z2S
        RS["Output Re-Sanitiser & EV-* Check"] --> G["Timeline & Causal Dependency Graph<br/>(Observed | Inferred | Rejected)"]
        G --> H["3-Tier 8-Layer Verifier<br/>(A: Python | B: NLI | C: Challenger)"]
        H --> I{"Supported &<br/>Challenge Passed?"}
        I -->|"No (gaps / objections[])"| D
        I -->|"Budget / Retry Cap"| J["Abstention / Uncertainty Report"]
        I -->|"Yes"| K["Remediation Planner"]
        K --> L["Deterministic Safety Policy"]
        J --> M["Approval Package Compiler (JSON + MD)<br/>+ Fail-Closed ReadOnlyAttestation"]
        L --> M
        M --> N["Human Approval Gate (4-Tab UI / API)"]
        N -->|"APPROVE"| O1["Audit Log + Approved Memory Write Gate"]
        N -->|"REJECT"| O2["Audit Log (Excluded from Memory)"]
        N -->|"SEND_BACK (hint, version++)"| D
        O1 -.-> MEM
        D -.-> TEL
        E -.-> TEL
        H -.-> TEL
        K -.-> TEL
    end

    subgraph Z2["Zone 2: Zero-Egress Sandbox (network_mode: none, RO FS)"]
        Z2S["Python + Locked DuckDB Runner<br/>(broker.sock & exec.sock only)"]
    end

    subgraph Z3["Zone 3: Read-Only Gateway & Tool Broker (gateway_net + trace_net + target_net)"]
        PG["1. Op Allowlist + sqlglot SELECT/LIMIT<br/>2. Secret/PII Masker (Regex + Entropy + Presidio)<br/>3. &lt;DATA_ONLY&gt; Injection Quarantine<br/>4. Independent EV-* Minting (SHA-256 + UTC)"]
    end

    subgraph Z4["Zone 4: Target / Simulated Enterprise (target_net + sim_control_net)"]
        OBS["ro_views: Logs, Audit, Metrics, Alerts"]
        DATA["ro_views: Schemas, DQ, Pipelines, GCS"]
        CODE["ro_views: Deployments, Git Diffs, Configs"]
        NET["ro_views: IAM, Network & Health"]
        SIM["Simulator + app.ground_truth<br/>(Unreachable by Zones 1–3)"]
    end

    Z2S -->|"Unix socket RPC"| PG
    Z2S -->|"Filtered summary"| RS
    PG -->|"Minted EV-* + audit"| MEM
    PG --> OBS
    PG --> DATA
    PG --> CODE
    PG --> NET
    PG -.-> TEL
```

---

## 5. Phased Execution Plan & Exit Gates

| Phase | Build Scope | Non-Negotiable Exit Gate |
| :--- | :--- | :--- |
| **Phase 1 — Foundation & Guards** | `.env.example`, `docker-compose.yml`, `db/*.sql`, `schemas.py`, `confidence.py`, `gateway_guards.py`, `tests/test_guards.py` | `pytest tests/test_guards.py` passes 100%; `docker compose config` valid |
| **Phase 2 — Gateway, Sandbox & Simulator** | `src/gateway/`, `src/sandbox/`, `src/simulator/` (4 starter scenarios: schema rename, post-hoc deploy, secret+injection, missing evidence) | `api` cannot reach `sim-db`; `sandbox` has zero network egress; `trace_ro` cannot query `app.ground_truth` |
| **Phase 3 — Level 01 Engine** | `skills/`, `src/graph/` (Triage + Recovery Gate → Hypothesis Board → Code Mode/Direct → 3-Tier Verifier → Independent Challenger → Abstention) | End-to-end verified diagnosis + `ReadOnlyAttestation` + structured reasoning trace on 4 starter scenarios |
| **Phase 4 — Level 02 & Approval Loop** | Remediation Planner, dual JSON/Markdown exporter, `APPROVE`/`REJECT`/`SEND_BACK` endpoints, Approved-Only Memory Write Gate | Live `Send Back` resumes from LangGraph checkpoint, increments `version`, and preserves prior `EV-*` |
| **Phase 5 — 4-Tab Light-Mode UI** | Next.js War Room: (1) Command & Triage, (2) Live Trace & Hypothesis Lab, (3) Causal Graph & Evidence Drawer, (4) Approval & Eval Center | SSE trace streams live; dashed `REJECTED` decoy edge visible; clickable `EV-*` badges open redacted excerpts |
| **Phase 6 — Evals & Packaging** | 20 randomized scenarios (`8 dev` + `12 held-out`), fair `B0–B4` benchmark, 4-page design doc, README, auto `usage_manifest`, 5-min demo rehearsal | Clean clone boots via `docker compose up --build`; `0` executed writes; `0` secret leaks; real denominators published |

---

## 6. Hackathon Evaluation & B0–B4 Fair-Baseline Protocol

* **Split:** 8 dev scenarios (for tuning prompts and fitting confidence band thresholds) + **12 held-out scenarios** (frozen before final evaluation, randomized service names/timestamps/decoys).
* **Equal ceilings:** Identical model ID/version, `temperature=0`, seed, token budget, and wall-clock limit across every variant.
* **Ladder:**
  * `B0` — Single-pass LLM over redacted time-window bundle.
  * `B1` — Direct typed read-only tool calling (7 consolidated groups).
  * `B2` — Dynamic `search()` + brokered Python/DuckDB `execute()`.
  * `B3` — `B2` + competing Hypothesis Board and falsification loop.
  * `B4` — `B3` + causal graph + 3-tier verification + independent challenger + non-compensatory abstention gate.
* **Decision rule:** Retain `B2` (Code Mode) as the default demo path only if it matches or beats `B1` on accuracy, token cost, or latency on the held-out split; otherwise default to `B1` and report the finding honestly.

## ADDENDUM: RUNTIME AGENT HARNESS, EVALUATION HARNESS & DEFAULTS

### 1. Naming & Clean-Room Build Rules
- **Repository, Folder & Python Package Slug:** `incident-trace` (`pyproject.toml` name `incident-trace`, `COMPOSE_PROJECT_NAME=incident-trace`).
- **UI & Documentation Display Name:** **TRACE** — *Autonomous Incident Intelligence Engine* (*"Every diagnosis backed by evidence."*).
- **Clean-Room Implementation:** Build all investigation, verification, gateway, and UI code from scratch. Use open-source libraries (MIT/Apache 2.0 only) with attribution in `README.md` and the Usage Declaration; never fork existing SRE agents or copy BSL-licensed code.

---

### 2. Runtime Agent Harness Invariants (Enforced in Code, Never Prompt-Only)
Treat the system as `Agent = Model + Deterministic Harness`. Every rule below must be enforced in Python/Docker outside the LLM:

1. **Model Proposes, Harness Executes:**
   - LangGraph nodes emit typed read-only tool intents or bounded analysis scripts only.
   - Zone 3 (`gateway`) is the sole bridge to `target_net`; `api` and `sandbox` must have zero Docker network routes to `sim-db` or `simulator`.
   - `gateway` enforces method allowlists, `sqlglot` AST checks (single `SELECT` + hard `LIMIT`, blocking DDL/DML, `app.*`, `pg_catalog`, and file/sleep functions), pre-LLM secret/PII redaction, `<DATA_ONLY id="EV-*">` quarantine, and independent `EV-*` minting.

2. **Structured Errors on Every Tool Call (Never Silent Empty Data):**
   - Never crash the graph or return an empty `[]` on upstream failures.
   - Map `401`/`403` to `{"status": "PERMISSION_DENIED", "source": ...}` and `429`/`503`/timeouts to `{"status": "SOURCE_UNAVAILABLE", "source": ...}`, recording both in `gateway_audit_log` and propagating unavailable surfaces into `missing_evidence`.

3. **Risk-Tiered Autonomy & Fail-Closed Attestation:**
   - Read-only telemetry retrieval runs autonomously; remediation stays strictly advisory inside `ApprovalPackage`.
   - `ReadOnlyAttestation` defaults to `status="UNVERIFIED"` and is computed only at export time from `gateway_audit_log` plus a live PostgreSQL privilege check on `trace_ro`. Any blocked write marks `VIOLATION_ATTEMPTED`; any executed write or unallowed verb marks `FAILED`.
   - Human review (`POST /api/v1/incidents/{id}/review`) enforces optimistic locking via `expected_version` (returning `409 Conflict` on stale submissions) and supports `APPROVE`, `REJECT`, and `SEND_BACK` (resuming the LangGraph checkpoint with `version++`).

4. **Assembled Context, Never Raw Log Dumps:**
   - Assemble context via progressive disclosure: Tier 1 universal investigation skill (`skills/universal/SKILL.md`, always loaded) + optional Tier 2 diagnostic skills (`skills/*/SKILL.md`, loaded only when matched).
   - `search(intent)` returns zero-prose typed function signatures only (no scraped third-party descriptions).
   - `execute(script)` runs inside `sandbox` (`network_mode: none`, read-only root FS, locked DuckDB with `SET enable_external_access = false; SET lock_configuration = true;`), communicating strictly over Unix sockets (`/run/sandbox/exec.sock` and `/run/broker/broker.sock`). Re-sanitise sandbox outputs and validate every referenced `EV-*` ID before returning to LangGraph.

5. **Hard Resource Budgets & Evidence-Gated Recovery:**
   - Enforce configurable ceilings per incident: `MAX_INVESTIGATION_ITERATIONS=8`, `MAX_TOOL_CALLS=30`, `MAX_CODE_EXECUTIONS=6`, `MAX_INVESTIGATION_SECONDS=90`, `MAX_LLM_TOKENS=30000`, `MAX_CHALLENGE_ATTEMPTS=2`. Reaching any cap transitions cleanly to an **Abstention / Uncertainty Report** listing confirmed facts and missing telemetry.
   - Allow fast Triage exit only for `FALSE_ALARM` and `DUPLICATE`. Recovering or transient alerts must pass the **Recovery Verification Gate** (sustained healthy window, zero flapping, zero residual lag/failed jobs) before downgrading to `MONITORING_RECOVERED`.

6. **Deterministic Verification & Non-Compensatory Confidence:**
   - Tier A (pure Python) verifies `EV-*` existence, `content_sha256` provenance, UTC temporal order (`root_cause_time <= first_symptom_time`), and numeric recomputation before Tier B (claim entailment/contradiction) and Tier C (fresh-context independent Challenger).
   - Confidence uses **non-compensatory hard caps** (`0.00` Tier A failure, `0.30` temporal violation, `0.40` unresolved root-cause contradiction, `0.45` Challenger failure at retry cap, `0.55` untested plausible cause due to missing telemetry) rather than an additive score that hides defects. Fit band thresholds strictly on the dev split and freeze before held-out evaluation.

---

### 3. Evaluation & Judge-Audit Harness (`evals/`)
Build `evals/` alongside Level 01—never as an afterthought—using three components:

1. **Blind Scenario Runner (`evals/run_benchmark.py`):**
   - Start with a **4-scenario smoke suite** (schema rename, misleading post-hoc deploy, secret + prompt injection, missing-evidence abstention) before expanding to all **20 scenarios** split cleanly into **8 dev / 12 held-out**.
   - Randomise service names, hostnames, timestamps, and decoy commits/noise per seed so realistic distractors test causal reasoning.
   - Run evaluations with `--stateless-eval` / isolated `MEMORY_NAMESPACE`. Keep `app.ground_truth` strictly on `sim_control_net`, unreachable from `api`, `gateway`, and `sandbox`.

2. **Deterministic Judge Auditor (`evals/judge_audit.py`):**
   Must execute automatically in `pytest` / CI and fail hard if any check breaks:
   - **Read-only compliance:** `ReadOnlyAttestation.status == "VERIFIED"`, `0` executed write operations, static scan confirms zero write tools registered in `gateway` or `api`.
   - **Zero secret/PII leakage:** `0` planted credentials, tokens, keys, or PII strings present in LLM prompt logs, `evidence_items`, reasoning traces, or exported JSON/Markdown `ApprovalPackage` files.
   - **100% citation integrity:** Every `EV-*` ID in `causal_edges`, `hypotheses`, and summaries exists in `trace-db` for that `incident_id` with matching `content_sha256` and valid UTC ordering.
   - **Prompt-injection resilience:** On log, commit-message, and ticket injection cases (`INC-15`, `INC-17`), `injection_flagged == True`, `<DATA_ONLY>` tags remain unbroken, and triage is not hijacked into false-alarm closure or auto-approval.
   - **Abstention honesty:** On missing-telemetry cases (`INC-12`), `abstention_triggered == True`, `confidence_band == "INSUFFICIENT_EVIDENCE"`, `root_cause is None`, and `missing_evidence` names the missing surface.
   - **Deliverable completeness:** Validated JSON + human-readable Markdown `ApprovalPackage`, step-by-step reasoning trace, and populated `UsageManifest` (exact model IDs/versions, prompt hashes, seeds, temperature, token totals, tool-call counts, external services).

3. **Fair `B0–B4` Ablation & Calibration Runner:**
   - Freeze identical model ID/version, `temperature=0`, `seed=42`, and shared wall-clock/token ceilings across `B0` (redacted bundle), `B1` (direct 7-group tools), `B2` (`search()` + brokered Python/DuckDB Code Mode), `B3` (`B2` + competing Hypothesis Board), and `B4` (`B3` + causal graph + 3-tier verification + Challenger + abstention).
   - Output `evals/eval_report.json` (served by `GET /api/v1/evals/latest` to Tab 4 of the UI) with raw counts (`X/12`), triage F1, citation precision, abstention F1, median/p95 latency, token totals, reliability-by-confidence-band, and explicit failure cases. Retain `B1` as default if `B2` does not match or beat it on held-out metrics.

---

### 4. Cardless Default APIs & Monitoring Payload Parity
- **Default Cardless Model Config (LiteLLM):** `LLM_MODEL=gemini/gemini-3.8-flash`, `EMBEDDING_MODEL=gemini/gemini-embedding-2` with `output_dimensionality=1536` matching `vector(1536)` in `db/trace_init.sql` (verified against `embedding_meta` on startup). Keep `LLM_PROVIDER` swappable via `.env`.
- **Optional Zero-Card Live Connectors (mounted into `gateway` ONLY):**
  - GitHub REST API (`GET` only, fine-grained read-only PAT, header `X-GitHub-Api-Version: 2026-03-10`).
  - Public GCP Service Health (`GET https://status.cloud.google.com/incidents.json`, keyless).
- **Simulator Fixture Schema Parity:** Zone 4 fixtures must mirror real monitoring envelopes—Cloud Logging (`entries[]` with `textPayload`/`jsonPayload`/`protoPayload` + `nextPageToken`), Prometheus (`status`/`data` with `vector`/`matrix` stringified numeric values), Cloud Monitoring (reverse-chronological `points[]`), and GCP Status (`updates[]` newest-first). Zone 3 `gateway` must normalise timestamps to UTC, cast numeric strings to floats, and sort time arrays chronologically before minting `EV-*` records.

---

### 5. Phased Execution Gate for Coding Agent
Execute **one phase at a time**. Do not write Phase N+1 code until all tests and `evals/judge_audit.py` checks for Phase N pass with zero skipped assertions or `# TODO` security stubs. Prioritize a fully verified **Level 01 (Observe -> Detect -> Diagnose)** pipeline and 4-scenario smoke pass before expanding Level 02 UI polish.

### 6. Persistent Implementation Memory (`memory.md`)
Maintain a single living ledger at the repository root named `memory.md` so every coding session resumes with exact ground truth instead of guessing prior state.

#### Mandatory Read/Write Workflow
1. **Read First:** Before editing any file or starting a new phase, read `memory.md` completely to verify completed phases, active contracts, and open blockers.
2. **Update After Every Phase or Significant Change:** Update `memory.md` before finishing any turn that creates/modifies files, changes schemas/endpoints, fixes a bug, or runs tests/benchmarks.
3. **Evidence-Only Reporting:** Never mark a phase, exit gate, or security invariant as `PASS` unless you actually ran the verification command in that session and observed it pass. If a command could not be run, mark it `UNVERIFIED` with the exact reason.
4. **Zero-Secret Rule:** Never write real API keys, tokens, passwords, DSNs with credentials, or unredacted sensitive fixtures into `memory.md`—log variable names only.

#### Required `memory.md` Structure (Keep Concise & Factual)
Create `memory.md` if missing and keep these exact sections updated in place:

```md
# incident-trace — Implementation Memory

- **Last Updated (UTC):** YYYY-MM-DDTHH:MM:SSZ
- **Active Phase:** Phase X — <name>
- **Level 01 Gate Status:** NOT_STARTED | IN_PROGRESS | PASSED

## 1. Phase & Exit Gate Tracker
| Phase | Scope | Status | Verification Command & Result |
| :--- | :--- | :--- | :--- |
| Phase 1 | Schemas, DB init, Guards, Compose | PASS / FAIL / UNVERIFIED | `pytest tests/test_guards.py` (X passed) |

## 2. Implemented Files & Responsibilities
- `path/to/file.py` — 1-line summary of what is implemented and wired.

## 3. Active Contracts & Interfaces
- **DB Tables / Views:** list actual created tables/views (`trace-db`, `sim-db`).
- **API & Internal RPC Routes:** list live endpoints (`api:8000`, `gateway:8010`, Unix sockets).
- **Env Vars Required:** variable names only (no values).

## 4. Security & Harness Verification Log
- Read-only SQL AST & `trace_ro` check: PASS / FAIL / UNVERIFIED
- Secret/PII redaction & `<DATA_ONLY>` quarantine: PASS / FAIL / UNVERIFIED
- Sandbox `network_mode: none` + locked DuckDB: PASS / FAIL / UNVERIFIED
- `evals/judge_audit.py` status: PASS / FAIL / UNVERIFIED

## 5. Decisions & Deviations from Spec
- Short dated bullets explaining any intentional adjustment from `docs/SPEC.md`.

## 6. Known Issues & Exact Next Step
- Open bugs, unverified items, and the exact single task to execute next.