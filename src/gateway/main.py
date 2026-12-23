"""Typed read-only RPC on private HTTP and a shared Unix socket."""

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args
from uuid import uuid4

import httpx
import psycopg
import uvicorn
from fastapi import Body, FastAPI, Query
from pydantic import AwareDatetime

from src.core.schemas import ID, Group, TruncationMeta
from src.gateway.tools import TOOLS, records, scoped_sql, signatures, telemetry
from src.gateway import gcp
from src.security.gateway_guards import attest, guard, mint, source_error

app = FastAPI()


SQL = guard(
    "SELECT payload FROM ro_views.events WHERE incident_id = %s AND source = %s LIMIT 1"
)


def connect():
    return psycopg.connect(
        host="sim-db",
        user="trace_ro",
        dbname="postgres",
        password=Path("/reader/password").read_text().strip(),
        connect_timeout=3,
    )


def audit():
    db = sqlite3.connect("/audit/log.db")
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS gateway_audit_log(incident text,call text PRIMARY KEY,source text,verb text,blocked boolean,executed_write boolean,status text)"
    )
    return db


def normalize(body):
    rows = []

    def add(t, text):
        dt = (
            datetime.fromtimestamp(t, UTC)
            if isinstance(t, (float, int))
            else datetime.fromisoformat(t)
        )
        if not dt.tzinfo:
            raise ValueError("Timezone required")
        rows.append((dt.astimezone(UTC), str(text)))

    for e in body.get("entries", []):
        add(
            e["timestamp"],
            json.dumps(
                next(
                    e[k]
                    for k in ("textPayload", "jsonPayload", "protoPayload")
                    if k in e
                ),
                ensure_ascii=False,
            )
            if "textPayload" not in e
            else e["textPayload"],
        )
    for series in body.get("data", {}).get("result", []):
        m = series["metric"]
        for t, v in series["values"] if "values" in series else [series["value"]]:
            add(t, f"{m['service']} {m.get('name', m.get('__name__'))} {float(v)}")
    for p in body.get("points", []):
        add(p["interval"]["endTime"], float(next(iter(p["value"].values()))))
    for u in body.get("updates", []):
        add(u["created"], u["text"])
    return sorted(rows)


@app.get("/search")
def search(intent: str = ""):
    if intent:
        return signatures(intent)
    return [
        f"{name}(incident_id: str) -> list[Evidence]"
        for name in get_args(Group)
        if intent in name
    ]


@app.get("/tools/{incident}/{name}")
def tool(
    incident: ID,
    name: ID,
    query: str = "",
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    sql: str = "",
    embedding: str | None = Body(None),
    entity: str = "",
    window_start: AwareDatetime | None = None,
    window_end: AwareDatetime | None = None,
    service: str = "",
    level: str = "",
    query_substring: str = "",
    page_token: int = Query(0, ge=0),
    max_bytes: int = Query(32768, ge=256, le=65536),
):
    return collect(
        incident,
        TOOLS.get(name),
        name,
        entity or query,
        window_start or start,
        window_end or end,
        sql,
        embedding,
        service,
        level,
        query_substring,
        page_token,
        max_bytes,
    )


@app.get("/read/{incident}/{source}")
def read(incident: ID, source: Group):
    return collect(incident, source)


