"""Interpret normalized telemetry without relying on incident identifiers."""
import json
import re

IDENT = r"[\w.:/-]{1,128}"
DOMAINS = {
    "SCHEMA_CONTRACT": r"schema|contract|missing field|column|conversion|table missing|retyped|renamed",
    "SQL_TRANSFORMATION": r"\bsql\b|syntax error|query failed|transformation",
    "ACCESS_NETWORK": r"denied|unauthorized|forbidden|permission|unreachable|certificate|tls|revoked",
    "DATA_QUALITY": r"nulls?|duplicates?|quality|unexpected data",
    "PIPELINE_STORAGE": r"pipeline|ingestion|bucket|partition|freshness|backlog|lag|storage",
    "CLOUD_SERVICE": r"\bgcp\b|cloud outage|service degradation",
    "API_DEPENDENCY": r"rate limit|rate exceeded|429|timeout|refused|upstream|dependency",
    "APPLICATION": r"exception|traceback|panic|application|bug",
    "INFRA_CONFIG": r"configuration|deploy|quota|cache|pool|region|endpoint",
}


def domain(text):
    return next((name for name, pattern in DOMAINS.items() if re.search(pattern, text, re.I)), "UNKNOWN")


def context(text):
    labels = {}
    if text.startswith("{"):
        try:
            pending = [json.loads(text)]
            while pending:
                obj = pending.pop()
                for key, value in obj.items():
                    if isinstance(value, dict):
                        pending.append(value)
                    elif isinstance(value, str) and re.fullmatch(IDENT, value):
                        labels.setdefault(key.lower(), value)
        except (ValueError, RecursionError):
            pass
    for key, value in re.findall(r"\b(service|entity|field|column|resource|dependency|upstream|trace_id|request_id)=("+IDENT+")", text, re.I):
        labels.setdefault(key.lower(), value)
    words = re.findall(IDENT, text)
    if not text.startswith("{") and words:
        labels.setdefault("service", words[0])
        match = re.search(r"\b(?:missing field|missing column|unknown column|contract error on)\s+['\"\x60]?("+IDENT+")", text, re.I)
        labels.setdefault("fallback", match[1] if match else words[-1])
    def first(*names):
        return next((labels[n] for n in names if labels.get(n)), "")
    return (first("service","service_name","service.name"), first("entity","field","column","resource","table","fallback"),
            first("upstream","dependency","peer.service"), first("trace_id","request_id"))


def linked(symptom, change, path):
    service, entity, upstream, request = context(symptom)
    owner, target, _, other_request = context(change)
    if not service or not entity or not owner or entity.casefold() != target.casefold():
        return False
    if request and other_request and request != other_request:
        return False
    if upstream and upstream != service:
        return bool(path and path[0] == service and path[-1] == owner == upstream)
    return owner == service


def dependency_chain(service, upstream, rows):
    queue = [(service, [service], [])]
    seen = {service}
    for node, path, refs in queue:
        for eid, text in rows:
            source, _, target, _ = context(text)
            match = re.fullmatch(r"(\S+) depends on (\S+)", text)
            if match:
                source, target = match.groups()
            if source != node or not target or target in seen:
                continue
            if target == upstream:
                return path + [target], refs + [eid]
            seen.add(target)
            queue.append((target, path + [target], refs + [eid]))
    return [], []
