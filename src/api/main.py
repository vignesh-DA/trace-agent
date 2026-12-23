import asyncio
import json
import os
import secrets
from fastapi import Header, Request
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg.rows import dict_row

from src.api import auth as clerk_auth
from src.api import github, gcp, connector_routes
from src.core.connections import DDL as CONNECTION_DDL
from src.api.intake import DDL, attach
from src.core.provider import connection
from src.core.schemas import ID, ApprovalPackage, NormalizedAlert, Review
from src.core.store import Jsonb, db, event
from src.graph.workflow import initial, investigate, observe, verify
from src.outputs.package_exporter import markdown, publish
from src.security.gateway_guards import redact


def gate(s):
    decision = interrupt({"version": s["package_version"]})
    event(s, "Review", **decision)
    if decision["decision"] == "SEND_BACK":
        fresh = initial(s["incident_id"], s["package_version"] + 1, s["mode"])
        fresh["previous"] = s.get("previous", []) + [
            i["evidence_id"] for i in s["items"]
        ]
        fresh["trace"] = s["trace"]
        fresh["review_note"] = decision["feedback"]
        return fresh
    return dict(s, done=True)


@asynccontextmanager
async def lifespan(app):
    if clerk_auth.enabled():
        clerk_auth.verifier()
    if os.getenv("TRACE_REQUIRE_AUTH", "false").lower() != "false":
        keys = [os.getenv("TRACE_" + role + "_TOKEN", "") for role in ("INTAKE", "REVIEW", "READ")]
        if min(map(len, keys)) < 32 or len(set(keys)) != 3:
            raise RuntimeError("Three distinct TRACE access tokens of at least 32 characters required")
    connection()
    with db() as conn:
        conn.autocommit = True
        conn.execute("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS owner_user_id text")
        conn.execute("CREATE INDEX IF NOT EXISTS incidents_owner ON incidents(owner_user_id,id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS user_profiles(
            owner_user_id text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now())""")
        conn.execute(CONNECTION_DDL)
        conn.execute(DDL)
        conn.execute(github.DDL)
        dimensions = conn.execute(
            "SELECT dimensions, (SELECT atttypmod FROM pg_attribute WHERE attrelid='episodic_memories'::regclass AND attname='embedding') FROM embedding_meta"
        ).fetchone()
        if dimensions != (1536, 1536):
            raise RuntimeError("Unexpected embedding width")
        conn.row_factory = dict_row
        saver = PostgresSaver(conn)
        saver.setup()
        graph = StateGraph(dict)
        graph.add_sequence([observe, investigate, verify, publish, gate])
        graph.add_edge(START, "observe")
        graph.add_conditional_edges(
            "gate", lambda s: END if s.get("done") else "observe"
        )
        app.state.graph = graph.compile(checkpointer=saver)
        stopped = asyncio.Event()

        async def drain():
            while not stopped.is_set():
                try:
                    await asyncio.to_thread(dispatch_pending)
                except Exception:
                    import logging

                    logging.getLogger(__name__).error(
                        "Intake dispatch temporarily unavailable"
                    )
                try:
                    await asyncio.wait_for(stopped.wait(), timeout=1)
                except TimeoutError:
                    continue

        worker = asyncio.create_task(drain())
        try:
            yield
        finally:
            stopped.set()
            await worker


app = FastAPI(title="TRACE", lifespan=lifespan)
for route in connector_routes.router.routes:
    app.add_api_route(route.path, route.endpoint, methods=route.methods, status_code=route.status_code)


@app.get("/health")
def health():
    return {"ready": True}
for route in gcp.router.routes:
    app.add_api_route(route.path, route.endpoint, methods=route.methods, status_code=route.status_code)
BASE = "/api/v1/incidents"
app.add_api_route(github.BASE, github.status, methods=["GET"])
app.add_api_route(github.BASE + "/select", github.select_repo, methods=["POST"])
app.add_api_route(github.BASE + "/dry-run", github.dry_run, methods=["POST"])
app.add_api_route(github.HOOK, github.webhook, methods=["POST"])


@app.middleware("http")
async def authorize(request: Request, call_next):
    if request.method == "POST" and request.url.path == BASE + "/intake" and request.headers.get("authorization","").lower().startswith("basic "):
        from fastapi.security import HTTPBasic
        from uuid import UUID
        try:
            credential = await HTTPBasic()(request)
            return JSONResponse(await gcp.webhook(UUID(credential.username), request))
        except (ValueError, HTTPException) as exc:
            return JSONResponse({"detail":"Monitoring intake rejected"},status_code=getattr(exc,"status_code",401),
                                headers={"WWW-Authenticate":"Basic"})
    if request.method == "GET" and request.url.path == "/health":
        return await call_next(request)
    if clerk_auth.enabled():
        return await clerk_auth.enforce_owner(request, call_next)
    if request.method == 'POST' and request.url.path == github.HOOK:
        return await call_next(request)
    if os.getenv("TRACE_REQUIRE_AUTH", "false").lower() != "false":
        roles = ["READ", "REVIEW"] if request.method in ("GET","HEAD") else ["REVIEW"]
        if request.url.path.rstrip("/") == BASE + "/intake":
            roles = ["INTAKE"]
        auth = request.headers.get("authorization", "").encode()
        if not any(
            os.getenv(f"TRACE_{role}_TOKEN") and secrets.compare_digest(
                auth, ("Bearer " + os.environ[f"TRACE_{role}_TOKEN"]).encode()
            ) for role in roles
        ):
            return JSONResponse({"detail": "Authorized TRACE role required"}, status_code=401)
    return await call_next(request)


@app.get("/api/v1/evidence/{evidence_id}")
def evidence(evidence_id: ID, incident_id: ID | None = None):
    with db() as c:
        row = c.execute(
            "SELECT item FROM evidence_items WHERE evidence_id=%s AND incident_id=coalesce(%s,incident_id)",
            (evidence_id, incident_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Evidence unavailable")
        return row[0]


def run(incident, value):
    try:
        return app.state.graph.invoke(value, {"configurable": {"thread_id": incident}})
    except Exception:
        with db() as c:
            c.execute("UPDATE incidents SET status='ERROR' WHERE id=%s", (incident,))
        raise


def dispatch_pending():
    with db() as c:
        ticket = c.execute(
            "SELECT incident_id FROM intake_dispatch WHERE NOT completed ORDER BY incident_id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not ticket:
            return
        key = ticket[0]
        config = {"configurable": {"thread_id": key}}
        graph = app.state.graph
        checkpoint = graph.get_state(config)
        if not checkpoint.values:
            graph.invoke(initial(key), config)
        elif checkpoint.next and not any(task.interrupts for task in checkpoint.tasks):
            graph.invoke(None, config)
        c.execute(
            "UPDATE intake_dispatch SET completed=true WHERE incident_id=%s", (key,)
        )


@app.post(BASE + "/intake", status_code=202)
def intake(alert: NormalizedAlert, request: Request):
    return attach(alert, getattr(request.state, "owner", None))


@app.post(BASE + "/{incident}", status_code=202)
def start(incident: ID, tasks: BackgroundTasks):
    with db() as c:
        if not c.execute(
            "INSERT INTO incidents(id) VALUES (%s) ON CONFLICT (id) DO UPDATE SET status='RUNNING' WHERE incidents.status='READY' RETURNING id",
            (incident,),
        ).fetchone():
            raise HTTPException(409, "Investigation already exists")
    tasks.add_task(run, incident, initial(incident))
    return {"status": "RUNNING"}


@app.get(BASE)
def listing(request: Request):
    with db() as c:
        owner = getattr(request.state, "owner", None)
        return [
            {"id": i, "version": v, "status": st}
            for i, v, st in c.execute(
                "SELECT id,version,status FROM incidents WHERE owner_user_id IS NOT DISTINCT FROM %s ORDER BY id",
                (owner,))
        ]


@app.get(BASE + "/{incident}")
def detail(incident: ID, version: int | None = None, format: str = "json"):
    with db() as c:
        row = c.execute(
            "SELECT package,markdown FROM packages WHERE incident_id=%s AND version=coalesce(%s,version) ORDER BY version DESC LIMIT 1",
            (incident, version),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Package unavailable")
        if format == "md":
            return PlainTextResponse(row[1])
        if format == "zip":
            from io import BytesIO
            from zipfile import ZIP_DEFLATED, ZipFile

            from fastapi.responses import Response

            package = ApprovalPackage.model_validate(row[0])
            output = BytesIO()
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                archive.writestr(
                    "approval_package.json", package.model_dump_json(indent=2)
                )
                archive.writestr("approval_package.md", row[1])
                archive.writestr("trace.json", json.dumps(package.trace, indent=2))
                archive.writestr(
                    "usage_declaration.json",
                    package.usage_manifest.model_dump_json(indent=2),
                )
            filename = f"{incident}-v{package.package_version}.zip"
            return Response(
                output.getvalue(),
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        if format in ("usage_manifest", "trace"):
            return row[0][format]
        return row[0]


@app.post(BASE + "/{incident}/review")
def review(incident: ID, review: Review):
    with db() as c:
        row = c.execute(
            "UPDATE incidents SET status='REVIEWING' WHERE id=%s AND version=%s AND status='PENDING' RETURNING version",
            (incident, review.expected_version),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Stale version or closed review")
        p = ApprovalPackage.model_validate(
            c.execute(
                "SELECT package FROM packages WHERE incident_id=%s AND version=%s",
                (incident, row[0]),
            ).fetchone()[0]
        )
        if (
            review.decision == "APPROVE"
            and p.read_only_attestation.status != "VERIFIED"
        ):
            raise HTTPException(409, "Unverified")
    outcome = run(
        incident,
        Command(
            resume={"decision": review.decision, "feedback": redact(review.feedback)}
        ),
    )
    review_events = [
        entry
        for entry in outcome["trace"]
        if entry["stage"] == "Review" and entry["version"] == p.package_version
    ]
    p = p.model_copy(
        update={"review_status": review.decision, "trace": [*p.trace, *review_events]}
    )
    with db() as c:
        c.execute(
            "UPDATE packages SET package=%s,markdown=%s WHERE incident_id=%s AND version=%s",
            (
                Jsonb(p.model_dump(mode="json")),
                markdown(p),
                incident,
                p.package_version,
            ),
        )
        if review.decision != "SEND_BACK":
            c.execute(
                "UPDATE incidents SET status=%s WHERE id=%s",
                (review.decision, incident),
            )
        if review.decision == "APPROVE" and p.root_cause:
            c.execute(
                "INSERT INTO episodic_memories(namespace,incident_id,summary,embedding) VALUES (%s,%s,%s,%s::vector)",
                (
                    outcome.get("namespace", os.getenv("MEMORY_NAMESPACE", "demo")),
                    incident,
                    p.root_cause,
                    outcome.get("embedding"),
                ),
            )
    return detail(incident)


@app.get(BASE + "/{incident}/events")
def events(incident: ID, last_event_id: int = Header(default=0, ge=0)):
    async def stream():
        cursor = last_event_id
        while True:
            with db() as c:
                status = c.execute(
                    "SELECT status FROM incidents WHERE id=%s", (incident,)
                ).fetchone()
                rows = c.execute(
                    "SELECT id,event FROM telemetry_events WHERE incident_id=%s AND id>%s ORDER BY id LIMIT 100",
                    (incident, cursor),
                ).fetchall()
            for cursor, e in rows:
                yield f"id: {cursor}\ndata: " + json.dumps(e) + "\n\n"
            if len(rows) == 100:
                continue
            if status and status[0] not in ("RUNNING", "REVIEWING"):
                yield "event: done\ndata: " + status[0] + "\n\n"
                return
            await asyncio.sleep(0.4)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@app.get("/api/v1/evals/latest")
def report():
    path = Path("evals/eval_report.json")
    return json.loads(path.read_text()) if path.exists() else {"status": "Unverified"}
