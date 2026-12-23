import os
import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, PositiveInt, SecretStr

from src.api import connector_rpc, gcp, github
from src.core.store import db

router = APIRouter(prefix="/api/v1/connections")


class GitHubCallback(BaseModel):
    code: SecretStr
    state: str = Field(min_length=32, max_length=128)
    installation_id: int = Field(default=0, ge=0)


@router.get("/status")
def status(request: Request):
    owner = gcp.owner(request)
    with db() as conn:
        row = conn.execute("""SELECT installation,account_login,verified_at FROM github_connections
                            WHERE owner_user_id=%s""", (owner,)).fetchone()
    return {"github": dict(zip(("installation","account_login","verified_at"), row)) if row else None,
            "gcp": gcp.listing(request)}


@router.post("/github/start")
def start(request: Request):
    owner = gcp.owner(request)
    _, url = github.config()
    client_id = os.getenv("GITHUB_APP_CLIENT_ID")
    if not url or not client_id:
        raise HTTPException(503, "Configure GitHub App OAuth")
    state = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute("DELETE FROM github_connect_states WHERE expires_at <= now()")
        conn.execute("INSERT INTO github_connect_states VALUES (%s,%s,now()+interval '10 minutes')", (state, owner))
    return {"url": "https://github.com/login/oauth/authorize?" + urlencode({"client_id":client_id,"state":state})}


@router.post("/github/callback")
def callback(data: GitHubCallback, request: Request):
    owner = gcp.owner(request)
    with db() as conn:
        valid = conn.execute("""DELETE FROM github_connect_states WHERE nonce=%s AND owner_user_id=%s
                             AND expires_at>now() RETURNING nonce""", (data.state, owner)).fetchone()
    if not valid:
        raise HTTPException(403, "Restart GitHub connection")
    result = connector_rpc.request("github/callback", installation=data.installation_id,
                                   code=data.code.get_secret_value())
    installation_id = result["installation"]
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (result["account"],))
        saved = conn.execute("""INSERT INTO github_connections(installation,account,account_login,owner_user_id)
            VALUES (%s,%s,%s,%s) ON CONFLICT(installation) DO UPDATE SET verified_at=now()
            WHERE github_connections.owner_user_id=excluded.owner_user_id RETURNING installation""",
            (installation_id, result["account"], result["account_login"], owner)).fetchone()
        if not saved:
            raise HTTPException(409, "Installation already linked")
        conn.execute("""UPDATE github_receipts SET owner_user_id=%s
                     WHERE owner_user_id IS NULL AND account=%s AND installation=%s""",
                     (owner,result["account"],installation_id))
    return {"status": "VERIFIED"}


@router.post("/github/verify")
def verify_github(request: Request):
    gcp.owner(request)
    return github.dry_run(request)


@router.get("/gcp/projects")
def projects(request: Request):
    return connector_rpc.request("gcp/projects", owner=gcp.owner(request))
