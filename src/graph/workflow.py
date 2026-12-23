"""Bounded investigation with deterministic, independently recomputed evidence checks."""

import hashlib
import html
import os
import math
from src.graph.signals import context, linked, dependency_chain, domain
import time
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import httpx
from langgraph.graph import END, START, StateGraph

from src.core.confidence import confidence, recovered
from src.core.schemas import (
    ChallengerObjection,
    CheckParams,
    Evidence,
    Hypothesis,
    ReadOnlyAttestation,
    ToolCallIntent,
)
from src.core.store import db, event, ledger, save
from src.gateway.tools import TOOLS
from src.graph.model import select

GATE = "http://gateway:8010"
SKILL = Path("skills/universal/SKILL.md").read_text()
LIMITS = {
    k: min(v, max(0, int(os.getenv("MAX_" + k, v))))
    for k, v in {
        "INVESTIGATION_ITERATIONS": 8,
        "TOOL_CALLS": 30,
        "CODE_EXECUTIONS": 6,
        "INVESTIGATION_SECONDS": 90,
        "LLM_TOKENS": 30000,
        "CHALLENGE_ATTEMPTS": 2,
    }.items()
}


def initial(incident, version=1, mode=None):
    with db() as c:
        c.execute(
            "INSERT INTO incidents(id,status) VALUES (%s,'READY') ON CONFLICT DO NOTHING",
            (incident,),
        )
        owner = c.execute("SELECT owner_user_id FROM incidents WHERE id=%s", (incident,)).fetchone()[0]
    return {
        "incident_id": incident,
        "namespace": owner or os.getenv("MEMORY_NAMESPACE", "demo"),
        "package_version": version,
        "mode": mode or os.getenv("EXECUTION_MODE", "direct_tools"),
        "trace": [],
        "items": [],
        "missing_evidence": [],
        "triage": "INVESTIGATING",
        "start": time.time(),
        "calls": 0,
        "code": 0,
        "tokens": 0,
        "models": [],
        "iterations": 0,
        "hashes": [hashlib.sha256(SKILL.encode()).hexdigest()],
    }


def plain(e):
    return html.unescape(e.content.split(">", 1)[1].rsplit("<", 1)[0])


def exhausted(s):
    return any(
        n >= LIMITS[key]
        for key, n in [
            ("INVESTIGATION_ITERATIONS", s["iterations"]),
            ("TOOL_CALLS", s["calls"]),
            ("INVESTIGATION_SECONDS", time.time() - s["start"]),
            ("LLM_TOKENS", s["tokens"]),
        ]
    )


def read(s, group, intent=None):
    if exhausted(s):
        s["missing_evidence"].append("Budget exhausted before " + group)
        return
    incident = s["incident_id"]
    tool = (
        intent.tool_name
        if intent
        else (
            "query_metrics"
            if group == "metrics_alerts"
            else "search_logs"
            if group == "logs"
            else group
        )
    )
    params = intent.params.model_dump(mode="json") if intent else {}
    details = (
        intent.model_dump(mode="json")
        if intent
        else {
            "hypothesis_id": "triage",
            "tool_name": tool,
            "params": params,
            "rationale": "Establish the symptom and baseline",
        }
    )
    code = s["mode"] == "code_mode" and group != "metrics_alerts"
    if code and s["code"] >= LIMITS["CODE_EXECUTIONS"]:
        s["missing_evidence"].append("Code budget: " + group)
        return
    s["calls"] += 1
    s["iterations"] += 1
    timeout = min(
        8, max(0.1, LIMITS["INVESTIGATION_SECONDS"] - time.time() + s["start"])
    )
    try:
        if code:
            s["code"] += 1
            with httpx.Client(
                transport=httpx.HTTPTransport(uds="/run/sandbox/exec.sock"),
                timeout=timeout,
            ) as client:
                r = client.post(
                    "http://sandbox/execute",
                    json={
                        "incident_id": incident,
                        "script": f"timeline('{tool}')",
                        "params": params,
                    },
                )
        else:
            route = "tools" if tool in TOOLS else "read"
            r = httpx.get(
                f"{GATE}/{route}/{incident}/{tool}", params=params, timeout=timeout
            )
        data = r.raise_for_status().json()
        items = [Evidence.model_validate(i) for i in data["items"]]
        save(incident, items, data.get("references", []))
        s["items"].extend(i.model_dump(mode="json") for i in items)
        status = data["status"]
        meta = data.get("truncation", {})
        if meta.get("truncated") or meta.get("has_more"):
            s["missing_evidence"].append(tool + " incomplete evidence slice")
        event(
            s,
            "Sandbox" if code else "Read",
            source=group,
            status=status,
            call=data["tool_call_id"],
            citations=[i.evidence_id for i in items],
            truncation=meta,
            **details,
        )
    except (httpx.HTTPError, ValueError, KeyError):
        status = "SOURCE_UNAVAILABLE"
        event(s, "Read", source=group, status=status, **details)
    if status not in ("OK", "NO_DATA"):
        s["missing_evidence"].append(tool + " " + status)
    return status


