"""Bounded GitHub App inspection. No repository writes or code execution."""
import base64
import os
import re
import time

import httpx
import jwt
from fastapi import HTTPException


def app_token(installation: int, repo: int) -> str:
    try:
        app_id = os.environ["GITHUB_APP_ID"]
        key = base64.b64decode(os.environ["GITHUB_APP_PRIVATE_KEY_B64"], validate=True)
        if not app_id.isdecimal() or not key:
            raise ValueError
        now = int(time.time())
        assertion = jwt.encode({"iat": now - 60, "exp": now + 540, "iss": app_id}, key, algorithm="RS256")
    except (KeyError, ValueError, TypeError, jwt.PyJWTError):
        raise HTTPException(503, "GitHub App ID and private key are required for repository checks") from None
    response = httpx.post(f"https://api.github.com/app/installations/{installation}/access_tokens",
        headers={"Authorization": "Bearer " + assertion, "Accept": "application/vnd.github+json"},
        json={"repository_ids": [repo], "permissions": {"contents": "read", "actions": "read", "metadata": "read"}},
        timeout=10, follow_redirects=False)
    if response.status_code != 201:
        raise HTTPException(502, "GitHub could not issue a read-only repository token; check app permissions")
    return response.json()["token"]


def inspect_repository(installation: int, repo: int) -> dict:
    try:
        token = app_token(installation, repo)
        headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}
        # The numeric ID is checked against the installation-scoped token before using the name.
        metadata = httpx.get(f"https://api.github.com/repositories/{repo}", headers=headers,
                             timeout=10, follow_redirects=False)
        if metadata.status_code != 200:
            raise HTTPException(502, "GitHub repository metadata is unavailable")
        data = metadata.json()
        name = data["full_name"]
        if data["id"] != repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name):
            raise HTTPException(502, "Unexpected GitHub repository metadata")
        base = "https://api.github.com/repos/" + name
        checks = {}
        for label, path in (("latest_commit", "/commits"), ("latest_actions_run", "/actions/runs")):
            response = httpx.get(base + path, params={"per_page": 1}, headers=headers,
                                 timeout=10, follow_redirects=False)
            if response.status_code != 200:
                checks[label] = {"status": "unavailable", "http_status": response.status_code}
                continue
            items = response.json()
            if isinstance(items, dict):
                items = items.get("workflow_runs", [])
            item = items[0] if items else None
            checks[label] = {"status": "found" if item else "empty", "sha":
                             (item.get("sha") or item.get("head_sha")) if item else None}
            if item and label == "latest_actions_run":
                checks[label].update(status=item.get("status"), conclusion=item.get("conclusion"))
        return {"repository": name, "default_branch": data.get("default_branch"),
                "visibility": "private" if data.get("private") else "public", "checks": checks,
                "scope": "Repository metadata, latest commit and latest Actions run. No code was executed or changed."}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "GitHub repository check failed") from None
