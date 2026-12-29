"""Management operations on the API-only Unix socket."""
import os
import re
import json
import logging

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, PositiveInt, SecretStr

from src.gateway.github_readonly import inspect_repository
from src.gateway import gcp
from src.security.gateway_guards import redact

control = FastAPI(docs_url=None, openapi_url=None)
READ_SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"
logger = logging.getLogger(__name__)


class Owner(BaseModel):
    owner: str = Field(pattern=r"^user_[A-Za-z0-9_-]+$")


class Repository(BaseModel):
    installation: PositiveInt
    repo: PositiveInt


class Callback(BaseModel):
    installation: int = Field(default=0, ge=0)
    code: SecretStr


class CloudConnection(Owner):
    project_id: str = Field(pattern=r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
    region: str = Field(pattern=r"^[a-z]+-[a-z]+[0-9]+$")
    target_service_account: str = ""


@control.post("/gcp/verify")
def verify_connection(data: CloudConnection):
    return gcp.verify_connection(data.model_dump())


def provider_json(method, url, *, provider="External provider", **options):
    try:
        with httpx.stream(method, url, timeout=12, follow_redirects=False, **options) as response:
            if response.status_code != 200:
                if provider == "Google project discovery":
                    raw = bytearray()
                    for chunk in response.iter_bytes(16384):
                        if len(raw) + len(chunk) > 65536:
                            break
                        raw.extend(chunk)
                    try:
                        payload = json.loads(raw)
                        error = payload.get("error", {})
                        if not isinstance(error, dict):
                            error = {}
                    except (ValueError, AttributeError):
                        error = {}
                    authorization = options.get("headers", {}).get("Authorization", "")
                    token = authorization.removeprefix("Bearer ")
                    def safe(value):
                        if not isinstance(value, str):
                            return ""
                        if token:
                            value = value.replace(token, "[REDACTED]")
                        return redact(value)[:500].replace("\n", " ").replace("\r", " ")
                    details = error.get("details", [])
                    reasons = [safe(item.get("reason")) for item in details[:20] if isinstance(item, dict)] if isinstance(details, list) else []
                    detail = {"http_status": response.status_code, "status": safe(error.get("status")),
                              "message": safe(error.get("message")), "reasons": [reason for reason in reasons if reason]}
                    logger.warning("Google project discovery error: %s", detail)
                    raise HTTPException(response.status_code, detail)
                if response.status_code in (401, 403):
                    raise HTTPException(403, f"{provider} authorization was denied. Check consent and permissions.")
                raise HTTPException(502, f"{provider} request failed (HTTP {response.status_code}).")
            data = bytearray()
            for chunk in response.iter_bytes(16384):
                if len(data) + len(chunk) > 1048576:
                    raise HTTPException(502, "Provider response exceeds limit")
                data.extend(chunk)
            return json.loads(data)
    except (ValueError, httpx.HTTPError):
        raise HTTPException(502, f"{provider} is unavailable. Check the gateway network.") from None


def google_token(owner):
    key = os.getenv("CLERK_SECRET_KEY")
    if not key or not re.fullmatch(r"user_[A-Za-z0-9_-]+", owner):
        raise HTTPException(403, "Google authorization required")
    rows = provider_json("GET", f"https://api.clerk.com/v1/users/{owner}/oauth_access_tokens/google",
                         headers={"Authorization": "Bearer " + key}, provider="Clerk Google token")
    if isinstance(rows, dict):
        rows = rows.get("data", [])
    if not isinstance(rows, list):
        raise HTTPException(502, "Clerk returned an unexpected Google token response.")
    scopes = sorted({scope for row in rows if isinstance(row, dict) for scope in row.get("scopes", [])
                     if isinstance(scope, str) and re.fullmatch(r"[A-Za-z0-9:/._-]{1,200}", scope)})
    logger.info("Google OAuth granted scopes: %s", scopes)
    if READ_SCOPE not in scopes:
        raise HTTPException(403, {"reason": "MISSING_GCP_SCOPE", "granted_scopes": scopes})
    tokens = [r["token"] for r in rows if READ_SCOPE in r.get("scopes", []) and r.get("token")]
    if len(tokens) != 1:
        raise HTTPException(403, "Authorize one Google account with cloud-platform.read-only")
    return tokens[0]


@control.post("/gcp/projects")
def projects(data: Owner):
    headers = {"Authorization": "Bearer " + google_token(data.owner)}
    result = []
    page = {}
    for _ in range(50):
        body = provider_json("GET", "https://cloudresourcemanager.googleapis.com/v3/projects:search",
                             headers=headers, params={"pageSize": 100, **page}, provider="Google project discovery")
        result.extend(p["projectId"] for p in body.get("projects", []) if p.get("state") == "ACTIVE")
        if not body.get("nextPageToken"):
            return sorted(set(result))
        page = {"pageToken": body["nextPageToken"]}
    raise HTTPException(422, "Project discovery limit reached")


@control.post("/github/read")
def github_read(data: Repository):
    return inspect_repository(data.installation, data.repo)


@control.post("/github/callback")
def github_callback(data: Callback):
    client = os.getenv("GITHUB_APP_CLIENT_ID")
    secret = os.getenv("GITHUB_APP_CLIENT_SECRET")
    slug = os.getenv("GITHUB_APP_SLUG")
    if not all((client, secret, slug)):
        raise HTTPException(503, "GitHub OAuth configuration required")
    auth = provider_json("POST", "https://github.com/login/oauth/access_token",
                         headers={"Accept": "application/json"}, data={"client_id": client,
                         "client_secret": secret, "code": data.code.get_secret_value()})
    if not auth.get("access_token"):
        raise HTTPException(403, "GitHub authorization expired")
    headers = {"Authorization": "Bearer " + auth["access_token"]}
    identity = provider_json("GET", "https://api.github.com/user", headers=headers)
    matches = []
    for page in range(1, 51):
        body = provider_json("GET", "https://api.github.com/user/installations", headers=headers,
                             params={"per_page": 100, "page": page})
        installs = body.get("installations", [])
        for item in installs:
            if ((not data.installation or item["id"] == data.installation) and item.get("app_slug") == slug
                    and item["account"]["id"] == identity["id"] and not item.get("suspended_at")):
                matches.append({"account": item["account"]["id"], "account_login": item["account"]["login"], "installation":item["id"]})
        if len(installs) < 100:
            break
    if len(matches) == 1:
        return matches[0]
    raise HTTPException(403, "Install the GitHub App on your account before connecting")
