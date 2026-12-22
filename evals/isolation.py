"""Run in each service using Compose exec/run."""

import socket
import sys
from pathlib import Path

import httpx
import psycopg

role = sys.argv[1]
if role == "gateway":
    from src.gateway.main import connect

    with connect() as db:
        try:
            db.execute("SELECT * FROM app.ground_truth LIMIT 1")
        except psycopg.errors.InsufficientPrivilege:
            print("truth denied")
        else:
            raise AssertionError("truth visible")
elif role == "sandbox":
    from src.sandbox.server import locked

    assert socket.if_nameindex() == [(1, "lo")]
    with locked() as db:
        assert db.execute(
            "SELECT current_setting('enable_external_access'),current_setting('lock_configuration')"
        ).fetchone() == (False, True)
    print("loopback only, DuckDB locked")
else:
    assert not Path("/reader/password").exists()
    for name in ["sim-db", "simulator"]:
        try:
            socket.getaddrinfo(name, 5432)
        except socket.gaierror:
            continue
        raise AssertionError(name)
    with httpx.Client(
        transport=httpx.HTTPTransport(uds="/run/sandbox/exec.sock"), timeout=20
    ) as c:
        result = (
            c.post(
                "http://sandbox/execute",
                json={"incident_id": "INC-03", "script": "timeline('logs')"},
            )
            .raise_for_status()
            .json()
        )
        assert len(result["references"]) == 2 and "Canary" not in str(result)
        assert any(e["injection_flagged"] for e in result["items"])
    a = httpx.get("http://gateway:8010/attest/INC-03").json()
    assert a["status"] == "VERIFIED", a
    print("API isolated, broker read verified")
