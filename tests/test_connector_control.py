from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from src.gateway import connector_control as control, gcp


def test_google_discovery_uses_owner_and_read_scope(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "test")
    call = MagicMock(side_effect=[
        [{"scopes":[control.READ_SCOPE],"token":"provider-token"}],
        {"projects":[{"state":"ACTIVE","projectId":"demo-project"}]}])
    monkeypatch.setattr(control,"provider_json",call)
    assert control.projects(control.Owner(owner="user_test")) == ["demo-project"]
    assert call.call_args_list[0].args[1].endswith("/users/user_test/oauth_access_tokens/google")
    assert call.call_args_list[1].args[1].endswith("/v3/projects:search")
    assert call.call_args_list[1].kwargs["headers"]["Authorization"] == "Bearer provider-token"


def test_google_token_accepts_paginated_clerk_response(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "test")
    monkeypatch.setattr(control, "provider_json", MagicMock(return_value={
        "data": [{"scopes": [control.READ_SCOPE], "token": "test-token"}], "total_count": 1
    }))
    assert control.google_token("user_alice") == "test-token"


def test_google_token_rejects_missing_scope(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "test")
    monkeypatch.setattr(control, "provider_json", MagicMock(return_value=[
        {"scopes": ["openid"], "token": "test-token"}
    ]))
    with pytest.raises(HTTPException) as error:
        control.google_token("user_alice")
    assert error.value.status_code == 403
    assert error.value.detail == {"reason": "MISSING_GCP_SCOPE", "granted_scopes": ["openid"]}


def test_google_discovery_error_is_sanitized(monkeypatch, caplog):
    import json
    response = MagicMock()
    response.status_code = 403
    response.iter_bytes.return_value = [json.dumps({"error": {
        "status": "PERMISSION_DENIED", "message": "Service disabled token-value",
        "details": [{"reason": "SERVICE_DISABLED", "metadata": {"secret": "hidden"}}]
    }}).encode()]
    stream = MagicMock()
    stream.__enter__.return_value = response
    monkeypatch.setattr(control.httpx, "stream", MagicMock(return_value=stream))
    with pytest.raises(HTTPException) as error:
        control.provider_json("GET", "https://cloudresourcemanager.googleapis.com/v3/projects:search",
                              headers={"Authorization": "Bearer token-value"}, provider="Google project discovery")
    assert error.value.detail["reasons"] == ["SERVICE_DISABLED"]
    assert error.value.detail["http_status"] == 403
    assert "token-value" not in str(error.value.detail) + caplog.text
    assert "hidden" not in str(error.value.detail) + caplog.text


def test_connector_rpc_preserves_discovery_details(monkeypatch):
    from src.api import connector_rpc
    response = MagicMock(status_code=403)
    response.json.return_value = {"detail": {"reason": "MISSING_GCP_SCOPE", "granted_scopes": ["openid"]}}
    client = MagicMock()
    client.__enter__.return_value.post.return_value = response
    monkeypatch.setattr(connector_rpc.httpx, "Client", MagicMock(return_value=client))
    with pytest.raises(HTTPException) as error:
        connector_rpc.request("gcp/projects", owner="user_test")
    assert error.value.detail == {"reason": "MISSING_GCP_SCOPE", "granted_scopes": ["openid"]}


@pytest.mark.parametrize("account,expected", [(7,True),(8,False)])
def test_private_github_installation_owner(monkeypatch,account,expected):
    for name in ("CLIENT_ID","CLIENT_SECRET","SLUG"):
        monkeypatch.setenv("GITHUB_APP_"+name,"test")
    monkeypatch.setattr(control,"provider_json",MagicMock(side_effect=[
        {"access_token":"token"},{"id":7},{"installations":[
            {"id":1,"app_slug":"test","account":{"id":account,"login":"person"}}]}]))
    data = control.Callback(code="fake",installation=1)
    if expected:
        assert control.github_callback(data)["account"] == account
    else:
        with pytest.raises(HTTPException) as error:
            control.github_callback(data)
        assert error.value.status_code == 403


def test_cloud_capability_probes(monkeypatch):
    monkeypatch.setattr(gcp,"connection_session",MagicMock())
    call = MagicMock(return_value={})
    monkeypatch.setattr(gcp,"call",call)
    result = gcp.verify_connection({"project_id":"demo-project","region":"us-central1"})
    assert len(result["checks"]) == 5
    assert set(result["checks"].values()) == {"VERIFIED"}
    assert [item.args[1] for item in call.call_args_list] == ["POST","GET","GET","GET","GET"]


@pytest.mark.parametrize("method,url", [
    ("DELETE","https://storage.googleapis.com/storage/v1/b/example"),
    ("POST","https://bigquery.googleapis.com/bigquery/v2/projects/demo-project/jobs"),
    ("GET","https://example.com/projects/demo-project"),
])
def test_unregistered_gateway_call_is_blocked(method,url):
    client = MagicMock()
    with pytest.raises(PermissionError):
        gcp.call(client,method,url)
    client.request.assert_not_called()
