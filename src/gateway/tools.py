"""Positive registry for incident-scoped telemetry operations."""

import json
import os
import re
from datetime import UTC, datetime, timedelta

import httpx
from sqlglot import exp, parse_one

from src.security.gateway_guards import guard

GROUPS = {
    "logs": ("search_logs", "get_audit_events", "get_trace"),
    "metrics_alerts": ("query_metrics", "list_alerts", "get_cloud_health"),
    "code_config": (
        "list_commits",
        "get_commit_diff",
        "read_config",
        "list_deployments",
        "list_cloud_services",
    ),
    "data_schema": ("inspect_schema", "run_ro_sql", "get_dq_profile", "list_datasets", "list_tables", "list_jobs"),
    "pipelines_storage": (
        "list_pipeline_runs",
        "get_task_logs",
        "list_storage_objects",
        "list_buckets",
    ),
    "iam_network": ("get_iam_policy", "check_network_path", "inspect_tls_cert"),
    "history_docs": ("search_runbooks", "search_past_incidents", "get_dependencies"),
}
TOOLS = {name: group for group, names in GROUPS.items() for name in names}


def signatures(intent):
    words = set(re.findall("[a-z0-9]+", intent.lower()))
    result = []
    for name, group in TOOLS.items():
        if intent != group and words and not words.intersection((group + "_" + name).split("_")):
            continue
        arg = (
            "sql: str"
            if name == "run_ro_sql"
            else "query: str, start: datetime, end: datetime"
        )
        result.append(f"{name}(incident_id: str, {arg}) -> list[Evidence]")
    return result


def scoped_sql(sql, incident):
    tree = parse_one(guard(sql), read="postgres")
    if tree.find(exp.Placeholder):
        raise ValueError("Unbound parameters")
    for select in tree.find_all(exp.Select):
        if not select.find(exp.Table):
            raise ValueError("View required")
        select.where(
            exp.column("incident_id").eq(exp.Literal.string(incident)), copy=False
        )
    return guard(tree.sql(dialect="postgres"))


def profile(payload):
    rows = payload["rows"]
    baseline = payload["previous_count"]
    return {
        "row_count": len(rows),
        "row_count_drop": max(0, baseline - len(rows)),
        "duplicates": len(rows) - len({json.dumps(r, sort_keys=True) for r in rows}),
        "nulls": sum(v is None for row in rows for v in row.values()),
    }


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if not dt.tzinfo:
        raise ValueError("Timezone required")
    return dt.astimezone(UTC)


def live(name, query, start, end):
    if name == "get_cloud_health" and os.getenv("GCP_HEALTH_ENABLED") == "true":
        incidents = (
            httpx.get("https://status.cloud.google.com/incidents.json", timeout=5)
            .raise_for_status()
            .json()
        )
        return [
            (timestamp(u["created"]), u["text"])
            for incident in incidents
            for u in incident["updates"]
        ]
    if (
        name in ("list_commits", "get_commit_diff")
        and os.getenv("GITHUB_ENABLED") == "true"
    ):
        repo = os.environ["GITHUB_REPOSITORY"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not os.getenv("GITHUB_TOKEN"):
            raise PermissionError
        url = f"https://api.github.com/repos/{repo}/commits"
        params = {"since": start.isoformat(), "until": end.isoformat(), "per_page": 50}
        if name == "get_commit_diff":
            if not re.fullmatch("[a-fA-F0-9]{40}", query):
                raise ValueError("Invalid revision")
            url += "/" + query
            params = {}
        body = (
            httpx.get(
                url,
                headers={
                    "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                    "X-GitHub-Api-Version": "2026-03-10",
                },
                params=params,
                timeout=5,
            )
            .raise_for_status()
            .json()
        )
        if name == "get_commit_diff":
            return [
                (timestamp(body["commit"]["committer"]["date"]), f.get("patch", ""))
                for f in body["files"]
            ]
        return [
            (
                timestamp(c["commit"]["committer"]["date"]),
                c["sha"] + " " + c["commit"]["message"],
            )
            for c in body
        ]
    return None


def telemetry(scope, name, query, start, end, service, level, substring, offset):
    """Fetch a scoped page from a deployment-configured telemetry reader."""
    base = httpx.URL(os.environ["TRACE_TELEMETRY_URL"])
    token = os.getenv("TRACE_TELEMETRY_TOKEN")
    if base.scheme != "https" or not base.host or base.userinfo or base.query or base.fragment or not token:
        raise PermissionError
    if name not in TOOLS or name == "run_ro_sql":
        raise PermissionError
    params = dict(service=scope["service"], environment=scope["environment"],
                  entity=query, level=level, query_substring=substring, page_token=offset, limit=500)
    anchor = timestamp(scope["timestamp"])
    params.update(window_start=(start or anchor - timedelta(hours=1)).isoformat(),
                  window_end=(end or anchor + timedelta(minutes=5)).isoformat())
    with httpx.stream("GET", str(base).rstrip("/") + "/" + name, params=params,
                      headers={"Authorization": "Bearer " + token}, timeout=5, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > 2_000_000:
                raise ValueError("Provider page exceeds input budget")
            data.extend(chunk)
    body = json.loads(data)
    if not isinstance(body, dict) or not any(k in body for k in ("entries","points","data","updates")):
        raise ValueError("Invalid telemetry envelope")
    return body


def records(body, group, name, query, start, end, normalize):
    anchor = timestamp(body["onset"]) if "onset" in body else datetime.now(UTC)
    if group == "code_config" and name and name != "list_deployments":
        end = min(end or anchor, anchor)
        start = start or end - timedelta(hours=24)
    rows = live(name, query, start, end)
    if rows is None:
        payload = body.get("tools", {}).get(name)
        if isinstance(payload, dict) and payload.get("status") in (401, 403, 429, 503):
            req = httpx.Request("GET", "http://fixture")
            httpx.Response(payload["status"], request=req).raise_for_status()
        if (
            isinstance(payload, dict)
            and payload.get("required_entity")
            and payload["required_entity"] != query
        ):
            return []
        if payload is None:
            rows = normalize(body) if not name or name == GROUPS[group][0] else []
        elif name == "get_dq_profile":
            rows = [(timestamp(payload["timestamp"]), json.dumps(profile(payload)))]
        else:
            rows = normalize(payload)
    return [
        (t, msg)
        for t, msg in sorted(rows)
        if (not start or t >= start)
        and (not end or t <= end)
        and (name == "get_commit_diff" or query.casefold() in msg.casefold())
    ]
