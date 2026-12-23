"""Personal GCP connections and authenticated Monitoring notifications."""

import re
import secrets
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.api.intake import attach
from src.core.connections import password_hash, verify_password
from src.core.schemas import NormalizedAlert
from src.core.store import db

router = APIRouter()


class ConnectionInput(BaseModel):
    project_id: str = Field(pattern=r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
    region: str = Field(pattern=r"^[a-z]+-[a-z]+[0-9]+$")
    target_service_account: str = ""


class VerifyInput(BaseModel):
    connection_id: UUID


def owner(request):
    value = getattr(request.state, "owner", None)
    if not value:
        raise HTTPException(401, "Personal sign-in required")
    return value


@router.post("/api/v1/connections/gcp", status_code=201)
def create(data: ConnectionInput, request: Request):
    user = owner(request)
    if data.target_service_account and not re.fullmatch(r"[a-z][a-z0-9-]*@" + re.escape(data.project_id) + r"\.iam\.gserviceaccount\.com",
                        data.target_service_account):
        raise HTTPException(422, "Service account must belong to the selected project")
    key = uuid4()
    token = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute("INSERT INTO user_profiles(owner_user_id) VALUES (%s) ON CONFLICT DO NOTHING", (user,))
        row = conn.execute("""INSERT INTO gcp_connections
            (id,owner_user_id,project_id,region,target_service_account,webhook_secret_hash)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_user_id,project_id,region)
            DO NOTHING RETURNING id""", (key,user,data.project_id,data.region,
                                          data.target_service_account,password_hash(token))).fetchone()
        if not row:
            raise HTTPException(409, "Connection already exists")
    return {"connection_id": key, "status": "PENDING", "webhook_username": str(key),
            "webhook_password": token}


@router.get("/api/v1/connections/gcp")
def listing(request: Request):
    with db() as conn:
        rows = conn.execute("""SELECT id,project_id,region,target_service_account,status,last_error,checks
            FROM gcp_connections WHERE owner_user_id=%s ORDER BY project_id""", (owner(request),)).fetchall()
    return [dict(zip(("id","project_id","region","target_service_account","status","last_error","checks"), row)) for row in rows]


@router.post("/api/v1/connections/gcp/verify")
def verify(data: VerifyInput, request: Request):
    user = owner(request)
    with db() as conn:
        found = conn.execute("SELECT project_id,region,target_service_account FROM gcp_connections WHERE id=%s AND owner_user_id=%s",
                             (data.connection_id,user)).fetchone()
    if not found:
        raise HTTPException(404, "Connection unavailable")
    try:
        from src.api import connector_rpc
        result = connector_rpc.request("gcp/verify", owner=user,project_id=found[0],
                                       region=found[1],target_service_account=found[2])
    except (HTTPException, ValueError):
        result = {"status":"ERROR","detail":"GCP gateway unavailable"}
    with db() as conn:
        from psycopg.types.json import Jsonb
        conn.execute("""UPDATE gcp_connections SET checks=%s,status=%s,last_error=%s,
            last_verified_at=CASE WHEN %s='VERIFIED' THEN now() ELSE last_verified_at END
            WHERE id=%s AND owner_user_id=%s""", (Jsonb(result.get("checks", {})),result["status"],result.get("detail"),result["status"],
                                                    data.connection_id,user))
    return result


@router.post("/api/v1/webhooks/gcp/{connection_id}")
async def webhook(connection_id: UUID, request: Request):
    from fastapi.security import HTTPBasic

    credentials = await HTTPBasic(auto_error=False)(request)
    with db() as conn:
        row = conn.execute("""SELECT owner_user_id,project_id,webhook_secret_hash,status
            FROM gcp_connections WHERE id=%s""", (connection_id,)).fetchone()
    if not row or not credentials or credentials.username != str(connection_id) or not verify_password(credentials.password, row[2]):
        raise HTTPException(401, "Invalid webhook credentials", headers={"WWW-Authenticate":"Basic"})
    if row[3] != "VERIFIED":
        raise HTTPException(403, "Connection must be verified")
    try:
        body = await request.json()
        incident = body["incident"]
        if str(body["version"]) != "1.2" or incident["scoping_project_id"] != row[1]:
            raise ValueError
        if incident.get("renotify"):
            return {"status":"ignored"}
        state = {"open":"FIRING","closed":"RESOLVED"}[incident["state"]]
        labels = incident.get("resource", {}).get("labels", {})
        service = labels.get("service_name") or incident.get("resource_id")
        timestamp = incident["started_at"] if state == "FIRING" else incident.get("ended_at") or incident["started_at"]
        when = datetime.fromtimestamp(int(timestamp), UTC) if isinstance(timestamp, (int,float)) else datetime.fromisoformat(timestamp.replace("Z","+00:00"))
        alert = NormalizedAlert(provider="gcp-monitoring",
            provider_event_id=f"{connection_id}:{incident['incident_id']}:{state}",
            source_timestamp_utc=when, service=service, environment=row[1],
            severity=(incident.get("severity") or "UNKNOWN").upper(), state=state,
            fingerprint=incident["incident_id"], title=incident.get("summary") or "Cloud Monitoring incident",
            raw_payload={"gcp_connection_id":str(connection_id)})
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(422, "Invalid Monitoring notification") from None
    return attach(alert, row[0])
