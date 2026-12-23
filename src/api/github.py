"""Account-scoped GitHub App installations and metadata-only webhook activity."""
import hashlib
import hmac
import json
import os
import re
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, PositiveInt
from starlette.concurrency import run_in_threadpool

from src.core.store import db
from src.security.gateway_guards import redact

BASE = "/api/v1/github"
HOOK = BASE + "/webhook"
DDL = """
CREATE TABLE IF NOT EXISTS github_repos(
 account bigint NOT NULL, installation bigint NOT NULL, repo bigint NOT NULL,
 name text NOT NULL, selected boolean NOT NULL DEFAULT false,
 PRIMARY KEY(account,installation,repo));
CREATE UNIQUE INDEX IF NOT EXISTS github_selected ON github_repos(account) WHERE selected;
CREATE TABLE IF NOT EXISTS github_receipts(delivery uuid PRIMARY KEY, received_at timestamptz DEFAULT now());
ALTER TABLE github_receipts ADD COLUMN IF NOT EXISTS account bigint;
ALTER TABLE github_receipts ADD COLUMN IF NOT EXISTS event text;
ALTER TABLE github_receipts ADD COLUMN IF NOT EXISTS owner_user_id text;
ALTER TABLE github_receipts ADD COLUMN IF NOT EXISTS installation bigint;
CREATE INDEX IF NOT EXISTS github_receipts_account_event ON github_receipts(account,event,received_at DESC);
CREATE TABLE IF NOT EXISTS github_activity(delivery uuid PRIMARY KEY REFERENCES github_receipts,
 account bigint NOT NULL, installation bigint NOT NULL, repo bigint NOT NULL,
 event text NOT NULL, sha text NOT NULL, ref text NOT NULL, run_id bigint,
 attempt integer, status text, conclusion text, received_at timestamptz DEFAULT now());
CREATE INDEX IF NOT EXISTS github_activity_repo ON github_activity(account,installation,repo,received_at DESC);
"""


class Selection(BaseModel):
    installation: PositiveInt
    repo: PositiveInt


def config():
    slug = os.getenv("GITHUB_APP_SLUG", "")
    owner = os.getenv("GITHUB_ACCOUNT_ID", "")
    ready = bool(re.fullmatch(r"[a-z0-9-]+", slug) and os.getenv("GITHUB_WEBHOOK_SECRET"))
    return (int(owner) if owner.isdecimal() else 0,
            f"https://github.com/apps/{slug}/installations/new" if ready else None)


def account_for_request(request):
    from src.api.auth import enabled
    if not enabled():
        return config()[0]
    owner = getattr(request.state, "owner", None)
    if not owner:
        raise HTTPException(401, "Sign in required")
    with db() as conn:
        row = conn.execute("SELECT account FROM github_connections WHERE owner_user_id=%s",
                           (owner,)).fetchone()
    return row[0] if row else None


def status(request: Request):
    account, url = account_for_request(request), config()[1]
    with db() as conn:
        repos = conn.execute("SELECT installation,repo,name,selected FROM github_repos WHERE account=%s ORDER BY name",
                             (account,)).fetchall()
        last_repository_delivery = conn.execute(
            """SELECT max(received_at) FROM github_receipts WHERE account=%s
               AND event IN ('installation','installation_repositories')""", (account,)
        ).fetchone()[0]
        activity = conn.execute("""SELECT a.event,a.sha,a.ref,a.run_id,a.attempt,a.status,a.conclusion,a.received_at
            FROM github_activity a JOIN github_repos r USING(account,installation,repo)
            WHERE r.selected AND r.account=%s ORDER BY a.received_at DESC,a.delivery LIMIT 50""",(account,)).fetchall()
    return {"install_url":url,"connected":bool(last_repository_delivery and repos),
            "dry_run_configured":bool(os.getenv("GITHUB_APP_ID")),
            "last_repository_delivery":last_repository_delivery,"repositories":[dict(zip(("installation","repo","name","selected"),r)) for r in repos],
            "activity":[dict(zip(("event","sha","ref","run_id","attempt","status","conclusion","received_at"),r)) for r in activity]}


def dry_run(request: Request):
    """Inspect the selected repository with a short-lived, read-only installation token."""
    from src.api.auth import enabled
    from src.api.connector_rpc import request as connector_request

    if not enabled():
        raise HTTPException(403, "Clerk authentication is required for repository checks")

    account = account_for_request(request)
    with db() as conn:
        row = conn.execute("SELECT installation,repo FROM github_repos WHERE account=%s AND selected",
                           (account,)).fetchone()
    if not row:
        raise HTTPException(409, "Select a repository first")
    return connector_request("github/read", installation=row[0], repo=row[1])


