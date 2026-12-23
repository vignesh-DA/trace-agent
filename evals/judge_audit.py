from pathlib import Path

import yaml


def test_network_boundary():
    services = yaml.safe_load(Path("docker-compose.yml").read_text())["services"]
    assert set(services["api"]["networks"]).isdisjoint(
        {"sim_control_net", "target_net"}
    )
    assert set(services["gateway"]["networks"]) == {"gateway_net", "target_net", "connector_egress"}
    s = services["sandbox"]
    assert s["network_mode"] == "none" and s["read_only"] and s["cap_drop"] == ["ALL"]
    assert s["user"] == "10001:10001" and s["security_opt"] == [
        "no-new-privileges:true"
    ]


def test_registry():
    import pytest
    from fastapi import HTTPException

    from src.gateway.main import app, search
    from src.sandbox.server import parse

    assert len(search()) == 7
    assert all(r.methods <= {"GET", "HEAD"} or
               (r.path == "/gcp/verify/{connection_id}" and r.methods == {"POST"})
               for r in app.routes)
    with pytest.raises(HTTPException):
        parse("open('/etc/passwd')")


def test_normalization():
    from src.gateway.main import normalize

    rows = normalize(
        {
            "points": [
                {
                    "interval": {"endTime": f"2025-01-0{n}T12:00:00Z"},
                    "value": {"doubleValue": str(n)},
                }
                for n in (2, 1)
            ]
        }
    )
    assert [r[1] for r in rows] == ["1.0", "2.0"]


def test_challenger_rejects_unlinked_claim():
    from src.graph.workflow import independent

    assert not independent("EV-" + "0" * 32, [])


def test_review_boundary():
    import pytest

    from src.api.main import app
    from src.core.schemas import Review

    with pytest.raises(ValueError):
        Review(decision="APPROVE")
    assert {r.path for r in app.routes if "POST" in r.methods} == {
        "/api/v1/github/webhook",
        "/api/v1/github/select",
        "/api/v1/github/dry-run",
        "/api/v1/connections/github/start",
        "/api/v1/connections/github/callback",
        "/api/v1/connections/github/verify",
        "/api/v1/incidents/intake",
        "/api/v1/incidents/{incident}",
        "/api/v1/incidents/{incident}/review",
        "/api/v1/connections/gcp",
        "/api/v1/connections/gcp/verify",
        "/api/v1/webhooks/gcp/{connection_id}",
    }


def test_package_evidence():
    import hashlib

    from src.core.schemas import ApprovalPackage

    paths = list(Path("samples").glob("*/approval_package.json"))
    assert len(paths) >= 4
    for path in paths:
        package = ApprovalPackage.model_validate_json(path.read_text(encoding="utf-8"))
        ids = {e.evidence_id for e in package.evidence_items}
        for e in package.evidence_items:
            assert e.incident_id == package.incident_id
            assert hashlib.sha256(e.content.encode()).hexdigest() == e.content_sha256
            assert e.content.count("</DATA_ONLY>") == 1
        assert set(package.citations) <= ids
        assert all(set(h.citations) <= ids for h in package.hypotheses)
        assert all({e.source, e.target} <= ids for e in package.causal_edges)
        assert package.read_only_attestation.status == "VERIFIED"
        assert package.read_only_attestation.executed_writes == 0
        assert package.usage_manifest.configuration["offline_mock_llm"] is True
        assert package.usage_manifest.models
        assert all(
            m["provider"] == "offline_mock" for m in package.usage_manifest.models
        )
        assert not package.usage_manifest.external_services
        if package.incident_id == "INC-03":
            assert {
                e.source for e in package.evidence_items if e.injection_flagged
            } >= {"logs", "code_config", "history_docs"}
            assert package.triage == "ACTIVE" and package.review_status == "PENDING"
        if package.incident_id == "INC-04":
            assert package.abstention_triggered and package.confidence <= 0.55
            assert package.confidence_band == "INSUFFICIENT_EVIDENCE"
        if package.abstention_triggered:
            assert package.missing_evidence and package.root_cause is None
        else:
            assert package.citations
        for name in [
            "approval_package.md",
            "approval_package.json",
            "trace.json",
            "usage_declaration.json",
        ]:
            raw = (path.parent / name).read_text(encoding="utf-8")
            assert "CanaryZZ44" not in raw and "ops@example.org" not in raw
