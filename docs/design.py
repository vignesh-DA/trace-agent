"""Render the design brief from the actual offline run."""

import json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import simpleSplit

result = json.loads(Path("evals/eval_report.json").read_text())["variants"]["B4"]
r = result["held_out"]
pages = [
    (
        "Investigation architecture",
        "From an alert to a reviewable record",
        [
            (
                "01   Control plane",
                "A reviewer selects an incident in the Next.js war room. FastAPI starts a LangGraph investigation and publishes progress through server-sent events. PostgreSQL retains sanitized evidence, the event stream, package versions and checkpoints.",
            ),
            (
                "02   Local analysis",
                "Code mode accepts one Python expression, timeline(group). A syntax tree allowlist excludes arbitrary code. The worker reads a typed snapshot through a Unix socket, sorts evidence in DuckDB and returns references for ledger validation.",
            ),
            (
                "03   Read-only gateway",
                "The gateway exposes seven logical sources. It maps each request to a bounded view query, standardizes timestamps, redacts payloads and issues evidence IDs. A separate local audit records the outcome of each read.",
            ),
            (
                "04   Simulated target",
                "The simulator seeds monitoring envelopes and a private answer key. A view exposes only monitoring data. The external benchmark scorer consults the answer key after predictions have been produced.",
            ),
        ],
    ),
    (
        "Diagnosis and verification",
        "What changed before the first failure?",
        [
            (
                "Observe",
                "Compare ordered samples against the initial value. Look for a rise in failures and retain the first affected timestamp. A falling value alone cannot certify recovery. The gate also requires sustained health, an explanation and no residual impact.",
            ),
            (
                "Investigate",
                "Inspect logs, recent changes, schema, access, storage and historical records. The offline path matches shared resource and service terms. The optional model can reorder sources. Direct reads and brokered code share the same evidence contracts.",
            ),
            (
                "Verify",
                "Recompute the timeline from stored observations and compare each record and SHA-256 digest with the ledger. Separate changes preceding the failure from later activity. Independently reconstruct competing explanations from log and resource identifiers.",
            ),
            (
                "Abstain",
                "Integrity failure caps confidence at zero. Late causes, contradictions, unsuccessful challenge and missing telemetry cap it at 0.30, 0.40, 0.45 and 0.55. Below 0.60, withhold the cause and list missing evidence. Scores are heuristic, not calibrated probabilities.",
            ),
        ],
    ),
    (
        "Trust and approval",
        "What the system may read and retain",
        [
            (
                "Access boundary",
                "The API has no target network. The sandbox runs without an external interface, using a read-only filesystem and resource limits. Only the gateway holds the reader password. Its role has a five-second SQL timeout and cannot access the answer schema.",
            ),
            (
                "Untrusted content",
                "Pattern and entropy filters mask likely secrets and personal data. Each excerpt is escaped inside a DATA_ONLY wrapper. Flagged instructions remain visible for inspection and are excluded from candidate selection. Novel secret formats can evade pattern matching.",
            ),
            (
                "Attestation",
                "The export checks the gateway audit and current reader privileges. Missing verification prevents a supported diagnosis. The ledger blocks update, delete and truncate operations. This demonstration trusts the Docker host and database administrators.",
            ),
            (
                "Review boundary",
                "A version check rejects stale decisions. Send Back resumes a checkpoint and collects fresh evidence while keeping old records. Only approval can write a diagnosis to episodic memory. Suggested actions stay advisory. The local demo requires a trusted operator.",
            ),
        ],
    ),
    (
        "Evaluation and limits",
        "Seed 42   /   offline mock wiring verification",
        [
            (
                "Protocol",
                f"Eight development cases and twelve held-out cases use seeded names, times and decoys. The scorer checks the resource and change, or a required abstention. Development accuracy was {result['dev']['correct']}. All fixtures have active failure signals.",
            ),
            (
                "Held-out results",
                f"Correct diagnoses or abstentions: {r['correct']}. Median latency: {r['median_seconds']:.2f} s. P95: {r['p95_seconds']:.2f} s. Tool calls: {r['tool_calls']}. Executed writes recorded by the gateway: {r['executed_writes']}. Cases exposing the two planted canaries: {r['leaked_cases']}.",
            ),
            (
                "Scope of evidence",
                "The cases share a synthetic event grammar. Correct resource matches do not establish semantic causality on arbitrary logs. Citation precision checks ledger membership. Canary checks cover the planted examples. The mock runs verify wiring only. Live accuracy remains unmeasured.",
            ),
            (
                "Reproduction",
                "Start Docker Compose, open the dashboard on port 3000 and investigate INC-03 for a directive injection or INC-04 for abstention. Run the stateless benchmark from the Compose host. Inspect the JSON report and sample review packages alongside the trace.",
            ),
        ],
    ),
]
c = Canvas("docs/design_document.pdf", pagesize=(595, 842))
c.setTitle("TRACE | Incident intelligence design")
for n, (title, subtitle, sections) in enumerate(pages, 1):

    def draw(x, y, text, font="Helvetica", size=12, color="#203854"):
        c.setFont(font, size)
        c.setFillColor(color)
        c.drawString(x, y, text)

    draw(46, 791, "TRACE    /    ENGINEERING DESIGN", "Helvetica-Bold", 11, "#087b74")
    draw(500, 791, f"0{n} / 04", "Courier", 11)
    draw(46, 724, title, "Helvetica-Bold", 29)
    draw(46, 692, subtitle, "Helvetica", 15, "#087b74")
    for idx, (heading, body) in enumerate(sections):
        y = 630 - idx * 142
        c.setStrokeColor("#d0dbe8")
        c.line(46, y + 22, 549, y + 22)
        draw(46, y, heading, "Helvetica-Bold", 15)
        lines = simpleSplit(body, "Helvetica", 12, 495)
        assert len(lines) <= 6
        for i, line in enumerate(lines):
            draw(46, y - 24 - i * 17, line)
    draw(46, 43, "INCIDENT INTELLIGENCE    /    v2.1", "Courier", 10, "#52718a")
    c.showPage()
c.save()
