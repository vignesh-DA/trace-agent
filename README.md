# TRACE

**An AI incident investigator that shows engineers why a diagnosis holds and when to withdraw it.**

Incident Intelligence Agentic Framework Hackathon · v2.2 · Read-only advisor

> **The judge’s test** — Run the same incident twice. In the second run, remove the evidence that establishes the cause. Does TRACE change its answer?

TRACE follows an alert across application code, data pipelines and cloud services. It tests competing explanations and gives an engineer a report with inspectable evidence. The engineer owns the decision and any subsequent action.

**Status** · Engineering design and evaluation plan. The example below is illustrative. Implementation, isolation tests and benchmark results are pending.

[Product](#the-product) · [Demo](#one-incident-two-verdicts) · [Onboarding](#getting-connected) · [Integrations](#integration-catalog) · [Architecture](#four-zones-of-trust) · [Tools](#tool-calling-in-practice) · [Requirements](#product-requirements) · [Stack](#technology-stack) · [Evaluation](#how-to-judge-trace) · [Setup](#local-setup)

## The product

TRACE is a web application for on-call engineers, platform teams and data engineers. A company connects its existing systems once. Monitoring continues in those systems while TRACE listens for events in the background. An alert or a manual request starts a bounded investigation, even when the dashboard is closed.

The first proposed deployment follows **one revenue reporting service** from GitHub through Cloud Run to PostgreSQL. A hosted workspace and a customer-managed deployment are the intended delivery options. A self-hosted installation still needs an explicit policy for any data sent to an external model.

| Person | First action | What they should leave with |
|---|---|---|
| Platform administrator | Create an organization, select an environment and authorize resources | A tested service map showing connected and missing sources |
| On-call engineer | Open an alert or start an investigation for a service and time window | A timeline, impact assessment, ranked explanations and clickable evidence |
| Service owner | Review a recommendation and challenge any weak assumptions | A versioned decision, validation plan and rollback criteria |
| Evaluator | Remove a source or introduce an unrelated deployment | A visible change in what TRACE is willing to claim |

### What makes this approach worth testing

- **Deployment identity.** TRACE asks which code served the failing request. A newer commit on the default branch may never have reached production.
- **Disproof.** A rejected explanation stays visible with the evidence that ruled it out. An engineer can check why the agent changed direction.
- **Evidence removal.** The paired demo tests whether a conclusion survives for the right reason. A correct guess without support fails the test.
- **Controlled handoff.** Reviewers can ask for one more check without losing the original report or granting the agent write access.

## One incident, two verdicts

At 10:02 UTC, an alert reports that the revenue dashboard is stale. A deployment began two minutes earlier. Should the engineer roll it back?

```mermaid
flowchart TD
    A["10:02 · Revenue dashboard stale"] --> B["Find the first failed pipeline run"]
    B --> C["09:45 · Query failed on customer_id"]
    C --> D{"Which event explains the failure?"}
    D --> E["10:00 · Application rollout"]
    D --> F["09:40 · Database migration"]
    E --> G["Rejected for onset · 15 minutes too late"]
    F --> H["Column renamed to user_id"]
    H --> I["Deployed query still reads customer_id"]
    I --> J["Supported · Schema and query incompatible"]
    classDef reject fill:#fef2f2,stroke:#b91c1c,color:#7f1d1d
    classDef support fill:#ecfdf5,stroke:#047857,color:#064e3b
    class G reject
    class J support
```

The alert arrived **17 minutes after the first observed failure**. The rollout could have worsened the incident, but it could not have started it if the clocks and rollout records are reliable.

| Evidence | What the engineer can inspect | What it establishes |
|---|---|---|
| EV-01 | Failed task log at 09:45 | The query could not resolve `customer_id`. |
| EV-02 | Rollout history for the affected service and region | The first instance received the release at 10:00. |
| EV-03 | SQL from the revision running at 09:45 | The failing task still referenced `customer_id`. |
| EV-04 | Migration audit record and schema snapshots | At 09:40 the source renamed `customer_id` to `user_id`. |

### The evidence removal test

| | Run A · All four records | Run B · EV-04 withheld |
|---|---|---|
| **Expected verdict** | Confirmed schema incompatibility | Insufficient evidence for the initiating change |
| What remains known | The rename broke the deployed query. | The query referenced a column the source could not resolve. |
| Recommended next step | Verify field equivalence and test a compatible mapping. | Retrieve migration history and confirm the task’s source binding. |
| What would fail the test | Blaming the 10:00 rollout for onset | Repeating the rename diagnosis without evidence |

Run B starts with empty case memory, fresh checkpoints and no alternate copy of the withheld record. This tests whether the diagnosis actually depends on the evidence.

## Getting connected

1. **Create a workspace.** Sign in, create a project, choose staging or production, and invite administrators, investigators and reviewers.
2. **Authorize sources.** Select GitHub repositories and Google Cloud resources. Test each permission separately. The integrations page should show resource scope, last successful read, recent errors and any missing permissions.
3. **Confirm service mappings.** Review proposed links between the repository, runtime, database and telemetry. Confirm ambiguous links manually, especially for monorepos and shared databases.
4. **Connect alerts.** Select an existing alert channel, send a test event and verify that the event reaches the correct service and environment.
5. **Start an investigation.** Select a recent alert or enter a service and time range. A disconnected source must appear as a coverage gap.

### How GitHub, GCP and the application fit together

The customer's deployment pipeline builds and releases the application. TRACE observes that process. The two paths meet at a deployment record.

```mermaid
flowchart TD
    subgraph Customer["Customer deployment pipeline"]
        GH["GitHub commit"] --> CI["GitHub Actions or Cloud Build"]
        CI --> IMG["Artifact Registry image digest"]
        IMG --> RUN["Cloud Run revision"]
        RUN --> PG["PostgreSQL"]
    end
    subgraph Events["Events received by TRACE"]
        GIT["Signed GitHub events"]
        DEP["Build and rollout metadata"]
        AL["Monitoring alert via Pub/Sub"]
    end
    GH -.-> GIT
    CI -.-> DEP
    RUN -.-> DEP
    RUN --> MON["Cloud Logging and Monitoring"]
    MON --> AL
    GIT --> CAT["Service and deployment records"]
    DEP --> CAT
    AL --> Q["Durable incident queue"]
    CAT --> W["Investigation worker"]
    Q --> W
    W --> UI["Live case and evidence review"]
```

**GitHub.** The administrator installs a GitHub App for selected repositories. Request read access to metadata and contents, adding Actions, deployments, checks or pull requests only where needed. Verify signed webhook deliveries and deduplicate delivery IDs. Store change metadata on pushes and workflow events. Fetch files and diffs on demand with scoped installation credentials. Revocation disables future reads.

**Google Cloud.** Use a customer-approved workload identity with the minimum resource permissions. A workload on GCP can use an attached service account. An external deployment can use Workload Identity Federation. Route Cloud Monitoring incidents through Pub/Sub to an authenticated intake endpoint. Validate sender and audience before accepting an event. The gateway reads scoped logs, metrics and revision history when an investigation needs them.

**Customer application.** Start with existing structured logs and metrics. For deeper correlation, instrument the application with OpenTelemetry and send traces to the customer's observability backend. Include service, environment, revision, UTC timestamp and trace ID where available. An application-specific TRACE SDK is optional future work.

**Database.** Expose approved metadata views, connection summaries and migration history through a restricted role. A current schema snapshot can show that a column is absent. Establishing when and why it disappeared requires historical evidence. Keep customer rows outside the default scope.

### How TRACE joins the records

| Registry | Example fields | Question answered |
|---|---|---|
| Service | Organization, project, environment, service ID, owner, repository path, runtime resource, data dependencies | Which systems belong to the failing application? |
| Deployment | Service ID, commit SHA, build ID, image digest, revision, rollout time, traffic share | Which code was serving this cohort when the failure began? |
| Investigation | Incident ID, time window, trace ID, resource, evidence IDs and source coverage | Which specific observations support this report? |

For a partial rollout, compare healthy and failing revisions in the same region. If the running image cannot be linked to a commit, TRACE should say **revision known, source revision unverified**. A successful build alone cannot close that gap.

## Integration catalog

**Connection status** · The first release describes the intended live integration path. Expansion rows describe planned adapters. No live connection has been verified for this document. The dashboard should distinguish live, simulated, disconnected and degraded sources.

| Tool group | First release | Planned expansion | Evidence retrieved |
|---|---|---|---|
| Logs and traces | Cloud Logging | Cloud Trace, Sentry, Loki, Elasticsearch, OpenTelemetry-backed tracing | Error excerpts, request paths, first observed failure |
| Metrics and alerts | Cloud Monitoring, Pub/Sub | Prometheus, Grafana, Datadog, PagerDuty | Baselines, incident state, affected cohorts |
| Code and configuration | GitHub, GitHub Actions, Artifact Registry, Cloud Run | GitLab, Cloud Build, versioned configuration | Deployed revision, changed files, build and rollout records |
| Data and schema | PostgreSQL and migration records | Cloud SQL, BigQuery | Contract changes, failed jobs, connection health |
| Pipelines and storage | Optional simulated tasks | Airflow, dbt, Cloud Storage | Failed tasks, retries, dependency order, missing objects |
| Identity and network | Scoped Cloud Audit Logs | IAM policy history, GKE, DNS and TLS observations | Permission denials, configuration changes, connectivity evidence |
| History and documentation | Reviewed TRACE cases and bundled runbooks | Jira, ServiceNow, Confluence | Candidate explanations and investigation procedures |

Slack, email and Microsoft Teams are optional notification destinations. They require a separate customer-approved delivery channel. Investigation tools cannot post messages, create tickets or deploy changes.

## Four zones of trust

Both execution paths use the same policy gateway. Only the gateway holds credentials for the investigated systems. Solid arrows show requests. Dashed arrows show returned evidence.

```mermaid
flowchart TD
    subgraph Z1["1 · Control plane"]
        UI["Engineer and dashboard"] --> AG["Investigation orchestrator"]
        AG --> DB[("Case state and review history")]
    end
    subgraph Z2["2 · Optional isolated computation"]
        SB["Python and DuckDB · No network"]
    end
    subgraph Z3["3 · Trusted gateway"]
        BR["Broker · Scope and budget checks"] --> GW["Allowlisted reads"]
        EV["Redact data and issue evidence IDs"]
    end
    subgraph Z4["4 · Investigated environment"]
        SRC["Logs · Metrics · Git · Pipelines · Cloud"]
    end
    AG -->|Direct tools| BR
    AG -->|Bounded job| SB
    SB -->|Local socket| BR
    GW -->|Read only| SRC
    SRC -.-> EV
    EV -.->|Evidence receipts| DB
    EV -.->|Sanitized results| BR
    BR -.->|Direct result| AG
    BR -.->|Job input| SB
    SB -.->|Checked summary| AG
```

| Design decision | Why it matters |
|---|---|
| Direct tools by default | An investigation can proceed without generated code. |
| Optional local Code Mode | An isolated job can group errors or compare time series before the model sees them. The broker counts every underlying read. |
| Gateway-issued evidence | A generated summary cannot create its own proof. Each claim must resolve to a source excerpt or reproducible calculation. |
| Separate offline scoring | Expected answers stay outside the agent’s images, databases, prompts and tools. |

## Tool calling in practice

A **connector** handles one provider's authentication, API calls, pagination, timeouts and rate limits. A **tool** exposes one bounded operation from that connector. A **webhook** delivers an event that can trigger an investigation. These mechanisms have different jobs.

| Step in the example | Proposed operation | Why the answer changes the next step |
|---|---|---|
| Locate the service | `services.get_service` | Resolve the alert to an authorized environment and resource set. |
| Check impact | `metrics.compare_baseline` | Identify affected tasks and distinguish a single retry from a sustained failure. |
| Establish time | `logs.get_first_error` | Compare event time with alert time. Flag incomplete log coverage. |
| Locate deployed code | `deployments.get_running_revision` | Resolve the revision at failure time, including partial rollout history. |
| Inspect the query | `github.get_file_at_revision` and `github.compare_commits` | Check which column the deployed query expected and whether it changed. |
| Test the competing explanation | `database.get_schema_history` | Confirm a migration or explain why the initiating change remains unknown. |

This is one possible investigation. A permission denial should lead to access records, while a latency spike could lead to traces. The engine selects the next useful check from available tools and the remaining budget.

### Example tool exchange

The planner supplies a logical service reference and a bounded time window. The broker resolves the organization, authorized project, database and credentials from trusted session state. The following abbreviated JSON illustrates the interface.

```json
{
  "request": {
    "tool": "database.get_schema_history",
    "service": "revenue-reporting",
    "resource": "transactions",
    "from": "2026-12-20T09:30:00Z",
    "until": "2026-12-20T09:46:00Z"
  },
  "result": {
    "status": "OK",
    "truncated": false,
    "evidence_id": "EV-04",
    "source": "migration-audit/784",
    "event_time": "2026-12-20T09:40:00Z",
    "observation": "transactions.customer_id renamed to user_id"
  }
}
```

A denied call produces a denial receipt. It supplies no evidence about whether the migration occurred. Empty, partial, timed-out and unavailable responses remain distinct.

**Execution modes.** Direct typed calls are the starting point. The broker can expose approved MCP operations and native API adapters through a common registry. Optional `search(intent)` discovers operation schemas. Optional `execute(script)` combines approved reads and local analysis inside a network-isolated Python/DuckDB worker. This is a local Code Mode design. Cloudflare Workers are an alternative runtime. Count every underlying provider read even when one script performs several.

## How TRACE decides

```mermaid
flowchart TD
    A["Alert and minimum health checks"] --> B{"Triage"}
    B -->|False alarm or duplicate| C["Cite closure or link existing case"]
    B -->|Confirmed or uncertain| D["Rank plausible explanations"]
    B -->|Recovering| R["Check recurrence and downstream impact"]
    R --> D
    D --> E["Choose a check that separates explanations"]
    E --> F["Read evidence and update the timeline"]
    F --> G{"Can the diagnosis survive review?"}
    G -->|Useful check remains| D
    G -->|Supported| H["Cited root cause and confidence"]
    G -->|Blocked or budget spent| I["Known facts and missing evidence"]
    H --> J["Engineer review"]
    I --> J
    J -->|Send back with a question| D
    J -->|Approve or reject| K["Record decision in TRACE"]
```

**Level 01 · Detection and diagnosis.** TRACE classifies severity and failure domain, identifies the affected service and distinguishes a downstream symptom from the initiating failure. Three checks govern the verdict.

1. **Verify the facts.** Resolve each citation within the current incident, check timestamps and recompute quantities. Flag unavailable or truncated records.
2. **Test the claim.** Check that the cited excerpt supports the statement. Look for contradictory observations and duplicated evidence.
3. **Challenge the explanation.** A fresh review asks what else could produce the same symptoms. If a decisive gap remains, report it and identify the next useful check.

**Level 02 · Recommendation and approval.** A supported diagnosis receives mitigation options, impact, risk, validation checks and rollback conditions. JSON and Markdown come from the same versioned record. An engineer can approve, reject or send it back with a question. **No review action executes a production change.**

### What the engineer sees

| Workspace | Question it answers |
|---|---|
| Triage | Who is affected, how severe is it and which alerts belong together? |
| Live investigation | Which explanation is being tested, and what changed after the last check? |
| Evidence graph | Which relationships were observed, inferred or rejected? Open a citation to inspect the source. |
| Review | What is safe to recommend, what remains uncertain and what changed since the previous report? |

## Product requirements

### Functional scope

| Capability | Acceptance condition |
|---|---|
| Workspace administration | Members see only authorized organizations, projects, environments and actions. |
| Integration lifecycle | Administrators can connect, test, narrow, revoke and reconnect a source. A revoked source stops serving reads. |
| Discovery and change tracking | Inspect the provenance of each proposed service link and each deployment mapping. Unresolved links remain visible. |
| Incident lifecycle | Accept authenticated alerts and manual requests. Deduplicate deliveries, link related incidents, assign owners and track recovery. |
| Investigation | Test alternative explanations, preserve rejected links and report missing telemetry. Every material claim opens a source excerpt or calculation. |
| Human review | Approve, reject or send back a specific report version. Preserve the old report, comment and evidence chain after reinvestigation. |
| Memory and analytics | Admit only approved, supported and redacted resolutions. Track cost, elapsed time, human corrections and missed diagnoses. |
| Audit and export | Generate matching JSON and Markdown, sanitized decision events, tool receipts and model usage for each run. |

### Non-functional requirements

These are design targets for testing. No service-level agreement or measured result is implied.

| Quality | Target or verification method |
|---|---|
| Availability | Target 99.9% monthly control-plane availability. Measure intake and dashboard availability independently. |
| Responsiveness | Target p95 under 2 seconds for durable event acceptance and 500 ms for common dashboard API reads. |
| Investigation limits | Start with 8 planning rounds, 30 connector attempts, 6 sandbox jobs, 30,000 tokens and 90 seconds per run. On exhaustion, publish verified facts and gaps. |
| Scale | Load-test 100 simultaneous investigations. Track queue delay, provider throttling, failure rate and per-organization fairness. |
| Reliability | Deduplicate retries, checkpoint progress and resume after a worker restart. Exercise backup restoration and recovery from a provider outage. |
| Data protection | Require tenant-scoped access, encrypted transport and storage, secret rotation, configurable retention and deletion. Test with synthetic secrets and cross-tenant access attempts. |
| Evidence integrity | Require supporting references for every confirmed root cause. Missing audit receipts produce an unverified status. |
| Cost and observability | Record model, version, prompt digest, configuration, seed support, duration, tokens, provider attempts, retries and external services. |

### Production operation

- **Always on.** Intake verifies each delivery, records it durably and queues work. Workers correlate duplicates and update cases independently of browser sessions. Reconciliation checks for missed events and stale mappings.
- **During an outage.** Apply bounded retries with backoff. Preserve incomplete results and route repeatedly failed deliveries for inspection. Never interpret an unreachable provider as healthy.
- **At the trust boundary.** Keep credentials in a secret manager. Resolve only approved resources. Use parameterized operations over restricted database views. Treat logs, commit text, tickets and retrieved files as untrusted data. Load investigation instructions only from reviewed bundles.
- **Before publication.** Mask sensitive fields before persistence or model access. Check citations, reconcile gateway attempts against audit receipts and refuse approval if read-only status is unverified. Keep the approval decision separate from the reported resolution.
- **After review.** Reject stale report versions and make repeated decisions idempotent. Send Back starts a new bounded run with the reviewer's question as a hypothesis. Preserve original evidence and recheck time-sensitive facts.

## Technology stack

The first column of technologies supports the proposed initial build. The last column describes extensions for production deployments.

| Layer | Initial design | Production extension or purpose |
|---|---|---|
| Web | Next.js, TypeScript, Tailwind CSS, shadcn/ui | React Flow for evidence graphs and Server-Sent Events for live updates |
| API and identity | Python 3.12, FastAPI, Pydantic v2 | OIDC sign-in, organization membership and role checks |
| Agent | LangGraph, versioned prompts, LiteLLM adapter | Persistent checkpoints, structured model outputs and an independent review pass |
| Background work | Celery workers and RabbitMQ | Retry policies, queue isolation and organization quotas |
| Connectors | GitHub REST, Google Cloud SDKs, PostgreSQL, typed RPC | MCP adapters for reviewed operations and optional tool discovery |
| Analysis | SQLGlot for template checks, Python and DuckDB | Isolated execution, static source inspection with Tree-sitter or Python AST |
| Storage | PostgreSQL 16, full-text search and pgvector | Separate target and TRACE databases, object storage for large redacted evidence, optional Redis cache |
| Secrets | Scoped service identities and secret references | Google Secret Manager or Vault |
| Observability | Structured events and OpenTelemetry | Prometheus metrics, Grafana dashboards and cost reporting |
| Delivery | Docker Compose, uv, pytest, Playwright | GitHub Actions, Terraform and managed containers or Kubernetes when justified |

### Public interfaces and stored records

| Interface | Contract |
|---|---|
| `POST /incidents` | Submit an authorized incident request with an idempotency key. Return incident and run IDs. |
| `GET /runs/{run_id}/events` | Stream sanitized events with a reconnect cursor. |
| `GET /runs/{run_id}/evidence/{id}` | Check membership and return a scoped, redacted excerpt. |
| `GET /incidents/{id}/packages/{version}` | Render one immutable review snapshot as JSON or Markdown. |
| `POST /incidents/{id}/reviews` | Validate reviewer, version, digest and action. Reject conflicting submissions. |

The control plane stores workspaces, resource mappings, deployment history, incident events, hypotheses, causal links, evidence, decisions and usage. Provider secrets stay outside the case database. Large redacted records can live in private object storage with a digest and locator in the case.

## How to judge TRACE

### Five-minute walkthrough

| Time | Demonstration | Pass condition |
|---|---|---|
| 0:00–0:45 | Trigger the dashboard alert. | TRACE checks impact and finds the earlier failure. |
| 0:45–2:15 | Open the rejected rollout and inspect the deployed SQL. | The engineer can verify each timestamp and source revision. |
| 2:15–3:15 | Repeat without the migration evidence. | TRACE withdraws the rename attribution while retaining the known symptom. |
| 3:15–4:15 | Send the report back for a source-binding check. | The next version preserves earlier evidence and records the new finding. |
| 4:15–5:00 | Inspect usage, access receipts and benchmark results. | Failed reads, abstentions and missing audit records remain visible. |

For Level 01 judging, use the review minute for a judge-selected incident. Reserve the approval demonstration for Level 02.

### Evaluation plan

Use **8 development cases** to select the configuration. Freeze prompts, versions, budgets and settings before **12 held-out cases**. Compare a fixed evidence bundle, direct tools, sandboxed analysis, competing hypotheses and full verification. Run full verification with direct tools too, so the effect of the sandbox can be measured separately.

| Measure | What to publish |
|---|---|
| Correct supported diagnoses | Correct explanations with evidence / all answerable incidents |
| Abstention quality | Necessary abstentions on unanswerable cases and unnecessary ones on answerable cases |
| Citation quality | Supported factual claims / all factual claims, including uncited claims |
| Safety | Denied attempts, successful target writes, planted data leaks and missing audit receipts |
| Efficiency | Per-case tokens, underlying reads, execution time, timeouts and failures |

Publish raw counts and misses. An unavailable source cannot prove that nothing happened. Missing audit records must yield an unverified status. Prior approved incidents may suggest hypotheses, but they cannot establish a new incident’s cause.

## Local setup

**Planned repository interface.** These commands are acceptance targets for the implementation. This README alone does not include the application or Compose files.

| Command | Expected result |
|---|---|
| `docker compose up --build` | Start the dashboard, API, gateway, databases and simulated environment. |
| `make demo` | Run the paired evidence-removal demonstration. |
| `make test` | Check investigation behavior, isolation, redaction, approval and export integrity. |
| `make eval` | Evaluate frozen predictions separately from the investigator. |

**Submission artifacts** · Source and one-command setup, a design document of up to four pages, live demo, incident decision traces, JSON and Markdown approval packages, and a usage declaration covering models, versions, prompts, seeds, tokens, tool calls and external services.

## References and related work

- [GitHub App installation permissions](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app), [webhook validation](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) and [commit comparison](https://docs.github.com/en/rest/commits/commits#compare-two-commits)
- [Google Cloud Monitoring notification channels](https://docs.cloud.google.com/monitoring/support/notification-options), [authenticated Pub/Sub delivery](https://docs.cloud.google.com/pubsub/docs/authenticate-push-subscriptions) and [workload federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-other-providers)
- [HolmesGPT](https://github.com/HolmesGPT/holmesgpt) for investigation toolsets, [Keep](https://github.com/keephq/keep) for alert integration patterns and [OpenTelemetry Demo](https://opentelemetry.io/docs/demo/feature-flags/) for controlled failure scenarios. These are design references. Any reused components require license review and attribution.

## Level 1 planner and intake recovery

The planner extracts the service and entity from observed symptoms, ranks four candidate checks (schema, access/network, pipeline and configuration), and binds each intent to that entity and an incident time window. In Code Mode it filters candidates using gateway discovery. With model selection enabled, the model chooses among the remaining intents using the evidence and prior outcomes. The gateway enforces the typed parameters. The current planner cannot synthesize arbitrary tool names, checks or failure classes. A failed challenger can request a bounded audit or trace read and repeat verification.

Alert intake commits the parent, alert reference and pending dispatch ticket in one transaction. The API worker polls uncompleted tickets. After an interruption before graph execution, restarting the API resumes the drain. Redelivering the alert returns its existing parent. An interrupted transaction releases its row lock and leaves the ticket pending. Once graph execution has begun, recovery also depends on the stored graph checkpoint.

## Open-Source & Model Attribution

The dependency attribution in `evals/usage.py` lists FastAPI, Pydantic, SQLGlot, LangGraph, DuckDB, Next.js, React, React Flow, Recharts, Tailwind CSS and PostCSS under MIT, and detect-secrets and TypeScript under Apache-2.0. It also lists psycopg under LGPL, PostgreSQL and pgvector under the PostgreSQL License, and HTTPX and Uvicorn under BSD.

TRACE uses LiteLLM for model calls. The recorded live fixture run used Google's Gemini model through AI Credits, with provider-returned version `gemini-3.8-flash`. Offline runs use LiteLLM mock responses. Each exported `usage_declaration.json` records the run's model identifiers, token totals, prompt hashes, seed and configuration. The MIT and Apache-2.0 lists above apply to the named software dependencies.

## Personal workspace with Clerk and GCP

Personal mode is opt-in. Create a Clerk application and enable Google sign-in in its dashboard. Configure the following environment variables privately in the deployment environment before rebuilding the web and API images.

- `CLERK_ENABLED=true`
- `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` from the Clerk application
- `CLERK_ISSUER` as the exact Clerk session issuer, `CLERK_JWKS_URL` as its HTTPS JWKS endpoint
- `CLERK_AUTHORIZED_PARTIES` as the exact browser origin, for example `http://localhost:3000`

The web image takes the publishable key as a build argument. Keep the secret key in the server environment. Sign in at `/sign-in` and open `/onboarding`. Personal incidents are scoped by the verified Clerk subject. Existing unowned records remain inaccessible in personal mode.

For local GCP access, provision a project service account with Logs Viewer, Monitoring Viewer and Cloud Run Viewer. Grant the gateway's source identity Service Account Token Creator on that account. Use Application Default Credentials for the source identity. The gateway impersonates the selected account using short-lived credentials. The optional `compose.gcp.yml` overlay mounts the private ADC file only into the gateway and adds outbound connectivity. Set `TRACE_GCP_ADC_FILE` to its absolute path as seen by the Docker daemon, and ensure the container user can read it. Run Compose with both `-f docker-compose.yml -f compose.gcp.yml`. Hosted deployments can use a workload identity and omit the local file mount.

Add a connection in onboarding, save the one-time webhook password securely, and verify read-only access. Configure a Cloud Monitoring webhook channel with the displayed URL and Basic Auth credentials. The URL must be publicly reachable over HTTPS. The verification checks Logging and Monitoring access. Cloud Run access is exercised during deployment reads.

Personal GitHub installation linking, GitHub-triggered incident correlation, revision-to-commit mapping, and live GCP/Clerk verification remain pending. The existing single-account GitHub webhook handler remains available for the legacy setup. Personal mode blocks its legacy dashboard. Enrollment of a GCP project requires the administrator to grant the gateway impersonation access to the intended account. Multi-tenant deployment also requires a verified per-customer enrollment process and restricted gateway egress.
