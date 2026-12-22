"""Optional vector retrieval. Representations are never accepted as evidence."""

import hashlib
import math
import os
import time

import httpx

from src.core.provider import connection, offline
from src.core.schemas import Evidence
from src.core.store import event, save


def vector(s, limits):
    model = os.getenv("EMBEDDING_MODEL", "gemini/gemini-embedding-2")
    text = s["root_cause"]
    if not text or os.getenv("TRACE_MODELS") != "1":
        return None
    remaining = limits["INVESTIGATION_SECONDS"] - time.time() + s["start"]
    if remaining < 1 or len(text.encode()) + 64 > limits["LLM_TOKENS"] - s["tokens"]:
        return None
    if offline():
        raw = hashlib.shake_256(text.encode()).digest(1536)
        values = [(v - 127.5) / 128 for v in raw]
        event(
            s,
            "Embedding",
            provider="offline_mock",
            model="shake256-test",
            dimensions=len(values),
            tokens=0,
        )
        return str(values)
    import litellm

    digest = hashlib.sha256(text.encode()).hexdigest()
    s["hashes"].append(digest)
    try:
        options = connection()
        if options:
            response = (
                httpx.post(
                    options["api_base"] + "/embeddings",
                    headers={"Authorization": "Bearer " + options["api_key"]},
                    json={
                        "model": model.removeprefix("openai/"),
                        "input": [text],
                        "dimensions": 1536,
                    },
                    timeout=remaining,
                )
                .raise_for_status()
                .json()
            )
        else:
            response = litellm.embedding(
                model=model,
                input=[text],
                output_dimensionality=1536,
                timeout=remaining,
                num_retries=0,
            ).model_dump()
        values = response["data"][0]["embedding"]
        usage = {
            "provider": os.getenv("LLM_PROVIDER") or model.split("/")[0],
            "model": model,
            "version": response["model"],
            "tokens": response["usage"]["total_tokens"],
        }
        s["tokens"] += usage["tokens"]
        s["models"].append(usage)
        if len(values) != 1536 or not all(math.isfinite(v) for v in values):
            raise ValueError("Invalid vector")
        event(s, "Embedding", prompt_hash=digest, **usage)
        return str([float(v) for v in values])
    except (
        httpx.HTTPError,
        litellm.exceptions.APIError,
        litellm.exceptions.BadRequestError,
        litellm.exceptions.AuthenticationError,
        litellm.exceptions.RateLimitError,
        litellm.exceptions.Timeout,
        litellm.exceptions.APIConnectionError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        TimeoutError,
    ) as exc:
        event(
            s,
            "Embedding",
            status="SOURCE_UNAVAILABLE",
            error=type(exc).__name__,
            prompt_hash=digest,
        )
        return None


def retrieve(s, limits):
    if s.get("stateless") or not s["confirmed_facts"]:
        return []
    s["embedding"] = vector(s, limits)
    term = s["confirmed_facts"][0].split(maxsplit=1)[-1]
    if s["calls"] >= limits["TOOL_CALLS"]:
        return []
    s["calls"] += 1
    try:
        response = (
            httpx.request(
                "GET",
                f"http://gateway:8010/tools/{s['incident_id']}/search_past_incidents",
                params={"query": s["root_cause"] or term},
                json=s["embedding"],
                timeout=6,
            )
            .raise_for_status()
            .json()
        )
        items = [Evidence.model_validate(i) for i in response["items"]]
        save(s["incident_id"], items, [])
        event(
            s,
            "Memory",
            status=response["status"],
            call=response["tool_call_id"],
            citations=[i.evidence_id for i in items],
        )
        return items
    except (httpx.HTTPError, ValueError, KeyError):
        event(s, "Memory", status="SOURCE_UNAVAILABLE")
        return []
