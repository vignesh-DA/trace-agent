# Connector patterns for TRACE

Reference snapshots: Aurora 6752e12d and HolmesGPT 8b4a82dc. Both are local study copies under the ignored `_refs/` directory.

## Aurora

- `server/utils/providers.py` lists canonical providers and connector route directories. `server/tests/architectural/test_connector_rbac.py` checks route permissions and explicitly identifies callbacks and signed webhook exceptions. A uniform status route in TRACE must still enforce the caller's owner ID on each provider query.
- `server/routes/github/github_webhook.py` verifies the signature before dispatch. Installation identity is a routing key. Callback identity requires a separate provider check before binding it to a workspace.
- `server/routes/gcp/projects.py` delegates project discovery to the connector under a permission check. Discovery, selecting a project, and proving access to telemetry are distinct actions.
- `server/utils/security/read_only_classifier.py` classifies commands, while `output_redaction.py` scrubs results at multiple boundaries. TRACE can avoid a command interpreter entirely by enumerating provider operations.
- `client/src/app/onboarding/components/ConnectorTile.tsx` renders provider configuration and selection state. Connection tiles should display persisted verification outcomes and offer a direct action to resolve a failed probe.

## HolmesGPT

- `holmes/plugins/toolsets/mcp/toolset_mcp.py` scopes initialized MCP sessions to a context manager and applies read timeouts. Its optional allowed-tools filter exposes all discovered tools when empty. TRACE requires an explicit operation entry even when discovery succeeds.
- In this revision GCP and GitHub MCP deployment definitions live under `helm/holmes/templates/mcp-servers/`. The GitHub definition selects toolsets and omits a user-context probe when using installation credentials. Probe with the same credential and operation used in production.
- Observability has separate provider modules such as `holmes/plugins/toolsets/prometheus/prometheus.py`. Filter before returning telemetry, budget excerpts, and propagate partial results. TRACE already records truncation in its gateway response.

## TRACE boundaries

- The Next.js workspace carries a Clerk session. The API derives the owner from its verified subject. Provider tokens, callback parameters and project names alone do not establish ownership.
- Zone 3 should perform provider calls. A dedicated API-to-gateway control socket separates OAuth management from the sandbox broker socket. Provider credentials belong only in the gateway and must never appear in output.
- The isolated sandbox receives bounded evidence. Investigation calls pass through the existing gateway collection, redaction, evidence ID, SHA-256 and ledger pipeline. A connection probe is management status rather than incident evidence.
- Store owner, provider resource IDs, verified capabilities and timestamps in trace-db. Inbound webhook authentication and outbound API read verification prove different things. Show both outcomes separately.
