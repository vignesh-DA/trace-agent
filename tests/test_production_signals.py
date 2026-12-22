from contextlib import contextmanager

import httpx
import pytest

from src.gateway.tools import telemetry
from src.graph.signals import context, dependency_chain, linked


def test_structured_dependency_requires_path_and_matching_request():
    log = '{"service":"consumer","labels":{"entity":"total","upstream":"billing","trace_id":"abc"},"status":500}'
    assert context(log) == ("consumer", "total", "billing", "abc")
    change = "service=billing trace_id=abc entity=total changed"
    assert not linked(log, change, [])
    path, refs = dependency_chain("consumer", "billing", [
        ("a", "consumer depends on relay"),
        ("b", "relay depends on consumer"),
        ("c", "relay depends on billing"),
    ])
    assert refs == ["a", "c"]
    assert linked(log, change, path)
    assert not linked(log, change.replace("abc", "def"), path)


def test_telemetry_reader(monkeypatch):
    scope = dict(service="checkout", environment="stage", timestamp="2026-02-10T12:00:00Z")
    monkeypatch.setenv("TRACE_TELEMETRY_TOKEN", "test-only")
    monkeypatch.setenv("TRACE_TELEMETRY_URL", "http://reader.invalid")
    args = (scope, "search_logs", "payment", None, None, "", "ERROR", "", 12)
    with pytest.raises(PermissionError):
        telemetry(*args)

    @contextmanager
    def respond(method, url, **kwargs):
        assert method == "GET" and url == "https://reader.invalid/search_logs"
        assert kwargs["params"]["environment"] == "stage"
        assert kwargs["params"]["page_token"] == 12
        assert kwargs["params"]["window_start"] == "2026-02-10T11:00:00+00:00"
        assert kwargs["follow_redirects"] is False
        yield httpx.Response(200, request=httpx.Request(method, url), json={"entries":[]})

    monkeypatch.setenv("TRACE_TELEMETRY_URL", "https://reader.invalid")
    monkeypatch.setattr(httpx, "stream", respond)
    assert telemetry(*args) == {"entries":[]}


def test_role_boundaries(monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.main import app

    monkeypatch.setenv("TRACE_REQUIRE_AUTH", "true")
    for role in ("READ", "INTAKE", "REVIEW"):
        monkeypatch.setenv(f"TRACE_{role}_TOKEN", role * 12)
    client = TestClient(app)
    base = "/api/v1/incidents"
    reader = {"Authorization": "Bearer " + "READ" * 12}
    intake = {"Authorization": "Bearer " + "INTAKE" * 12}
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/openapi.json", headers=reader).status_code == 200
    assert client.post(base + "/intake", headers=reader).status_code == 401
    assert client.post(base + "/intake", headers=intake, json={}).status_code == 422
    assert client.post(base + "/A/review", headers=intake).status_code == 401
    assert client.post(base + "/A/review", headers=reader).status_code == 401
