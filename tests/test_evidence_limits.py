"""Exercise gateway collection and the same receipt metadata consumed by triage."""
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from src.gateway import main as gateway
from src.gateway import tools
from src.graph import workflow
from src.outputs.package_exporter import recovery_criteria
from src.security.gateway_guards import mint


@pytest.fixture
def source_page(monkeypatch):
    body = {}
    connection = MagicMock()
    connection.__enter__.return_value.execute.return_value.fetchone.return_value = (body,)
    monkeypatch.setattr(gateway, "connect", lambda: connection)
    monkeypatch.setattr(gateway, "audit", MagicMock())
    monkeypatch.delenv("TRACE_TELEMETRY_URL", raising=False)
    monkeypatch.setattr(tools, "live", lambda *args: None)
    monkeypatch.setattr(gateway.httpx, "post", MagicMock())
    return body, TestClient(gateway.app)


@pytest.mark.parametrize("source", tools.GROUPS)
def test_source_byte_cap_and_continuation(source_page, source):
    body, client = source_page
    body["onset"] = "2026-01-01T00:02:00Z"
    body["entries"] = [
        {"timestamp":"2026-01-01T00:00:00Z","textPayload":"failure é " * 90},
        {"timestamp":"2026-01-01T00:01:00Z","textPayload":"second record"},
    ]
    name = tools.GROUPS[source][0]
    route = f"/tools/probe/{name}"
    first = client.get(route, params={"max_bytes":256}).raise_for_status().json()
    meta = first["truncation"]
    assert meta["truncated"] and meta["has_more"] and meta["rows_returned"] == 1
    content = first["items"][0]["content"]
    assert len(content.encode()) == meta["bytes_returned"] <= 256
    assert content.endswith("</DATA_ONLY>") and first["next_page_token"] == 1
    last = client.get(route, params={"page_token":1,"max_bytes":256}).raise_for_status().json()
    assert "second record" in last["items"][0]["content"]
    assert not last["truncation"]["has_more"] and last["next_page_token"] is None


def test_partial_empty_log_page_cannot_clear_alert(source_page, monkeypatch):
    body, client = source_page
    def get(url, **kwargs):
        if url.endswith("/query_metrics"):
            body.clear()
            body.update(points=[{"interval":{"endTime":f"2026-01-01T00:0{i}:00Z"},
                                 "value":{"doubleValue":0}} for i in range(3)])
        else:
            body.clear()
            body.update(entries=[], has_more=True)
        return client.get(httpx.URL(url).path, params=kwargs.get("params"))
    monkeypatch.setattr(workflow.httpx, "get", get)
    monkeypatch.setattr(workflow, "save", lambda *args: None)
    monkeypatch.setattr(workflow, "event", lambda s, stage, **kw: s["trace"].append(kw))
    s = dict(incident_id="probe", mode="direct_tools", iterations=0, calls=0,
             tokens=0, start=time.time(), items=[], trace=[], missing_evidence=[], triage="INVESTIGATING")
    workflow.observe(s)
    assert len(s["items"]) == 3 and "search_logs incomplete evidence slice" in s["missing_evidence"]
    assert s["triage"] != "FALSE_ALARM" and s["severity"] == "UNKNOWN"
    assert any(e.get("status") == "NO_DATA" and e["truncation"]["has_more"] for e in s["trace"])


def test_rollback_requires_comparable_preincident_measurement():
    now = datetime.now(UTC)
    def sample(offset, text):
        return mint("probe","metrics_alerts",now+timedelta(seconds=offset),"test",text)
    onset = sample(0,"checkout failures 14")
    items = [s.model_dump() for s in (onset, sample(-1,"other failures 0"),
                                       sample(1,"checkout failures 4"), sample(-2,"checkout failures NaN"))]
    baseline, trigger = recovery_criteria(items, onset)
    assert "baseline unavailable — verify against pre-incident window" in baseline
    assert onset.evidence_id in baseline and trigger == "the same error recurs"
    prior = sample(-3,"checkout failures 2")
    baseline, trigger = recovery_criteria(items+[prior.model_dump()], onset)
    assert prior.evidence_id in baseline and "baseline 2" in baseline and "exceed 2" in trigger