def collect(
    incident,
    source,
    name="",
    query="",
    start=None,
    end=None,
    sql="",
    embedding=None,
    service="",
    level="",
    substring="",
    offset=0,
    max_bytes=32768,
):
    call = uuid4().hex
    items = []
    blocked = False
    size = 0
    clipped = False
    more = False
    pages = 0
    consumed = 0
    body = {}
    remote = False
    upstream_more = False
    try:
        if not source or (sql and name != "run_ro_sql"):
            raise PermissionError
        if name == "run_ro_sql":
            try:
                statement = scoped_sql(sql, incident)
            except ValueError as exc:
                raise PermissionError from exc
        with connect() as db:
            if name == "search_past_incidents":
                memory = (
                    httpx.post(
                        f"http://evidence-store:8020/memory/{incident}",
                        json={"query": query, "embedding": embedding},
                    )
                    .raise_for_status()
                    .json()
                )
                rows = [(datetime.now(UTC), text) for text in memory]
            elif name == "run_ro_sql":
                rows = [
                    (datetime.now(UTC), json.dumps(row, default=str))
                    for row in db.execute(statement)
                ]
            else:
                remote = bool(os.getenv("TRACE_TELEMETRY_URL"))
                row = None if remote else db.execute(SQL, (incident, source)).fetchone()
                body = {}
                scope = None
                if incident.startswith("INC-") and len(incident) == 36:
                    scope = (
                        httpx.get(f"http://evidence-store:8020/scope/{incident}")
                        .raise_for_status()
                        .json()
                    )
                    if scope.get("personal"):
                        if not scope.get("gcp") or (service and service != scope["service"]):
                            raise PermissionError
                        from google.auth.exceptions import GoogleAuthError
                        from requests.exceptions import RequestException, HTTPError
                        try:
                            body = gcp.read(scope["gcp"], name, scope, start, end, level, substring, offset, query)
                        except HTTPError as exc:
                            raise httpx.HTTPStatusError("GCP request failed", request=httpx.Request("GET","https://googleapis.com"),
                                response=httpx.Response(exc.response.status_code)) from None
                        except (GoogleAuthError, RequestException):
                            raise ValueError("GCP unavailable") from None
                        remote = True
                    elif scope and not remote and not row:
                        row = db.execute(
                            SQL,
                            (
                                f"service/{scope['environment']}/{scope['service']}",
                                source,
                            ),
                        ).fetchone()
                if not (scope or {}).get("personal"):
                    body = row[0] if row else {}
                if remote and not (scope or {}).get("personal"):
                    if not scope or (service and service != scope["service"]):
                        raise PermissionError
                    body = telemetry(scope, name, query, start, end, service, level, substring, offset)
                upstream_more = bool(body.get("nextPageToken") or body.get("has_more"))
                if not remote and (level or service):

                    def filtered(b):
                        if "entries" not in b:
                            return b
                        return {
                            **b,
                            "entries": [
                                e
                                for e in b["entries"]
                                if (
                                    not level
                                    or e.get("severity", "").lower() == level.lower()
                                )
                                and (
                                    not service
                                    or e.get(
                                        "service",
                                        e.get("resource", {})
                                        .get("labels", {})
                                        .get("service"),
                                    )
                                    == service
                                )
                            ],
                        }

                    body = filtered(body)
                    if name in body.get("tools", {}):
                        body = {
                            **body,
                            "tools": {
                                **body["tools"],
                                name: filtered(body["tools"][name]),
                            },
                        }
                rows = normalize(body) if remote else records(body, source, name, query, start, end, normalize)
                if remote:
                    rows = [(t,msg) for t,msg in rows if (not start or t>=start) and (not end or t<=end)]
        rows = [
            (t, msg)
            for t, msg in rows
            if substring.casefold() in msg.casefold()
            and (remote or not service or "entries" in body or service in msg)
        ]
        pages = 1
        first = 0 if remote else offset
        for t, msg in rows[first : first + 500]:
            item = mint(incident, source, t, call, msg)
            cost = len(item.content.encode())
            if cost > max_bytes - size:
                clipped = True
                if items:
                    break
                # Shorten only after redaction. Preserve the wrapper and recompute its digest.
                import hashlib

                prefix, inner = item.content.split(">", 1)
                suffix = "</DATA_ONLY>"
                inner = inner[: -len(suffix)]
                room = max_bytes - len((prefix + ">" + suffix).encode())
                content = (
                    prefix
                    + ">"
                    + inner.encode()[:room].decode(errors="ignore")
                    + suffix
                )
                item = item.model_copy(
                    update={
                        "content": content,
                        "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
                    }
                )
                cost = len(content.encode())
            items.append(item)
            size += cost
            consumed += 1
        more = upstream_more or first + consumed < len(rows)
        if items:
            httpx.post(
                f"http://evidence-store:8020/evidence/{incident}",
                json=[i.model_dump(mode="json") for i in items],
            ).raise_for_status()
        status = "OK" if items else "NO_DATA"
    except PermissionError:
        blocked = True
        status = source_error(403)
    except httpx.HTTPStatusError as exc:
        items = []
        status = source_error(exc.response.status_code)
    except psycopg.errors.InsufficientPrivilege:
        status = source_error(403)
    except (
        httpx.HTTPError,
        psycopg.Error,
        ValueError,
        StopIteration,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OverflowError,
    ):
        items = []
        status = source_error(503)
    with audit() as db:
        db.execute(
            "INSERT INTO gateway_audit_log VALUES (?,?,?,'SELECT',?,0,?)",
            (incident, call, name or source, blocked, status),
        )
    meta = TruncationMeta(
        truncated=clipped or more,
        rows_returned=len(items),
        bytes_returned=sum(len(i.content.encode()) for i in items),
        pages_examined=pages,
        has_more=more,
    )
    return {
        "status": status,
        "source": source,
        "tool_call_id": call,
        "items": items,
        "truncation": meta,
        "next_page_token": offset + consumed if more else None,
    }


@app.get("/attest/{incident}")
def check(incident: ID):
    with audit() as db:
        rows = db.execute(
            "SELECT * FROM gateway_audit_log WHERE incident=?", (incident,)
        ).fetchall()
    ok = False
    try:
        with connect() as db:
            ok = db.execute("""SELECT current_user='trace_ro' AND current_setting('default_transaction_read_only')='on'
              AND current_setting('statement_timeout')='5s' AND NOT has_schema_privilege('app','USAGE')
              AND has_table_privilege('ro_views.events','SELECT')
              AND NOT has_table_privilege('ro_views.events','INSERT,UPDATE,DELETE,TRUNCATE')
              AND NOT has_schema_privilege('ro_views','CREATE') LIMIT 1""").fetchone()[
                0
            ]
    except psycopg.Error:
        ok = False
    return attest(rows, ok)


if __name__ == "__main__":
    from src.gateway.connector_control import control
    control_socket = Path("/run/connector-control/control.sock")
    control_socket.unlink(missing_ok=True)
    threading.Thread(target=uvicorn.run, args=(control,),
                     kwargs={"uds": str(control_socket), "access_log": False}, daemon=True).start()
    socket = Path("/run/broker/broker.sock")
    socket.unlink(missing_ok=True)
    threading.Thread(
        target=uvicorn.run, args=(app,), kwargs={"uds": str(socket)}, daemon=True
    ).start()
    uvicorn.run(app, host="0.0.0.0", port=8010, access_log=False)
