from fastapi.testclient import TestClient

from src.api.main import app
from src.core.schemas import ApprovalPackage
from src.core.store import db

with TestClient(app) as c:
    path = "/api/v1/incidents/INC-01"
    if c.get(path).status_code == 404:
        assert c.post(path).status_code == 202
    before = c.get(path).json()
    version = before["package_version"]
    assert (
        c.post(
            path + "/review",
            json={"expected_version": version + 1, "decision": "APPROVE"},
        ).status_code
        == 409
    )
    after = (
        c.post(
            path + "/review",
            json={"expected_version": version, "decision": "SEND_BACK"},
        )
        .raise_for_status()
        .json()
    )
    ApprovalPackage.model_validate(after)
    assert after["package_version"] == version + 1 and after["root_cause"]
    assert set(before["citations"]) <= {
        e["evidence_id"] for e in after["evidence_items"]
    }
    assert c.get(path + "?format=md").text.startswith("# TRACE")
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM episodic_memories WHERE incident_id='INC-01'"
        ).fetchone()
    print(
        "checkpoint resumed, version",
        version + 1,
        "prior evidence retained, stale review denied",
    )
