import html
import math
from importlib.metadata import version

from src.core.memory import retrieve
from src.graph.signals import context
from src.core.provider import offline
from src.core.schemas import ApprovalPackage, Evidence, UsageManifest
from src.core.store import Jsonb, db, event, ledger
from src.graph.workflow import LIMITS, attestation, plain


def recovery_criteria(items, onset):
    series = plain(onset).rsplit(" ", 1)[0]
    samples = []
    for item in items:
        if item["source"] != "metrics_alerts":
            continue
        metric = Evidence.model_validate(item)
        if metric.injection_flagged or metric.event_time_utc >= onset.event_time_utc:
            continue
        name, _, value = plain(metric).rpartition(" ")
        if name != series:
            continue
        try:
            measured = float(value)
        except ValueError:
            continue
        if math.isfinite(measured):
            samples.append((metric.event_time_utc, measured, metric.evidence_id))
    if samples:
        _, value, ref = max(samples)
        return f"baseline {value:g} ({ref})", f"failures exceed {value:g} or the same error recurs"
    return (
        f"baseline unavailable — verify against pre-incident window "
        f"(no earlier measured sample for the series cited by {onset.evidence_id})",
        "the same error recurs",
    )


def markdown(p):
    lines = [
        f"# TRACE Â· {p.incident_id} Â· v{p.package_version}",
        f"{p.triage} / {p.review_status} / {p.read_only_attestation.status}",
        f"{p.failure_domain} / {p.severity} ? {html.escape(p.classification_basis)}",
        " ".join(p.classification_citations),
        html.escape(" ? ".join(p.dependency_path)),
        " ".join(p.dependency_citations),
        "## Diagnosis",
        html.escape(p.root_cause or "Insufficient evidence"),
        f"Confidence {p.confidence:.2f}",
        " ".join(p.citations),
    ]
    for title, items in [
        ("Confirmed observations", p.confirmed_facts),
        ("Missing evidence", p.missing_evidence),
        ("Advisory plan", p.remediation),
        ("Investigation", [e["stage"] for e in p.trace]),
    ]:
        if items:
            lines.extend(["## " + title, *["- " + html.escape(i) for i in items]])
    return "\n\n".join(lines)


def compile_package(s):
    incident = s["incident_id"]
    rows = retrieve(s, LIMITS)
    a = attestation(incident)
    if a.status != "VERIFIED":
        s.update(
            root_cause=None,
            citations=[],
            abstention_triggered=True,
            confidence=0,
            confidence_band="INSUFFICIENT_EVIDENCE",
        )
        s["missing_evidence"].append("Read-only attestation")
    plan = ["Collect " + m for m in s["missing_evidence"]]
    if s["root_cause"] and s["citations"]:
        entries = {i["evidence_id"]: Evidence.model_validate(i) for i in s["items"]}
        cause, metric, log = [entries[key] for key in s["citations"]]
        symptom = plain(log)
        component, entity, _, request = context(symptom)
        owner = context(plain(cause))[0]
        route = " ? ".join(s.get("dependency_path", [])) or component
        action, hazard, validation = {
            "data_schema": ("restore the prior field contract", "incompatible writes from newer clients", "compare field type and presence with the consumer schema"),
            "iam_network": ("restore the last approved access path", "granting excessive access to unrelated callers", "compare effective permissions and failed connection counts"),
            "pipelines_storage": ("isolate the failing partition and use the last complete snapshot", "stale reads or duplicate processing", "compare watermark lag, row counts and duplicate counts"),
            "code_config": ("stage the previous working configuration", "reintroducing earlier configuration defects", "compare revision-level error counts and dependency timeouts"),
        }[cause.source]
        baseline, trigger = recovery_criteria(s["items"], metric)
        plan = [
            f"Observed impact on {route}, entity {entity}, request {request or 'unidentified'}. {s.get('classification_basis', '')} ({metric.evidence_id}, {log.evidence_id}). Wider impact unknown.",
            f"Mitigation for {owner}: {action} for {entity} in a limited canary. Risk: {hazard}. Evidence: {plain(cause)} ({cause.evidence_id}).",
            f"Permanent fix: reconcile {component} with the approved {owner} revision for {entity}. Add a regression check for '{symptom}' ({log.evidence_id}). Validate compatibility with other consumers before promotion.",
            f"Validate read-only: {validation} for {owner}/{entity}. Compare {component} failure counts against the {baseline} and inspect matching logs.",
            f"Rollback trigger: for {component}, if {trigger}, stop the canary, restore its previous approved {owner} revision and repeat validation.",
        ]
    if s["triage"] in ("DUPLICATE", "FALSE_ALARM"):
        plan = ["Review the correlation and retain the alert record."]
    if not plan or any(
        term in step.lower()
        for term in ("sudo ", "delete from ", "drop table ", "kubectl ", "://")
        for step in plan
    ):
        plan = ["Request manual review of the supporting evidence."]
    stored = ledger(incident)
    evidence = [
        stored[i]
        for i in dict.fromkeys(
            s.get("previous", []) + [e["evidence_id"] for e in s["items"]]
        )
    ]
    evidence.extend(row.model_dump(mode="json") for row in rows)
    event(s, "Human review", attestation=a.status)
    fields = {k: s[k] for k in ApprovalPackage.model_fields if k in s}
    if not s.get("stateless") and s["confirmed_facts"]:
        fields["hypotheses"] = s["hypotheses"] + [
            {
                "origin": "memory",
                "claim": r.content,
            }
            for r in rows
        ]
    usage = UsageManifest(
        models=s["models"],
        tokens=s["tokens"],
        tool_calls=s["calls"],
        code_executions=s["code"],
        external_services=sorted(
            {m["provider"] for m in s["models"] if m["provider"] != "offline_mock"}
        ),
        libraries={
            k: version(k)
            for k in (
                "fastapi",
                "langgraph",
                "duckdb",
                "sqlglot",
                "pydantic",
                "psycopg",
                "detect-secrets",
                "httpx",
                "langgraph-checkpoint-postgres",
            )
        },
        prompt_hashes=s["hashes"],
        configuration={
            "mode": s["mode"],
            "limits": LIMITS,
            "offline_mock_llm": offline(),
        },
    )
    return ApprovalPackage(
        **fields,
        evidence_items=evidence,
        remediation=plan,
        read_only_attestation=a,
        usage_manifest=usage,
    )


def publish(s):
    p = compile_package(s)
    with db() as c:
        elapsed = c.execute(
            "SELECT extract(epoch FROM clock_timestamp()-min(received_at)) FROM incident_alerts WHERE incident_id=%s",
            (p.incident_id,),
        ).fetchone()[0]
        if elapsed is not None:
            p = p.model_copy(update={"intake_to_brief_seconds": float(elapsed)})
        c.execute(
            "INSERT INTO packages VALUES (%s,%s,%s,%s)",
            (
                p.incident_id,
                p.package_version,
                Jsonb(p.model_dump(mode="json")),
                markdown(p),
            ),
        )
        for edge in p.causal_edges:
            c.execute(
                "INSERT INTO causal_edges VALUES (%s,%s,%s)",
                (p.incident_id, p.package_version, Jsonb(edge.model_dump())),
            )
        c.execute(
            "UPDATE incidents SET status='PENDING',version=%s WHERE id=%s",
            (p.package_version, p.incident_id),
        )
    return s
