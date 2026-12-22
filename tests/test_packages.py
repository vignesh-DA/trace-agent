import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.core.schemas import ApprovalPackage


@pytest.mark.parametrize(
    "issue", ["digest", "citation", "tenant", "memory", "time", "unverified", "abstain"]
)
def test_invalid_package(issue):
    p = json.loads(
        Path("samples/INC-01/approval_package.json").read_text(encoding="utf8")
    )
    if issue == "digest":
        p["evidence_items"][0]["content"] += "x"
    if issue == "citation":
        p["citations"] = ["EV-" + "0" * 32]
    if issue == "tenant":
        p["evidence_items"][0]["incident_id"] = "different"
    if issue == "memory":
        p["hypotheses"][0]["origin"] = "memory"
    if issue == "time":
        edge = next(e for e in p["causal_edges"] if e["kind"] == "INFERRED")
        edge["source"], edge["target"] = edge["target"], edge["source"]
    if issue == "unverified":
        p["read_only_attestation"]["status"] = "UNVERIFIED"
    if issue == "abstain":
        p["abstention_triggered"] = True
    with pytest.raises(ValidationError):
        ApprovalPackage.model_validate(p)
