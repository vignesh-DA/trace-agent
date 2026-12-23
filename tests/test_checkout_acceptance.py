"""Run against the offline Compose stack. Seed only synthetic Zone 4 telemetry."""
import concurrent.futures
import json
import os
import subprocess
import time
import uuid
from datetime import UTC,datetime,timedelta

import httpx
import pytest


def compose(*args,stdin=None):
    command=(["wsl","-d","Ubuntu","-u","root","--"] if os.name=="nt" else [])+["docker","compose",*args]
    return subprocess.run(command,input=stdin,text=True,capture_output=True,check=True,timeout=40).stdout.strip()


def sql(service,query):
    return compose("exec","-T",service,"psql","-U","postgres","-v","ON_ERROR_STOP=1","-At",stdin=query)


def seed(environment,denied,t,target=None):
    service="checkout"
    entity="payment_ref"
    def entry(offset,text):
        return {"timestamp":(t+timedelta(seconds=offset)).isoformat(),"textPayload":text,"service":service,"severity":"ERROR"}
    bodies={
        "metrics_alerts":{"data":{"result":[{"metric":{"service":service,"name":"failures"},"values":[[t.timestamp()-300,"0"],[t.timestamp(),"14"]]}]}},
        "logs":{"entries":[entry(1,"checkout HTTP 500 missing field payment_ref")],
                "tools":{"get_audit_events":{"entries":[entry(2,"checkout independent audit payment_ref")]}}},
        "data_schema":{"tools":{"inspect_schema":({"status":403} if denied else {"required_entity":entity,"entries":[entry(-60,"checkout renamed payment_ref")]})}},
        "code_config":{"tools":{"list_deployments":{"entries":[entry(45,"checkout deployment build-29")]}}}
    }
    target = target or f"service/{environment}/checkout"
    for source,payload in bodies.items():
        payload["onset"]=t.isoformat()
        sql("sim-db",f"INSERT INTO app.events VALUES ('{target}','{source}','{json.dumps(payload)}');")


@pytest.mark.parametrize("denied",[False,True],ids=["schema-discovery","schema-denied"])
def test_checkout_acceptance(denied):
    assert compose("exec","-T","api","printenv","OFFLINE_MOCK_LLM").lower()=="true"
    env="accept-"+uuid.uuid4().hex[:12]
    t=datetime.now(UTC).replace(microsecond=0)
    seed(env,denied,t)
    base="http://127.0.0.1:3000/api/v1/incidents"
    with httpx.Client(timeout=120,trust_env=False) as client:
        def deliver(index):
            payload=dict(provider="checkout-monitor",provider_event_id=f"{env}-{index}",source_timestamp_utc=t.isoformat(),service="checkout",environment=env,severity="critical",state="FIRING",fingerprint="500",title="Checkout errors",raw_payload={})
            return client.post(base+"/intake",json=payload).raise_for_status().json()
        start=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(deliver,[*range(14),0]))
        parents={r["incident_id"] for r in results}
        assert len(parents)==1
        key=parents.pop()
        assert sum(r["dispatch"] for r in results)==1
        assert any(r["triage"]=="DUPLICATE" for r in results)
        assert set(sql("trace-db",f"SELECT provider_reference FROM incident_alerts WHERE incident_id='{key}'").splitlines())=={f"{env}-{i}" for i in range(14)}
        url=base+"/"+key
        deadline=start+140
        while time.monotonic()<deadline:
            response=client.get(url)
            if response.status_code==200:break
            time.sleep(.2)
        p=response.raise_for_status().json()
        elapsed=time.monotonic()-start
        print(f"{key} denied={denied} intake_to_brief_seconds={elapsed:.3f}",flush=True)
        assert 0 <= p["intake_to_brief_seconds"] <= elapsed
        assert sql("trace-db",f"SELECT count(*) FROM intake_dispatch WHERE incident_id='{key}'")=="1"
        checks=[e for e in p["trace"] if e.get("tool_name")=="inspect_schema"]
        assert checks and checks[0]["params"]["entity"]=="payment_ref" and checks[0]["rationale"]
        assert checks[0]["hypothesis_id"] and checks[0]["params"]["window_start"]
        assert any(e["stage"]=="Sandbox" for e in p["trace"])
        assert p["read_only_attestation"]["status"]=="VERIFIED"
        if not denied:
            assert p["root_cause"]=="checkout renamed payment_ref"
            citation=checks[0]["citations"][0]
            assert citation in p["citations"] and citation in client.get(url+"?format=md").text
            decoy=next(e["evidence_id"] for e in p["evidence_items"] if "build-29" in e["content"])
            assert any(e["kind"]=="REJECTED" and e["source"]==decoy for e in p["causal_edges"])
            assert all(v in " ".join(p["remediation"]) for v in ("checkout","payment_ref","Rollback trigger","baseline 0"))
        else:
            assert checks[0]["status"]=="PERMISSION_DENIED"
            audit=compose("exec","-T","gateway","python","-c",
                "import sqlite3,sys;print(sqlite3.connect('/audit/log.db').execute('SELECT status FROM gateway_audit_log WHERE incident=? AND source=?',(sys.argv[1],'inspect_schema')).fetchone()[0])",key)
            assert audit=="PERMISSION_DENIED"
            assert p["root_cause"] is None and p["abstention_triggered"] and p["confidence_band"]=="INSUFFICIENT_EVIDENCE"
            assert "inspect_schema PERMISSION_DENIED" in p["missing_evidence"]
            body={"expected_version":1,"action":"SEND_BACK","note":"Check get_audit_events for payment_ref"}
            v2=client.post(url+"/review",json=body).raise_for_status().json()
            assert client.post(url+"/review",json=body).status_code==409
            assert v2["package_version"]==2
            assert v2["intake_to_brief_seconds"] >= p["intake_to_brief_seconds"]
            feedback=next(e for e in v2["trace"] if e["version"]==2 and e.get("hypothesis_id")=="feedback" and e.get("citations"))
            assert feedback["tool_name"]=="get_audit_events" and feedback["params"]["entity"]=="payment_ref"
            ids={e["evidence_id"] for e in v2["evidence_items"]}
            assert set(feedback["citations"])<=ids and {e["evidence_id"] for e in p["evidence_items"]}<=ids


