from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb


def db():
    return psycopg.connect(
        host="trace-db",
        user="postgres",
        password=Path("/trace/password").read_text().strip(),
        connect_timeout=5,
    )


def event(s, stage, **fields):
    record = {"stage": stage, "version": s["package_version"], **fields}
    s["trace"].append(record)
    with db() as c:
        c.execute(
            "INSERT INTO telemetry_events(incident_id,event) VALUES (%s,%s)",
            (s["incident_id"], Jsonb(record)),
        )


def save(incident, items, refs):
    with db() as c:
        expected = {i.evidence_id: i.model_dump(mode="json") for i in items}
        stored = dict(
            c.execute(
                "SELECT evidence_id,item FROM evidence_items WHERE incident_id=%s AND evidence_id=ANY(%s)",
                (incident, list(expected)),
            ).fetchall()
        )
        if stored != expected or not set(refs) <= expected.keys():
            raise ValueError("Unverified gateway evidence")
        if refs:
            rows = c.execute(
                "SELECT evidence_id FROM evidence_items WHERE incident_id=%s AND evidence_id=ANY(%s)",
                (incident, refs),
            ).fetchall()
            if set(refs) != {r[0] for r in rows}:
                raise ValueError("Invalid sandbox reference")


def ledger(incident):
    with db() as c:
        return dict(
            c.execute(
                "SELECT evidence_id,item FROM evidence_items WHERE incident_id=%s",
                (incident,),
            ).fetchall()
        )
