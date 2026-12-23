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
    installation_id: PositiveInt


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
    if not url or not os.getenv("GITHUB_APP_CLIENT_ID"):
        raise HTTPException(503, "Configure GitHub App OAuth")
    state = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute("DELETE FROM github_connect_states WHERE expires_at <= now()")
        conn.execute("INSERT INTO github_connect_states VALUES (%s,%s,now()+interval '10 minutes')", (state, owner))
    return {"url": url + "?" + urlencode({"state": state})}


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
    # This private app receives signed webhook events only for its configured account.
    if result["account"] != github.config()[0]:
        raise HTTPException(403, "GitHub account outside this installation")
    configured_owner = os.getenv("GITHUB_TRACE_OWNER_USER_ID")
    if configured_owner and configured_owner != owner:
        raise HTTPException(403, "Installation belongs to another workspace")
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (result["account"],))
        saved = conn.execute("""INSERT INTO github_connections(installation,account,account_login,owner_user_id)
            VALUES (%s,%s,%s,%s) ON CONFLICT(installation) DO UPDATE SET verified_at=now()
            WHERE github_connections.owner_user_id=excluded.owner_user_id RETURNING installation""",
            (data.installation_id, result["account"], result["account_login"], owner)).fetchone()
        if not saved:
            raise HTTPException(409, "Installation already linked")
        conn.execute("""UPDATE github_receipts SET owner_user_id=%s
                     WHERE owner_user_id IS NULL AND account=%s AND installation=%s""",
                     (owner,result["account"],data.installation_id))
    return {"status": "VERIFIED"}


@router.post("/github/verify")
def verify_github(request: Request):
    gcp.owner(request)
    return github.dry_run()


@router.get("/gcp/projects")
def projects(request: Request):
    return connector_rpc.request("gcp/projects", owner=gcp.owner(request))
