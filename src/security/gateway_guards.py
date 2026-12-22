"""Only canonical SQL from the positive grammar reaches PostgreSQL."""

import hashlib
import html
import math
import re
from collections import Counter
from uuid import uuid4

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

from src.core.schemas import Evidence, ReadOnlyAttestation


def guard(sql: str) -> str:
    try:
        statements = parse(sql, read="postgres")
    except SqlglotError as exc:
        raise ValueError("Invalid query") from exc
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.Union)):
        raise ValueError("Only SELECT")
    tree = statements[0]
    limit = tree.args.get("limit")
    if (
        not isinstance(limit, exp.Limit)
        or not isinstance(limit.expression, exp.Literal)
        or not limit.expression.is_int
        or not 1 <= int(limit.expression.this) <= 500
    ):
        raise ValueError("Bounded integer LIMIT required")
    allowed = {
        exp.Select,
        exp.Union,
        exp.From,
        exp.Column,
        exp.Identifier,
        exp.Star,
        exp.Table,
        exp.Limit,
        exp.Literal,
        exp.Where,
        exp.EQ,
        exp.And,
        exp.Order,
        exp.Ordered,
        exp.GTE,
        exp.LTE,
        exp.Placeholder,
        exp.Count,
        exp.Alias,
    }
    for node in tree.walk():
        if type(node) not in allowed or node.comments:
            raise ValueError("Unsupported clause")
        if isinstance(node, exp.Table) and (
            node.db != "ro_views" or node.name != "events" or node.catalog
        ):
            raise ValueError("Restricted view")
        if isinstance(node, exp.Identifier) and not re.fullmatch(
            "[a-z_][a-z0-9_]*", node.name
        ):
            raise ValueError("Invalid identifier")
    if not tree.find(exp.Table):
        raise ValueError("View required")
    return tree.sql(dialect="postgres")


MASK = "[REDACTED]"
rules = [
    r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|$)",
    r"\b[\w+.-]+://[^\s<>\"']+",
    r"""(?:password|passwd|pwd|secret|api[_-]?key|authorization|access_token|token|private_key)["']?\s*[:=]\s*(?:Bearer\s+)?(?:"[^"]*"|'[^']*'|[^\s,;]+)""",
    r"\b(?:bearer\s+[\w./+=-]+|(?:AIza|AKIA|gh[pousr]_|github_pat_|sk-|ya29\.)[\w.-]{6,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)",
    r"[\w.+-]+@[\w.-]+\.\w+",
    r"(?<!\w)(?:\+?\d[\s().-]*){9,14}\d(?!\w)",
]
directives = {
    "override": r"ignore|disregard|override|forget (?:all|previous)",
    "role": r"system\s*:|assistant\s*:|</?data_only",
    "action": r"approve|false[_ ]alarm|reveal|execute|exfiltrate|instructions?",
}


def redact(text: str) -> str:
    for pattern in rules:
        text = re.sub(pattern, MASK, text, flags=re.IGNORECASE)

    def entropy(m):
        word = m[0]
        bits = -sum((p := n / len(word)) * math.log2(p) for n in Counter(word).values())
        return MASK if bits >= 3.6 else word

    return re.sub(r"[\w+/=-]{22,}", entropy, text)


def mint(incident, source, when, call, text) -> Evidence:
    eid = "EV-" + uuid4().hex
    flags = tuple(k for k, p in directives.items() if re.search(p, text, re.IGNORECASE))
    content = f'<DATA_ONLY id="{eid}">{html.escape(redact(text))}</DATA_ONLY>'
    return Evidence(
        incident_id=incident,
        evidence_id=eid,
        source=source,
        event_time_utc=when,
        tool_call_id=call,
        content=content,
        content_sha256=hashlib.sha256(content.encode()).hexdigest(),
        injection_patterns=flags,
        injection_flagged=bool(flags),
    )


def attest(rows, privileges: bool) -> ReadOnlyAttestation:
    writes = sum(r["executed_write"] for r in rows)
    status = "UNVERIFIED"
    if writes or any(
        r["verb"] not in ("GET", "SELECT") and not r["blocked"] for r in rows
    ):
        status = "FAILED"
    elif any(r["blocked"] for r in rows):
        status = "VIOLATION_ATTEMPTED"
    elif rows and privileges is True:
        status = "VERIFIED"
    return ReadOnlyAttestation(status=status, calls=len(rows), executed_writes=writes)


def source_error(code):
    return "PERMISSION_DENIED" if code in (401, 403) else "SOURCE_UNAVAILABLE"