@pytest.mark.parametrize("has_path", [True, False])
def test_cross_service_contract(has_path):
    assert compose("exec", "-T", "api", "printenv", "OFFLINE_MOCK_LLM").lower() == "true"
    env = "cross-" + uuid.uuid4().hex[:10]
    now = datetime.now(UTC).replace(microsecond=0)
    def entry(seconds, **fields):
        return {"timestamp": (now + timedelta(seconds=seconds)).isoformat(), "jsonPayload": fields}
    error = entry(1, message="contract error", upstream="catalog", field="unit_price",
                  service="basket", trace_id="order-42", status=500)
    changes = [
        entry(-40, service="catalog", entity="unit_price", action="renamed", trace_id="order-42"),
        entry(-80, service="catalog", entity="unit_price", action="renamed", trace_id="other"),
    ]
    edges = [entry(-300, service="basket", dependency="proxy")]
    if has_path:
        edges.append(entry(-200, service="proxy", dependency="catalog"))
    bodies = {
        "metrics_alerts":{"data":{"result":[{"metric":{"service":"basket","name":"failures"},
            "values":[[now.timestamp()-60,"1"],[now.timestamp(),"6"]]}]}},
        "logs":{"entries":[error]},
        "history_docs":{"tools":{"get_dependencies":{"entries":edges}}},
        "data_schema":{"tools":{"inspect_schema":{"required_entity":"unit_price","entries":changes}}},
    }
    statements = [f"INSERT INTO app.events VALUES ('service/{env}/basket','{source}','{json.dumps(body)}');"
                  for source,body in bodies.items()]
    sql("sim-db", "\n".join(statements))
    with httpx.Client(timeout=120,trust_env=False) as client:
        base = "http://127.0.0.1:3000/api/v1/incidents"
        payload = dict(provider="monitor",provider_event_id=env,source_timestamp_utc=now.isoformat(),
                       service="basket",environment=env,severity="low",state="FIRING",fingerprint="errors",
                       title="Order failure",raw_payload={})
        incident = client.post(base+"/intake", json=payload).raise_for_status().json()["incident_id"]
        url = base + "/" + incident
        assert "event: done" in client.get(url+"/events").raise_for_status().text
        package = client.get(url).raise_for_status().json()
        assert package["severity"] == "MEDIUM"
        assert package["failure_domain"] == "SCHEMA_CONTRACT"
        assert package["classification_citations"]
        if has_path:
            assert package["dependency_path"] == ["basket","proxy","catalog"]
            assert len(package["dependency_citations"]) == 2
            assert "order-42" in package["root_cause"]
            plan = " ".join(package["remediation"])
            assert all(term in plan for term in ("basket", "catalog", "unit_price", "Risk:", "Rollback trigger", "order-42"))
            assert any(edge["kind"]=="REJECTED" for edge in package["causal_edges"])
        else:
            assert package["root_cause"] is None and package["abstention_triggered"]
            assert any("Dependency path" in message for message in package["missing_evidence"])