def observe(s):
    read(s, "metrics_alerts")
    read(s, "logs")
    metrics = [
        Evidence.model_validate(i)
        for i in s["items"]
        if i["source"] == "metrics_alerts"
    ]
    series = {plain(e).rsplit(" ", 1)[0] for e in metrics}
    if len(series) > 1 or any(e.injection_flagged for e in metrics):
        s["missing_evidence"].append("Ambiguous or quarantined metric series")
        metrics = []
    values = []
    for e in metrics:
        try:
            value = float(plain(e).split()[-1])
            if not math.isfinite(value):
                raise ValueError
            values.append(value)
        except (IndexError, ValueError):
            s["missing_evidence"].append("numeric metric")
    alerts = [
        i for i in s["items"] if i["source"] == "logs" and not i["injection_flagged"]
    ]
    if (
        len(values) >= 3
        and max(values) == min(values) == 0
        and not alerts
        and not s["missing_evidence"]
    ):
        s["triage"] = "FALSE_ALARM"
    elif len(values) >= 2 and max(values) > values[0]:
        s["triage"] = "ACTIVE"
        if values[-1] <= values[0]:
            s["triage"] = "RECOVERING"
    else:
        s["missing_evidence"].append("metrics_alerts baseline and deviation")
    severity = "UNKNOWN"
    basis = "No comparable failure baseline"
    if s["triage"] == "FALSE_ALARM":
        severity, basis = "NONE", "Three or more zero samples and no error evidence"
    elif s["triage"] in ("ACTIVE", "RECOVERING"):
        delta = max(values) - values[0]
        severity = "HIGH" if delta >= 10 else "MEDIUM" if delta >= 3 else "LOW"
        basis = f"Peak failure signal {max(values):g} vs baseline {values[0]:g}, increase {delta:g}"
    symptom = plain(Evidence.model_validate(alerts[0])) if alerts else ""
    s.update(severity=severity, classification_basis=basis,
             failure_domain=domain(symptom),
             classification_citations=[m.evidence_id for m in metrics] + [a["evidence_id"] for a in alerts[:1]])
    event(s, "Classification", severity=severity, failure_domain=s["failure_domain"], basis=basis,
          citations=s["classification_citations"])
    if (
        metrics
        and alerts
        and "alert_id=" in alerts[0]["content"]
        and not s.get("stateless")
        and s["triage"] == "ACTIVE"
    ):
        from src.core.store import db

        with db() as conn:
            duplicate = conn.execute(
                """SELECT incident_id FROM packages
            WHERE incident_id<>%s AND package->>'triage'='ACTIVE'
            AND incident_id IN (SELECT id FROM incidents WHERE owner_user_id IS NOT DISTINCT FROM
                (SELECT owner_user_id FROM incidents WHERE id=%s))
            AND package->>'review_status'='PENDING'
            AND EXISTS (SELECT FROM jsonb_array_elements(package->'evidence_items') e
              WHERE e->>'source'='logs' AND e->>'event_time_utc'=%s
              AND split_part(e->>'content','>',2)=%s) LIMIT 1""",
                (
                    s["incident_id"],
                    s["incident_id"],
                    alerts[0]["event_time_utc"],
                    alerts[0]["content"].split(">", 1)[1].split(">")[0],
                ),
            ).fetchone()
            if duplicate:
                s["triage"] = "DUPLICATE"
                s["duplicate_of"] = duplicate[0]
    event(
        s,
        "Triage",
        decision=s["triage"],
        samples=values,
        duplicate_of=s.get("duplicate_of"),
    )
    return s