def select_repo(selection: Selection, request: Request):
    account = account_for_request(request)
    if account is None:
        raise HTTPException(404, "GitHub installation not linked")
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)",(account,))
        conn.execute("UPDATE github_repos SET selected=false WHERE account=%s AND selected",(account,))
        if not conn.execute("UPDATE github_repos SET selected=true WHERE account=%s AND installation=%s AND repo=%s",
                            (account,selection.installation,selection.repo)).rowcount:
            raise HTTPException(404,"Repository unavailable")
    return {"selected":selection.repo}


def record(delivery, event, payload):
    installation = int(payload["installation"]["id"])
    action = payload.get("action")
    lifecycle = event in ("installation","installation_repositories")
    if lifecycle:
        account = payload["installation"]["account"]["id"]
    else:
        account = payload["repository"]["owner"]["id"]
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)",(account,))
        binding = conn.execute("SELECT account FROM github_connections WHERE installation=%s",
                               (installation,)).fetchone()
        if binding and binding[0] != account:
            return {"status":"ignored"}
        if not conn.execute("""INSERT INTO github_receipts(delivery,account,event,installation,owner_user_id)
                            VALUES (%s,%s,%s,%s,(SELECT owner_user_id FROM github_connections WHERE installation=%s AND account=%s))
                            ON CONFLICT DO NOTHING RETURNING delivery""",
                            (delivery,account,event,installation,installation,account)).fetchone():
            return {"status":"duplicate"}
        if lifecycle:
            if event == "installation" and action in ("deleted","suspend"):
                conn.execute("DELETE FROM github_connections WHERE installation=%s AND account=%s",(installation,account))
                conn.execute("DELETE FROM github_repos WHERE account=%s AND installation=%s",(account,installation))
            for r in payload.get("repositories_removed",[]):
                conn.execute("DELETE FROM github_repos WHERE account=%s AND installation=%s AND repo=%s",
                             (account,installation,r["id"]))
            if action in ("added","created","unsuspend"):
                for r in payload.get("repositories_added",payload.get("repositories",[])):
                    conn.execute("""INSERT INTO github_repos(account,installation,repo,name) VALUES (%s,%s,%s,%s)
                    ON CONFLICT(account,installation,repo) DO UPDATE SET name=excluded.name""",
                                 (account,installation,r["id"],r["full_name"][:200]))
            return {"status":"updated"}
        repo = int(payload["repository"]["id"])
        if not conn.execute("SELECT 1 FROM github_repos WHERE account=%s AND installation=%s AND repo=%s AND selected",
                            (account,installation,repo)).fetchone():
            return {"status":"ignored"}
        run = payload["workflow_run"] if event=="workflow_run" else {}
        sha = run["head_sha"] if run else payload["after"]
        if not re.fullmatch("[a-fA-F0-9]{40,64}",sha):
            raise ValueError("Invalid revision")
        ref = run.get("head_branch") if run else payload["ref"]
        conn.execute("""INSERT INTO github_activity(delivery,account,installation,repo,event,sha,ref,run_id,attempt,status,conclusion)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (delivery,account,installation,repo,event,sha,redact((ref or "")[:255]),run.get("id"),
                      run.get("run_attempt"),run.get("status"),run.get("conclusion")))
        return {"status":"recorded"}


async def webhook(request: Request):
    if not config()[1]:
        raise HTTPException(503,"GitHub App configuration required")
    body = bytearray()
    async for block in request.stream():
        if len(body)+len(block)>25*1024*1024:
            raise HTTPException(413)
        body.extend(block)
    digest = hmac.new(os.environ["GITHUB_WEBHOOK_SECRET"].encode(),body,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(("sha256="+digest).encode(),request.headers.get("x-hub-signature-256","").encode()):
        raise HTTPException(403,"Invalid signature")
    event = request.headers.get("x-github-event")
    if event not in ("push","workflow_run","installation","installation_repositories"):
        return {"status":"ignored"}
    try:
        delivery = UUID(request.headers["x-github-delivery"])
        return await run_in_threadpool(record,delivery,event,json.loads(body))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(422,"Invalid GitHub delivery") from None
