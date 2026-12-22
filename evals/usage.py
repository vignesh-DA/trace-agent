"""Aggregate only the four exported example runs, keeping benchmark figures separate."""

import json
from pathlib import Path

paths = sorted(Path("samples").glob("*/usage_declaration.json"))
runs = {p.parent.name: json.loads(p.read_text(encoding="utf8")) for p in paths}
if not runs:
    raise SystemExit("Generate sample packages first")
summary = {
    "scope": "Four offline example investigations only",
    "totals": {
        key: sum(run[key] for run in runs.values())
        for key in ("tokens", "tool_calls", "code_executions")
    },
    "runs": runs,
    "attribution": {
        "MIT": [
            "FastAPI",
            "Pydantic",
            "SQLGlot",
            "LangGraph",
            "DuckDB",
            "Next.js",
            "React",
            "React Flow",
            "Recharts",
            "Tailwind",
            "PostCSS",
        ],
        "Apache-2.0": ["detect-secrets", "TypeScript"],
        "LGPL": ["psycopg"],
        "PostgreSQL": ["PostgreSQL", "pgvector"],
        "BSD": ["HTTPX", "Uvicorn"],
    },
}
Path("usage_declaration.json").write_text(
    json.dumps(summary, indent=2), encoding="utf8"
)
