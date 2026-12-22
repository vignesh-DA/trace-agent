"""Exercise all named operations via the private gateway from the API container."""

import httpx

from src.core.store import ledger
from src.gateway.tools import TOOLS

with httpx.Client(base_url="http://gateway:8010", timeout=10) as client:
    for name in TOOLS:
        params = {}
        if name == "run_ro_sql":
            params = {"sql": "SELECT source FROM ro_views.events LIMIT 5"}
        if name == "search_past_incidents":
            params = {"query": "disabled"}
        result = (
            client.get("/tools/INC-01/" + name, params=params).raise_for_status().json()
        )
        assert result["status"] == "OK" or (
            name == "search_past_incidents" and result["status"] == "NO_DATA"
        ), (name, result["status"])
        stored = ledger("INC-01")
        assert all(stored[item["evidence_id"]] == item for item in result["items"])
        print(name, result["status"], flush=True)
    assert (
        client.get(
            "/tools/INC-01/search_logs", params={"start": "2035-01-01T00:00:00Z"}
        ).json()["status"]
        == "NO_DATA"
    )
    assert (
        client.get(
            "/tools/guard-test/run_ro_sql",
            params={"sql": "DELETE FROM ro_views.events"},
        ).json()["status"]
        == "PERMISSION_DENIED"
    )
    assert client.get("/attest/guard-test").json()["status"] == "VIOLATION_ATTEMPTED"
