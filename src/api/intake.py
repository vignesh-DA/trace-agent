"""Serialize parent selection and persist a unique dispatch ticket in one transaction."""

import hashlib
from datetime import timedelta
from uuid import uuid4

from src.core.store import Jsonb, db
from src.security.gateway_guards import redact

DDL = """
CREATE TABLE IF NOT EXISTS incident_alerts(
 provider text,provider_event_id text, incident_id text NOT NULL REFERENCES incidents,
 environment text NOT NULL, service text NOT NULL, dependency text,
 source_time timestamptz NOT NULL, state text NOT NULL, alert jsonb NOT NULL,
 PRIMARY KEY(provider,provider_event_id));
CREATE INDEX IF NOT EXISTS incident_alert_window ON incident_alerts(environment,source_time);
ALTER TABLE incident_alerts ADD COLUMN IF NOT EXISTS provider_reference text;
ALTER TABLE incident_alerts ADD COLUMN IF NOT EXISTS received_at timestamptz DEFAULT clock_timestamp();
CREATE TABLE IF NOT EXISTS intake_dispatch(incident_id text PRIMARY KEY REFERENCES incidents,
 completed boolean NOT NULL DEFAULT false);
"""


def attach(alert, owner=None):
    data = alert.model_dump(mode="json")
    # Keep raw identifiers for idempotency as digests. All free text in stored payloads is sanitized.
    reference = alert.provider_event_id if owner is None else f"{len(owner)}:{owner}{alert.provider_event_id}"
    event_key = hashlib.sha256(reference.encode()).hexdigest()

    def sanitize(value):
        if isinstance(value, dict):
            return {
                redact(k): (
                    "[REDACTED]" if redact(k + "=test") != k + "=test" else sanitize(v)
                )
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [sanitize(v) for v in value]
        return redact(value) if isinstance(value, str) else value

    data = sanitize(data)
    dep = data["raw_payload"].get("dependency_service")
    dep = dep if isinstance(dep, str) and len(dep) <= 64 else None
    with db() as c:
        c.execute("SELECT pg_advisory_xact_lock(78541012)")
        old = c.execute(
            """SELECT a.incident_id FROM incident_alerts a JOIN incidents i ON i.id=a.incident_id
               WHERE a.provider=%s AND a.provider_event_id=%s AND i.owner_user_id IS NOT DISTINCT FROM %s""",
            (alert.provider, event_key, owner),
        ).fetchone()
        if old:
            return {"incident_id": old[0], "triage": "DUPLICATE", "dispatch": False}
        t = alert.source_timestamp_utc
        parent = c.execute(
            """SELECT a.incident_id FROM incident_alerts a JOIN incidents i ON i.id=a.incident_id
        WHERE i.owner_user_id IS NOT DISTINCT FROM %s
        AND i.status IN ('RUNNING','PENDING','RESOLUTION_REPORTED') AND a.environment=%s
        AND a.source_time BETWEEN %s AND %s
        AND (a.service=%s OR a.dependency=%s OR a.service=%s OR a.dependency=%s)
        ORDER BY abs(extract(epoch from (a.source_time-%s))),a.incident_id LIMIT 1""",
            (
                owner, alert.environment,
                t - timedelta(minutes=5),
                t + timedelta(minutes=5),
                alert.service,
                alert.service,
                dep,
                dep,
                t,
            ),
        ).fetchone()
        key = parent[0] if parent else "INC-" + uuid4().hex
        resolved = alert.state == "RESOLVED"
        if not parent:
            c.execute(
                "INSERT INTO incidents(id,status,owner_user_id) VALUES(%s,%s,%s)",
                (key, "RESOLUTION_REPORTED" if resolved else "RUNNING", owner),
            )
        c.execute(
            """INSERT INTO incident_alerts(provider,provider_event_id,incident_id,environment,
               service,dependency,source_time,state,alert,provider_reference)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                alert.provider,
                event_key,
                key,
                alert.environment,
                alert.service,
                dep,
                t,
                alert.state,
                Jsonb(data),
                alert.provider_event_id,
            ),
        )
        dispatch = False
        if not resolved:
            dispatch = bool(
                c.execute(
                    "INSERT INTO intake_dispatch(incident_id) VALUES(%s) ON CONFLICT DO NOTHING RETURNING incident_id",
                    (key,),
                ).fetchone()
            )
            if dispatch:
                c.execute("UPDATE incidents SET status='RUNNING' WHERE id=%s", (key,))
        return {
            "incident_id": key,
            "triage": "RECOVERY_UNVERIFIED"
            if resolved
            else ("INVESTIGATING" if dispatch else "CORRELATED"),
            "dispatch": dispatch,
        }