def investigate(s):
    if s["triage"] in ("FALSE_ALARM", "DUPLICATE"):
        return s
    logs = [
        Evidence.model_validate(i)
        for i in s["items"]
        if i["source"] == "logs" and not i["injection_flagged"]
    ]
    if not logs:
        return s
    symptom = plain(logs[0])
    service, entity, upstream, _ = context(symptom)
    if not service or not entity:
        s["missing_evidence"].append("Identifiable failing service and entity")
        return s
    observed = logs[0].event_time_utc
    params = CheckParams(
        entity=entity,
        window_start=observed - timedelta(hours=1),
        window_end=observed + timedelta(minutes=5),
    )
    rules = [
        (
            ("field", "column", "schema", "contract", "index", "table", "conversion"),
            "inspect_schema",
            "Schema drift",
            "schema-drift",
        ),
        (
            ("permission", "denied", "route", "tls", "certificate", "unreachable"),
            "check_network_path",
            "Access or connectivity change",
            "iam-auth-net",
        ),
        (
            (
                "storage",
                "bucket",
                "partition",
                "consumer",
                "lag",
                "schedule",
                "freshness",
            ),
            "list_pipeline_runs",
            "Upstream delivery failure",
            "pipeline-backpressure",
        ),
        (
            ("refused", "pool", "quota", "region", "cache", "endpoint"),
            "read_config",
            "Configuration change",
            "api-quota-dep",
        ),
    ]
    ranked = sorted(rules, key=lambda r: -sum(term in symptom.lower() for term in r[0]))

    def check(tool, subject, why, hid):
        return ToolCallIntent(
            hypothesis_id=hid,
            tool_name=tool,
            params=params.model_copy(update={"entity": subject}),
            rationale=why,
        )

    def execute(intent, claim, origin):
        h = Hypothesis(
            claim=claim, status="OPEN", origin=origin, next_falsification_check=intent
        )
        event(s, "Hypothesis", **h.model_dump(mode="json"))
        before = len(s["items"])
        status = read(s, TOOLS[intent.tool_name], intent)
        found = s["items"][before:]
        outcome = (
            "BLOCKED"
            if status not in ("OK", "NO_DATA")
            else "WEAKENED"
            if not found
            else "FALSIFIED"
            if all(Evidence.model_validate(i).event_time_utc > observed for i in found)
            else "WEAKENED"
            if intent.tool_name not in ("list_deployments", "get_audit_events", "get_trace", "search_logs", "query_metrics")
            and not any(not i["injection_flagged"] and linked(symptom, plain(Evidence.model_validate(i)), s.get("dependency_path", [])) for i in found)
            else "SUPPORTED"
        )
        h = h.model_copy(
            update={"status": outcome, "citations": [i["evidence_id"] for i in found]}
        )
        s.setdefault("board", []).append(h.model_dump(mode="json"))
        event(s, "Check result", hypothesis_id=intent.hypothesis_id, status=outcome)
        return outcome

    if upstream and upstream != service:
        begin = len(s["items"])
        read(s, "history_docs", check("get_dependencies", "", "Trace the failing upstream service", "dependency"))
        relations = [Evidence.model_validate(i) for i in s["items"][begin:]]
        path, refs = dependency_chain(service, upstream, [
            (i.evidence_id, plain(i)) for i in relations if not i.injection_flagged and i.event_time_utc <= observed
        ])
        s.update(dependency_path=path, dependency_citations=refs)
        event(s, "Dependency path", services=path, citations=refs)
        if not path:
            s["missing_evidence"].append(f"Dependency path from {service} to {upstream}")
    note = s.get("review_note", "")
    if note:
        import re

        name = next(
            (
                k
                for k in ToolCallIntent.model_fields["tool_name"].annotation.__args__
                if k in note.lower()
            ),
            None,
        )
        if not name:
            name = next(
                (
                    v
                    for k, v in (
                        ("audit", "get_audit_events"),
                        ("trace", "get_trace"),
                        ("metric", "query_metrics"),
                        ("schema", "inspect_schema"),
                        ("log", "search_logs"),
                    )
                    if k in note.lower()
                ),
                "search_logs",
            )
        match = re.search(r"(?:entity[=: ]+|for +)([a-zA-Z0-9_.-]+)", note)
        execute(
            check(
                name,
                match[1] if match else entity,
                "Reviewer requested: " + note,
                "feedback",
            ),
            note,
            "human_feedback",
        )
    skill = SKILL
    if any(term in symptom.lower() for term in ranked[0][0]):
        skill += "\n" + Path("skills", ranked[0][3], "SKILL.md").read_text()
        s["hashes"].append(hashlib.sha256(skill.encode()).hexdigest())
    pending = {
        tool: check(
            tool,
            entity,
            f"Test {claim.lower()} for {entity} observed in {service}: {symptom}",
            f"H-{index}",
        )
        for index, (_, tool, claim, _) in enumerate(ranked, 1)
    }
    if s["mode"] == "code_mode":
        try:
            available = set()
            for group in {TOOLS[name] for name in pending}:
                signatures = httpx.get(f"{GATE}/search", params={"intent": group}, timeout=2).raise_for_status().json()
                available.update(sig.partition("(")[0] for sig in signatures)
            pending = {name:intent for name,intent in pending.items() if name in available}
            event(s, "Discovery", tools=list(pending))
        except (httpx.HTTPError, ValueError, TypeError):
            s["missing_evidence"].append("Gateway discovery unavailable")
            return s
    while pending and not exhausted(s):
        choices = list(pending)
        choice = (
            select(
                s,
                "Choose the falsification check best supported by the observed symptom and prior outcomes: "
                + str([(h["claim"], h["status"]) for h in s.get("board", [])]),
                choices,
                LIMITS,
                skill,
            )
            if os.getenv("TRACE_MODELS") == "1"
            else choices[0]
        )
        if choice not in pending:
            break
        intent = pending.pop(choice)
        outcome = execute(intent, intent.rationale, "observation")
        if outcome == "SUPPORTED":
            break
        if outcome == "BLOCKED":
            execute(
                check(
                    "get_audit_events",
                    entity,
                    "Look for independent audit evidence after a blocked read",
                    "audit",
                ),
                "Independent audit trail",
                "observation",
            )
            break
    if not exhausted(s):
        execute(
            check(
                "list_deployments",
                service,
                "Compare deployment time with the first failure",
                "deployment",
            ),
            "A deployment preceded the failure",
            "observation",
        )
    return s


