from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from contextlib import contextmanager

import pytest

from src.core.connections import password_hash, verify_password
from src.gateway import gcp


def test_webhook_password_hash():
    stored = password_hash("test-password")
    assert "test-password" not in stored
    assert verify_password("test-password", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("wrong", "invalid")


def test_readonly_gcp_requests_are_scoped():
    client = MagicMock()
    client.__enter__.return_value = client
    client.request.return_value.status_code = 200
    client.request.return_value.__enter__.return_value = client.request.return_value
    client.request.return_value.iter_content.return_value = [b'{"entries":[]}']
    connection = {"project_id":"test-project", "region":"us-central1",
                  "target_service_account":"reader@test-project.iam.gserviceaccount.com"}
    scope = {"service":"checkout", "timestamp":"2026-01-01T12:00:00+00:00"}
    with patch.object(gcp, "session", return_value=client):
        assert gcp.read(connection, "search_logs", scope, None, None, "ERROR", "", 0)["entries"] == []
        method, url = client.request.call_args.args
        options = client.request.call_args.kwargs
        assert method == "POST" and url.endswith("/entries:list")
        assert options["json"]["resourceNames"] == ["projects/test-project"]
        assert 'resource.labels.service_name="checkout"' in options["json"]["filter"]
        assert options["allow_redirects"] is False
        with pytest.raises(PermissionError):
            gcp.read(connection, "search_logs", scope, None, None, "", "", 1)
        with pytest.raises(PermissionError):
            gcp.read(connection, "delete_service", scope, None, None, "", "", 0)


def test_metrics_request_includes_preincident_window():
    client = MagicMock()
    client.__enter__.return_value = client
    client.request.return_value.status_code = 200
    client.request.return_value.__enter__.return_value = client.request.return_value
    client.request.return_value.iter_content.return_value = [b'{"timeSeries":[]}']
    start = datetime(2026, 1, 1, 12, tzinfo=UTC)
    connection = {"project_id":"test-project", "region":"us-central1", "target_service_account":"reader"}
    with patch.object(gcp, "session", return_value=client):
        gcp.read(connection, "query_metrics", {"service":"checkout","timestamp":start.isoformat()},
                 start, start + timedelta(minutes=5), "", "", 0)
    assert client.request.call_args.kwargs["params"]["interval.startTime"] == (start - timedelta(minutes=5)).isoformat()


def test_monitoring_webhook_authentication_and_project(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from src.api import gcp as api

    connection_id = "00000000-0000-4000-8000-000000000001"
    connection = MagicMock()
    connection.execute.return_value.fetchone.return_value = (
        "user_alice", "test-project", password_hash("test-password"), "VERIFIED")

    @contextmanager
    def database():
        yield connection

    attach = MagicMock(return_value={"triage":"INVESTIGATING"})
    monkeypatch.setattr(api, "db", database)
    monkeypatch.setattr(api, "attach", attach)
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    url = "/api/v1/webhooks/gcp/" + connection_id
    payload = {"version":"1.2", "incident":{"incident_id":"incident-1",
        "scoping_project_id":"test-project", "state":"open", "started_at":1767225600,
        "resource":{"labels":{"service_name":"checkout"}}, "severity":"ERROR"}}
    assert client.post(url, json=payload).status_code == 401
    assert client.post(url, json=payload, auth=(connection_id,"wrong")).status_code == 401
    assert client.post(url, json=payload, auth=(connection_id,"test-password")).status_code == 200
    alert, owner = attach.call_args.args
    assert owner == "user_alice" and alert.service == "checkout" and alert.state == "FIRING"
    payload["incident"]["renotify"] = True
    assert client.post(url, json=payload, auth=(connection_id,"test-password")).json()["status"] == "ignored"
    payload["incident"]["scoping_project_id"] = "other-project"
    payload["incident"]["renotify"] = False
    assert client.post(url, json=payload, auth=(connection_id,"test-password")).status_code == 422
    assert attach.call_count == 1