def test_forced_challenger_fetches_fresh_audit():
    incident = "challenge-" + uuid.uuid4().hex[:12]
    seed("test", False, datetime.now(UTC).replace(microsecond=0), target=incident)
    script = """
import sys
from unittest.mock import patch
import src.graph.workflow as w
s = w.initial(sys.argv[1], mode="direct_tools")
s["stateless"] = True
w.observe(s)
w.investigate(s)
prior = {item["evidence_id"] for item in s["items"]}
independent = w.independent

def require_audit(candidate, observations, path):
    return any(e.evidence_id not in prior and "independent audit" in e.content
               for e in observations) and independent(candidate, observations, path)

with patch.object(w, "independent", require_audit):
    w.verify(s)
events = s["trace"]
tiers = [e["stage"] for e in events if e["stage"] in
         ("Tier A", "Tier B", "Challenger", "Challenger objection", "Decision")]
assert tiers == ["Tier A","Tier B","Challenger","Challenger objection",
                 "Tier A","Tier B","Challenger","Decision"], tiers
assert [e["accepted"] for e in events if e["stage"] == "Challenger"] == [False, True]
intent = next(e["required_evidence_check"] for e in events if e["stage"] == "Challenger objection")
read = next(e for e in events if e["stage"] == "Read" and e["hypothesis_id"] == "challenger")
assert read["tool_name"] == intent["tool_name"] == "get_audit_events"
assert read["params"] == intent["params"] and read["params"]["entity"] == "payment_ref"
assert read["status"] == "OK" and set(read["citations"]) - prior
assert set(read["citations"]) <= w.ledger(s["incident_id"]).keys()
assert s["root_cause"] == "checkout renamed payment_ref" and not s["abstention_triggered"]
"""
    compose("exec","-T","-e","OFFLINE_MOCK_LLM=true","api","python","-",incident,stdin=script)


def test_committed_intake_survives_interrupted_dispatch():
    # Temporary PostgreSQL tables isolate this worker from the real drain loop.
    script = """
from contextlib import contextmanager
from unittest.mock import Mock, patch
from datetime import UTC, datetime
from src.api import intake, main
from src.core.store import db
from src.core.schemas import NormalizedAlert

with db() as conn:
    conn.execute("CREATE TEMP TABLE incidents(id text PRIMARY KEY,status text,owner_user_id text)")
    conn.execute(intake.DDL.replace("CREATE TABLE IF NOT EXISTS","CREATE TEMP TABLE"))
    conn.commit()
    @contextmanager
    def transaction():
        with conn.transaction():
            yield conn
    alert = NormalizedAlert(provider="test", provider_event_id="interrupt", service="checkout",
        environment="test", severity="high", state="FIRING", fingerprint="test", title="test",
        source_timestamp_utc=datetime.now(UTC), raw_payload={})
    graph = Mock()
    graph.get_state.return_value.values = {}
    graph.invoke.side_effect = [InterruptedError(), None]
    with patch.object(intake,"db",transaction), patch.object(main,"db",transaction),          patch.object(main.app.state,"graph",graph,create=True), patch.object(main,"initial",lambda key: {"incident_id":key}):
        parent = intake.attach(alert)
        assert parent["dispatch"]
        try:
            main.dispatch_pending()
        except InterruptedError:
            pass
        else:
            raise AssertionError("dispatch was not interrupted")
        assert conn.execute("SELECT completed FROM intake_dispatch").fetchall() == [(False,)]
        duplicate = intake.attach(alert)
        assert duplicate["incident_id"] == parent["incident_id"] and not duplicate["dispatch"]
        main.dispatch_pending()
        main.dispatch_pending()
        assert graph.invoke.call_count == 2
        assert conn.execute("SELECT completed FROM intake_dispatch").fetchall() == [(True,)]
        assert conn.execute("SELECT count(*) FROM incident_alerts").fetchone() == (1,)
"""
    compose("exec","-T","api","python","-",stdin=script)