def independent(candidate, observations, path=()):
    """Reconstruct competing explanations using only the redacted evidence."""
    symptoms = [
        e for e in observations if e.source == "logs" and not e.injection_flagged
    ]
    for log in symptoms:

        matches = [
            e
            for e in observations
            if e.source not in ("logs", "metrics_alerts", "history_docs")
            and not e.injection_flagged
            and e.event_time_utc <= log.event_time_utc
            and linked(plain(log), plain(e), path)
        ]
        if len(matches) == 1 and candidate == matches[0].evidence_id:
            return True
    return False


def verify(s):
    observations = sorted(
        [Evidence.model_validate(i) for i in s["items"]], key=lambda e: e.event_time_utc
    )
    stored = ledger(s["incident_id"])
    intact = all(
        stored.get(e.evidence_id) == e.model_dump(mode="json")
        and hashlib.sha256(e.content.encode()).hexdigest() == e.content_sha256
        for e in observations
    )
    clean = [e for e in observations if not e.injection_flagged]
    primary = {eid for entry in s["trace"] if entry.get("hypothesis_id") == "triage" and entry["version"] == s["package_version"] for eid in entry.get("citations", [])}
    metrics = [e for e in clean if e.source == "metrics_alerts" and e.evidence_id in primary]
    logs = [e for e in clean if e.source == "logs" and e.evidence_id in primary]
    missing = s["missing_evidence"]
    if intact and s["triage"] in ("FALSE_ALARM", "DUPLICATE"):
        s.update(
            root_cause=None,
            citations=[],
            confidence=0,
            confidence_band="INSUFFICIENT_EVIDENCE",
            abstention_triggered=True,
            missing_evidence=["No independent failure requiring diagnosis"],
            hypotheses=[],
            causal_edges=[],
            confirmed_facts=[f"{e.evidence_id} {plain(e)}" for e in clean],
        )
        event(s, "Decision", triage=s["triage"])
        return s
    if not logs:
        missing.append("logs showing the failing resource")
    if not intact:
        missing.append("ledger integrity")
    onset = None
    if metrics and "numeric metric" not in missing and "Ambiguous or quarantined metric series" not in missing:
        base = float(plain(metrics[0]).split()[-1])
        deviations = [e for e in metrics if float(plain(e).split()[-1]) > base]
        if deviations:
            onset = deviations[0]
            if s["triage"] == "RECOVERING":
                healthy = [
                    e
                    for e in metrics
                    if e.event_time_utc > deviations[-1].event_time_utc
                ]
                if healthy and recovered(
                    healthy_seconds=(
                        healthy[-1].event_time_utc - healthy[0].event_time_utc
                    ).total_seconds(),
                    flaps=sum(
                        a not in deviations and b in deviations
                        for a, b in pairwise(metrics[1:])
                    ),
                    lag=0 if any("lag 0" == plain(e) for e in clean) else 1,
                    failures=float(plain(metrics[-1]).split()[-1]),
                    explained=any("recovery verified" == plain(e) for e in clean),
                ):
                    s["triage"] = "MONITORING_RECOVERED"
    event(s, "Tier A", integrity=intact, onset=onset.evidence_id if onset else None)
    hypotheses = []
    edges = []
    candidates = []
    late = False
    for change in clean:
        if change.source in ("metrics_alerts", "logs", "history_docs"):
            continue

        log = next(
            (e for e in logs if linked(plain(e), plain(change), s.get("dependency_path", []))), None
        )
        valid = bool(
            onset
            and log
            and change.event_time_utc
            <= min(onset.event_time_utc, logs[0].event_time_utc)
        )
        late |= bool(log and not valid)
        hypotheses.append(
            {
                "claim": plain(change),
                "origin": "observation",
                "status": "SUPPORTED" if valid else "REJECTED",
                "citations": [change.evidence_id],
            }
        )
        if onset:
            edges.append(
                {
                    "source": change.evidence_id,
                    "target": onset.evidence_id,
                    "kind": "INFERRED" if valid else "REJECTED",
                }
            )
        if valid:
            candidates.append((change, log))
    if onset and logs and onset.event_time_utc <= logs[0].event_time_utc:
        edges.append(
            {
                "source": onset.evidence_id,
                "target": logs[0].evidence_id,
                "kind": "OBSERVED",
            }
        )
    for ref in s.get("dependency_citations", []):
        if logs:
            edges.append({"source":ref, "target":logs[0].evidence_id, "kind":"OBSERVED"})
    if not candidates:
        missing.append(
            "Pre-onset change affecting the failed resource (code_config, data_schema, iam_network or pipelines_storage)"
        )
    if len(candidates) > 1:
        missing.append("Independent evidence separating competing changes")
    hypotheses.extend(s.get("board", []))
    event(s, "Tier B", hypotheses=hypotheses, contradiction=len(candidates) > 1)
    accepted = False
    if len(candidates) == 1:
        change, log = candidates[0]
        choices = [i.evidence_id for i in clean]
        model_enabled = os.getenv("TRACE_MODELS") == "1"
        if (
            model_enabled
            and select(
                s,
                "Which change best explains the first failure?",
                choices,
                LIMITS,
                SKILL,
            )
            != change.evidence_id
        ):
            missing.append("Semantic corroboration")
        for attempt in [s.get("challenge_reads", 0)]:
            accepted = independent(change.evidence_id, observations, s.get("dependency_path", []))
            if model_enabled:
                accepted = (
                    accepted
                    and select(
                        s,
                        "Independently reconstruct the cause. Return NONE for competing explanations.",
                        choices,
                        LIMITS,
                        SKILL,
                        challenger=True,
                    )
                    == change.evidence_id
                )
            event(s, "Challenger", attempt=attempt + 1, accepted=accepted)
            if accepted:
                break
        if not accepted and attempt < LIMITS["CHALLENGE_ATTEMPTS"] and not exhausted(s):
            tool = ("get_audit_events", "get_trace")[attempt]
            entity = context(plain(log))[1]
            intent = ToolCallIntent(
                hypothesis_id="challenger",
                tool_name=tool,
                rationale=f"Independently test the proposed cause against {tool} for {entity}",
                params=CheckParams(
                    entity=entity,
                    window_start=onset.event_time_utc - timedelta(hours=1),
                    window_end=log.event_time_utc + timedelta(minutes=5),
                ),
            )
            objection = ChallengerObjection(required_evidence_check=intent)
            event(s, "Challenger objection", **objection.model_dump(mode="json"))
            s["challenge_reads"] = attempt + 1
            read(s, TOOLS[tool], intent)
            return verify(s)
        if not accepted:
            missing.append("Independent corroboration")
    if exhausted(s):
        missing.append("Investigation budget exhausted")
    score = confidence(
        0.9,
        integrity=intact,
        temporal=not late or bool(candidates),
        contradiction=len(candidates) > 1,
        challenged=accepted or not candidates,
        missing=bool(missing),
    )
    abstain = score < 0.6
    s.update(
        root_cause=None if abstain else plain(change),
        citations=[]
        if abstain
        else [change.evidence_id, onset.evidence_id, log.evidence_id],
        confidence=score,
        confidence_band="INSUFFICIENT_EVIDENCE" if abstain else "HIGH",
        abstention_triggered=abstain,
        hypotheses=hypotheses,
        causal_edges=edges,
        confirmed_facts=[f"{e.evidence_id} {plain(e)}" for e in metrics + logs],
    )
    event(s, "Decision", confidence=score, abstained=abstain)
    return s


def attestation(incident):
    try:
        return ReadOnlyAttestation.model_validate(
            httpx.get(f"{GATE}/attest/{incident}", timeout=6).raise_for_status().json()
        )
    except (httpx.HTTPError, ValueError):
        return ReadOnlyAttestation()


def workflow():
    graph = StateGraph(dict)
    graph.add_sequence([observe, investigate, verify])
    graph.add_edge(START, "observe")
    graph.add_edge("verify", END)
    return graph.compile()
