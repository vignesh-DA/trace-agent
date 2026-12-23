from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from contextlib import contextmanager
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from src.api import auth


@pytest.fixture
def session(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://example.clerk.accounts.dev"
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(auth, "verifier", lambda: (issuer, keys, {"http://localhost:3000"}))
    monkeypatch.setenv("CLERK_ENABLED", "true")
    app = FastAPI()
    app.middleware("http")(auth.enforce_owner)

    @app.get("/api/v1/incidents")
    def listing(request: Request):
        return {"owner": request.state.owner}

    def token(**overrides):
        now = datetime.now(timezone.utc)
        claims = dict(iss=issuer, sub="user_alice", iat=now, exp=now + timedelta(minutes=5),
                      azp="http://localhost:3000")
        claims.update(overrides)
        return jwt.encode(claims, key, algorithm="RS256")

    return TestClient(app), token


def test_clerk_requires_valid_session(session):
    client, token = session
    path = "/api/v1/incidents"
    assert client.get(path).status_code == 401
    for claims in ({"iss": "https://wrong.example"}, {"azp": "https://wrong.example"},
                   {"exp": datetime.now(timezone.utc) - timedelta(seconds=10)}):
        assert client.get(path, headers={"Authorization": "Bearer " + token(**claims)}).status_code == 401
    response = client.get(path, headers={"Authorization": "Bearer " + token()})
    assert response.json() == {"owner": "user_alice"}


def test_personal_mode_blocks_legacy_routes(session):
    client, token = session
    response = client.get("/api/v1/github", headers={"Authorization": "Bearer " + token()})
    assert response.status_code == 404


def test_github_workspace_requires_explicit_owner(session, monkeypatch):
    client, token = session
    monkeypatch.setenv("GITHUB_TRACE_OWNER_USER_ID", "user_alice")
    client.app.add_api_route("/api/v1/github", lambda: {"connected": True}, methods=["GET"])
    assert client.get("/api/v1/github", headers={"Authorization": "Bearer " + token()}).status_code == 200
    assert client.get("/api/v1/github", headers={"Authorization": "Bearer " + token(sub="user_bob")}).status_code == 404
    assert client.post("/api/v1/github/dry-run", headers={"Authorization": "Bearer " + token(sub="user_bob")}).status_code == 404


def test_other_owner_cannot_read_incident_or_evidence(session, monkeypatch):
    client, token = session
    connection = MagicMock()
    connection.execute.return_value.fetchone.return_value = None

    @contextmanager
    def database():
        yield connection

    monkeypatch.setattr(auth, "db", database)
    headers = {"Authorization": "Bearer " + token(sub="user_bob")}
    assert client.get("/api/v1/incidents/INC-alice", headers=headers).status_code == 404
    assert connection.execute.call_args.args[1] == ("INC-alice", "user_bob")
    assert client.get("/api/v1/evidence/EV-alice", headers=headers).status_code == 404
    assert connection.execute.call_args.args[1] == ("EV-alice", "user_bob")


def test_application_requires_clerk_in_personal_mode(monkeypatch):
    from src.api.main import app

    monkeypatch.setenv("CLERK_ENABLED", "true")
    client = TestClient(app)
    assert client.get("/api/v1/incidents").status_code == 401
    assert client.post("/api/v1/connections/gcp", json={}).status_code == 401
