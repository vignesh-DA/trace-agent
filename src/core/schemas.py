import hashlib
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Group = Literal[
    "logs",
    "metrics_alerts",
    "code_config",
    "data_schema",
    "pipelines_storage",
    "iam_network",
    "history_docs",
]
ID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
EV = Annotated[str, Field(pattern=r"^EV-[0-9a-f]{32}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class NormalizedAlert(Contract):
    provider: ID
    provider_event_id: str = Field(min_length=1, max_length=256)
    source_timestamp_utc: AwareDatetime
    service: ID
    environment: ID
    severity: ID
    state: Literal["FIRING", "RESOLVED"]
    fingerprint: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=1024)
    raw_payload: dict

    @field_validator("source_timestamp_utc")
    @classmethod
    def normalize_time(cls, value):
        return value.astimezone(UTC)


class CheckParams(Contract):
    entity: str = Field(max_length=256)
    window_start: AwareDatetime
    window_end: AwareDatetime


class ToolCallIntent(Contract):
    hypothesis_id: ID
    tool_name: Literal[
        "get_dependencies",
        "inspect_schema",
        "get_iam_policy",
        "check_network_path",
        "inspect_tls_cert",
        "read_config",
        "list_commits",
        "list_deployments",
        "list_pipeline_runs",
        "get_task_logs",
        "get_audit_events",
        "get_trace",
        "search_logs",
        "query_metrics",
    ]
    params: CheckParams
    rationale: str


class ChallengerObjection(Contract):
    required_evidence_check: ToolCallIntent


class TruncationMeta(Contract):
    truncated: bool
    rows_returned: int
    bytes_returned: int
    pages_examined: int
    has_more: bool


class Evidence(Contract):
    incident_id: ID
    evidence_id: EV
    source: Group
    event_time_utc: AwareDatetime
    tool_call_id: ID
    content: str
    content_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    injection_patterns: tuple[str, ...] = ()
    injection_flagged: bool = False

    @field_validator("event_time_utc")
    @classmethod
    def utc(cls, v: datetime):
        return v.astimezone(UTC)


class ReadOnlyAttestation(Contract):
    status: Literal["UNVERIFIED", "VERIFIED", "VIOLATION_ATTEMPTED", "FAILED"] = (
        "UNVERIFIED"
    )
    executed_writes: int = Field(default=0, ge=0)
    calls: int = 0


class Review(Contract):
    expected_version: int = Field(ge=1, strict=True)
    decision: Literal["APPROVE", "REJECT", "SEND_BACK"]
    feedback: str = Field(default="", max_length=1000)

    @model_validator(mode="before")
    @classmethod
    def accept_action_note(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            for alias, field in (("action", "decision"), ("note", "feedback")):
                if alias in data and field not in data:
                    data[field] = data.pop(alias)
        return data


class Hypothesis(Contract):
    claim: str
    origin: Literal["observation", "memory", "model", "human_feedback"]
    status: Literal[
        "OPEN", "SUPPORTED", "REJECTED", "BLOCKED", "WEAKENED", "FALSIFIED"
    ] = "OPEN"
    next_falsification_check: ToolCallIntent | None = None
    citations: list[EV] = []


class Edge(Contract):
    source: EV
    target: EV
    kind: Literal["OBSERVED", "INFERRED", "REJECTED"]


class UsageManifest(Contract):
    models: list[dict]
    temperature: int = 0
    seed: int = 42
    tokens: int = 0
    tool_calls: int
    code_executions: int
    external_services: list[str]
    libraries: dict[str, str]
    prompt_hashes: list[str]
    configuration: dict


class ApprovalPackage(Contract):
    failure_domain: str = "UNKNOWN"
    severity: Literal["HIGH", "MEDIUM", "LOW", "NONE", "UNKNOWN"] = "UNKNOWN"
    classification_basis: str = ""
    classification_citations: list[EV] = []
    dependency_path: list[str] = []
    dependency_citations: list[EV] = []
    intake_to_brief_seconds: float | None = None
    incident_id: ID
    package_version: int = Field(ge=1)
    triage: str
    root_cause: str | None
    citations: list[EV]
    confidence: float = Field(ge=0, le=1)
    confidence_band: Literal["HIGH", "MODERATE", "INSUFFICIENT_EVIDENCE"]
    abstention_triggered: bool
    missing_evidence: list[str]
    confirmed_facts: list[str]
    hypotheses: list[Hypothesis]
    causal_edges: list[Edge]
    evidence_items: list[Evidence]
    read_only_attestation: ReadOnlyAttestation
    remediation: list[str]
    trace: list[dict]
    usage_manifest: UsageManifest
    review_status: Literal["PENDING", "APPROVE", "REJECT", "SEND_BACK"] = "PENDING"

    @model_validator(mode="after")
    def validate_evidence(self):
        records = {e.evidence_id: e for e in self.evidence_items}
        if len(records) != len(self.evidence_items):
            raise ValueError("Repeated evidence ID")
        for e in records.values():
            if (
                e.incident_id != self.incident_id
                or hashlib.sha256(e.content.encode()).hexdigest() != e.content_sha256
            ):
                raise ValueError("Evidence provenance mismatch")
            if (
                not e.content.startswith(f'<DATA_ONLY id="{e.evidence_id}">')
                or not e.content.endswith("</DATA_ONLY>")
                or e.content.count("<") != 2
            ):
                raise ValueError("Invalid quarantine")
        refs = set(self.citations + self.classification_citations + self.dependency_citations)
        if any(records[i].injection_flagged for i in refs if i in records):
            raise ValueError("Quarantined evidence cannot support conclusions")
        for h in self.hypotheses:
            if h.origin == "memory" and (h.status != "OPEN" or h.citations):
                raise ValueError("Memory cannot prove a cause")
            refs.update(h.citations)
        for edge in self.causal_edges:
            refs.update([edge.source, edge.target])
        if not refs <= records.keys():
            raise ValueError("Unknown citation")
        for edge in self.causal_edges:
            if (
                edge.kind != "REJECTED"
                and records[edge.source].event_time_utc
                > records[edge.target].event_time_utc
            ):
                raise ValueError("Reverse causal edge")
        if self.abstention_triggered:
            if (
                self.root_cause
                or not self.missing_evidence
                or self.confidence_band != "INSUFFICIENT_EVIDENCE"
            ):
                raise ValueError("Invalid abstention")
        elif (
            not self.root_cause
            or not self.citations
            or self.read_only_attestation.status != "VERIFIED"
            or any(records[k].injection_flagged for k in self.citations)
        ):
            raise ValueError("Unsupported diagnosis")
        return self
