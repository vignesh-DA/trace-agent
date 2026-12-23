"""Private ledger interface. No target connectivity or public port."""

import os

from fastapi import FastAPI

from src.core.schemas import ID, Evidence
from src.core.store import Jsonb, db

app = FastAPI(docs_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"ready": True}

@app.get("/scope/{incident}")
def scope(incident: ID):
    with db() as conn:
        row=conn.execute("SELECT environment,service,source_time FROM incident_alerts WHERE incident_id=%s ORDER BY source_time,provider LIMIT 1",(incident,)).fetchone()
        personal = conn.execute("SELECT owner_user_id FROM incidents WHERE id=%s", (incident,)).fetchone()
        connection = None
        if personal and personal[0]:
            connection = conn.execute("""SELECT c.project_id,c.region,c.target_service_account
                FROM gcp_connections c JOIN incident_alerts a ON a.incident_id=%s
                WHERE c.owner_user_id=%s AND c.status='VERIFIED'
                AND c.id::text=a.alert->'raw_payload'->>'gcp_connection_id' LIMIT 1""",
                (incident, personal[0])).fetchone()
    if not row:
        return {}
    result = {"environment":row[0],"service":row[1],"timestamp":row[2].isoformat()}
    if personal and personal[0]:
        result["personal"] = True
        if connection:
            result["gcp"] = dict(zip(("project_id","region","target_service_account"),connection))
            result["gcp"]["owner"] = personal[0]
    return result


@app.get("/gcp/{connection_id}")
def gcp_connection(connection_id: str):
    with db() as conn:
        row = conn.execute("""SELECT project_id,region,target_service_account,owner_user_id FROM gcp_connections
            WHERE id::text=%s""", (connection_id,)).fetchone()
    return dict(zip(("project_id","region","target_service_account","owner"),row)) if row else {}


@app.post("/evidence/{incident}")
def append(incident: ID, items: list[Evidence]):
    with db() as c:
        c.execute(
            "INSERT INTO incidents(id,status) VALUES (%s,'READY') ON CONFLICT DO NOTHING",
            (incident,),
        )
        for item in items:
            if item.incident_id != incident:
                raise ValueError("Incident mismatch")
            c.execute(
                "INSERT INTO evidence_items VALUES (%s,%s,%s)",
                (incident, item.evidence_id, Jsonb(item.model_dump(mode="json"))),
            )
    return len(items)


@app.post("/memory/{incident}")
def memory(incident: ID, request: dict):
    with db() as c:
        rows = c.execute(
            """
        WITH q AS (SELECT websearch_to_tsquery('english',%s) AS words, %s::vector AS vec)
        SELECT summary FROM episodic_memories JOIN incidents ON id=incident_id, q
        WHERE namespace=%s AND incident_id<>%s AND status='APPROVE'
          AND incidents.owner_user_id IS NOT DISTINCT FROM
              (SELECT owner_user_id FROM incidents WHERE id=%s)
          AND (search @@ words OR (embedding <=> vec)<0.3)
        ORDER BY ts_rank(search,words)+coalesce(1-(embedding <=> vec),0) DESC LIMIT 3
        """,
            (
                request["query"],
                request.get("embedding"),
                c.execute("SELECT owner_user_id FROM incidents WHERE id=%s", (incident,)).fetchone()[0]
                or os.getenv("MEMORY_NAMESPACE", "demo"),
                incident,
                incident,
            ),
        )
        return [r[0] for r in rows]
