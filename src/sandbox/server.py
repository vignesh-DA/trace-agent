"""Interpret a single bounded Python expression without eval or arbitrary imports."""

import ast
from pathlib import Path
from typing import get_args

import duckdb
import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import Field

from src.core.schemas import ID, Contract, Evidence, Group
from src.gateway.tools import TOOLS
from src.security.gateway_guards import redact

app = FastAPI()


class Request(Contract):
    incident_id: ID
    script: str = Field(max_length=128)
    params: dict[str, str] = {}


def locked():
    db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "96MB"})
    db.execute("SET enable_external_access = false; SET lock_configuration = true;")
    return db


def parse(script):
    try:
        node = ast.parse(script, mode="eval").body
    except SyntaxError:
        raise HTTPException(400, "Invalid expression")
    match node:
        case ast.Call(
            func=ast.Name(id="timeline"), args=[ast.Constant(value=group)], keywords=[]
        ) if group in get_args(Group) or group in TOOLS:
            return group
    raise HTTPException(400, "Expected timeline(group)")


@app.post("/execute")
def execute(req: Request):
    group = parse(req.script)
    route = "tools" if group in TOOLS else "read"
    with httpx.Client(
        transport=httpx.HTTPTransport(uds="/run/broker/broker.sock"), timeout=8
    ) as client:
        result = (
            client.get(
                f"http://broker/{route}/{req.incident_id}/{group}",
                params={
                    k: v
                    for k, v in req.params.items()
                    if k in ("entity", "window_start", "window_end", "service", "level", "query_substring", "page_token", "max_bytes")
                },
            )
            .raise_for_status()
            .json()
        )
    items = [Evidence.model_validate(i) for i in result["items"]]
    with locked() as db:
        db.execute("CREATE TABLE snapshot(id VARCHAR,t TIMESTAMPTZ)")
        if items:
            db.executemany(
                "INSERT INTO snapshot VALUES (?,?)",
                [(i.evidence_id, i.event_time_utc) for i in items],
            )
        ids = [
            r[0]
            for r in db.execute(
                "SELECT id FROM snapshot ORDER BY t LIMIT 500"
            ).fetchall()
        ]
    result["summary"] = redact(f"{len(ids)} observations")
    result["references"] = ids
    return result


if __name__ == "__main__":
    path = Path("/run/sandbox/exec.sock")
    path.unlink(missing_ok=True)
    uvicorn.run(app, uds=str(path))
