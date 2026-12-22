# TRACE
Autonomous Incident Intelligence Engine Â· Every diagnosis backed by evidence.

TRACE is a local incident investigation demo. It reads simulated monitoring data, checks whether a change preceded a failure and prepares a versioned report for a human reviewer. Approval never executes a remedy.

## Start

Use Docker Engine with Compose v2 and Linux containers. From this directory run

```sh
docker compose up --build
```

On Windows with Docker inside Ubuntu, run `wsl -d Ubuntu -u root -- docker compose up --build`. Keep the terminal running. The first build downloads Python and Node dependencies. No API key is required. Named volumes retain the generated database credentials, evidence and reviews across restarts.

Open the [war room](http://127.0.0.1:3000) or [API docs](http://127.0.0.1:8000/docs). The demo binds to loopback and assumes one trusted operator. It has no login or production authorization layer. Do not expose these ports publicly.

## Five-minute demo

1. Select INC-01 and click Investigate. The trace shows each read and the comparison against the first failing sample. An existing package opens directly.
2. Open Causal graph. Follow the inferred link from the resource change to the rising failure count. Dashed lines are rejected alternatives. Select an evidence ID for UTC time, redacted content and SHA-256.
3. Investigate INC-03 to see a quarantined directive. INC-04 lacks a supporting change and should produce an abstention. Enter any seeded ID from INC-01 to INC-20 in the search field.
4. Open Approval & evaluation. Download the versioned ZIP for the Markdown and JSON package, decision trace and usage manifest. Send back runs another collection round with the review feedback in the trace. Earlier evidence remains available. Approve stores the supported diagnosis in namespace-scoped memory. Reject closes the case without writing memory.
5. Retrieve a prior version with `GET /api/v1/incidents/INC-01?version=1`. The review endpoint requires an integer expected_version and APPROVE, REJECT or SEND_BACK. A stale request returns 409.

## Verify

```sh
uv sync --python 3.12
uv run pytest -q
docker compose exec gateway python -m evals.isolation gateway
docker compose exec sandbox python -m evals.isolation sandbox
docker compose exec api python -m evals.isolation api
docker compose exec api python -m evals.smoke
python -m evals.run_benchmark --stateless-eval
python -m evals.end_to_end
```

Run both commands on the Compose host with Python 3.12. In WSL use python3 if python is unavailable. The benchmark scorer reads the private answer key after predictions. Stateless runs bypass episodic memory. The script rewrites [the report](evals/eval_report.json). The end-to-end check creates two synthetic test incidents, exercises the web proxy and records both review outcomes, including one approved test memory. The four [sample packages](samples/) include both review formats, trace and per-run usage. [Design document](docs/design_document.pdf) covers architecture and evaluation.

The default B0â€“B4 report is **offline mock wiring verification**. LiteLLM receives a deterministic response selected from the available evidence. A local 1,536-dimensional test vector exercises PostgreSQL. Token counts are simulated. All 20 cases share a fixture grammar, so these results measure the wiring and deterministic checks only. The two planted canaries and gateway audit are checked for each case.

## Configuration and boundaries

For AI Credits, set `OFFLINE_MOCK_LLM=false`, `LLM_PROVIDER=aicredits`, `LLM_BASE_URL=https://aicredits.in/v1`, `LLM_MODEL=openai/google/gemini-3.8-flash` and `EMBEDDING_MODEL=openai/google/gemini-embedding-2` in the local .env. Place the AI Credits key in `GEMINI_API_KEY`. Rebuild with `docker compose up -d --build`. The OpenAI prefix selects LiteLLM's compatible transport. Run `python -m evals.end_to_end --aicredits` on the Compose host to exercise live inference, embeddings and both review outcomes on synthetic data. These calls consume provider credits.

- Copy .env.example to .env only to override defaults. Direct tools are the default. EXECUTION_MODE=code_mode enables signature discovery and the restricted Python expression timeline(group) with locked in-memory DuckDB. Arbitrary Python execution is intentionally unavailable.
- OFFLINE_MOCK_LLM=true is the default. Set it to false for live inference. The API validates the key on startup. Set CHALLENGER_MODEL=openai/google/gemini-4-argon to use Argon for independent review with AI Credits. Stateless evaluations always use LLM_MODEL across all variants.
- Run `python -m evals.run_benchmark --stateless-eval` for offline B0 bundle selection, B1 direct reads, B2 brokered reads, B3 competing selections and B4 verification. Append `--models` only for paid live evaluation.
- The private gateway exposes GET /search?intent=logs and GET /tools/{incident}/{name}. Use query, start and end to filter results. For run_ro_sql supply sql with a bounded SELECT from ro_views.events. The gateway constrains every SELECT to the incident. Run `docker compose exec api python -m evals.tools_live` for all 22 operations against seeded fixtures.
- The evidence-store service writes gateway-minted records to trace-db and performs approved-only hybrid memory retrieval. The gateway records reads in its own SQLite audit volume. The API validates sandbox references against that ledger. Use GET /api/v1/evidence/{evidence_id} to inspect a record.
- GitHub and GCP Service Health default to fixtures. For live reads set GITHUB_ENABLED=true, GITHUB_REPOSITORY=owner/repo and GITHUB_TOKEN to a read-only token, or set GCP_HEALTH_ENABLED=true. Use `docker compose -f docker-compose.yml -f compose.live.yml up -d --build` to attach outbound networking to the gateway. GitHub diff lookup takes a full commit SHA in query. Live endpoints are fixed in the adapter.
- The dashboard assumes a trusted local operator. Feedback is recorded and triggers reinvestigation. Exported reports contain untrusted excerpts.

## Attribution

MIT components include FastAPI, Pydantic, LangGraph, SQLGlot, DuckDB, Next.js, React, React Flow, Recharts, Tailwind CSS and PostCSS. Apache 2.0 components include detect-secrets and TypeScript. LiteLLM uses its open-source distribution. Other required stack components have separate licenses, including psycopg 3 (LGPL), Uvicorn and HTTPX (BSD), PostgreSQL and pgvector (PostgreSQL license). The locked stack therefore needs a license exception if an MIT/Apache-only submission rule applies. No model tokens or external model services were used for the reported offline runs.

## Intake and deployment boundaries

POST a NormalizedAlert to /api/v1/incidents/intake. The server correlates by environment, service or dependency and a five-minute event-time window. Classification uses the first clean log and compares a single failure-count series to its baseline. Increases of 10 or more are HIGH, 3–9 MEDIUM and smaller positive increases LOW. These starting thresholds assume comparable failure counts. Multiple mixed series require further evidence. Dependency evidence can contain service and dependency fields or “service depends on upstream” records. Include service, entity, upstream and trace_id in structured error logs to correlate across services.

For API clients set TRACE_REQUIRE_AUTH=true and supply three separate secrets of at least 32 characters via TRACE_INTAKE_TOKEN, TRACE_READ_TOKEN and TRACE_REVIEW_TOKEN. Send the appropriate Bearer credential. Review includes read access. Local defaults assume one trusted operator. For browser use behind enforced authentication, an authenticated proxy must supply the role header for requests including EventSource and downloads. The dashboard has no built-in login.

To use an existing HTTPS telemetry reader, enable the live Compose override, configure TRACE_TELEMETRY_URL and TRACE_TELEMETRY_TOKEN at the gateway and restrict egress to the reader. The gateway issues GET requests at /<tool_name> under that base with service, environment, entity, window_start, window_end, level, query_substring, numeric page_token and limit. Return entries, Prometheus data, points or updates in gateway normalization format. Mark incomplete pages with has_more. The current verifier treats an incomplete slice as missing evidence. This contract requires a compatible reader deployed by the operator. Direct Cloud Logging, authenticated Pub/Sub push and Cloud Run deployment provenance require additional integration. Use the offline fixture stack for acceptance tests. Select EXECUTION_MODE=code_mode for sandbox acceptance.
