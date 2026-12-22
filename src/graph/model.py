"""Optional LiteLLM selector. Untrusted output cannot introduce text or tools."""

import hashlib
import html
from src.graph.signals import linked
import os
import time

from src.core.provider import connection, offline
from src.core.store import event


def mock_choice(items, choices, path=()):
    if not choices:
        return "NONE"
    if not choices[0].startswith("EV-"):
        return choices[0]

    def excerpt(item):
        return html.unescape(item["content"].split(">", 1)[1].rsplit("<", 1)[0])

    logs = [i for i in items if i["source"] == "logs" and not i["injection_flagged"]]
    matches = [
        i["evidence_id"]
        for i in items
        if i["evidence_id"] in choices
        and i["source"] not in ("logs", "metrics_alerts", "history_docs")
        and not i["injection_flagged"]
        and any(
            i["event_time_utc"] <= log["event_time_utc"]
            and linked(excerpt(log), excerpt(i), path)
            for log in logs
        )
    ]
    return matches[0] if len(matches) == 1 else "NONE"


def select(s, instruction, choices, limits, skill, challenger=False):
    import litellm

    model = os.environ["LLM_MODEL"]
    if challenger and not s.get("stateless") and not offline():
        model = os.getenv("CHALLENGER_MODEL") or model
    options = connection()
    if options and "gemini-3" in model:
        options["reasoning_effort"] = "minimal"
    labels = {value: str(index) for index, value in enumerate(choices, 1)}
    numbered = {label: value for value, label in labels.items()}
    if offline():
        options["mock_response"] = labels.get(mock_choice(s["items"], choices, s.get("dependency_path", [])), "NONE")
        model = "openai/gpt-4o-mini"
    evidence = [
        f"{item['event_time_utc']} {item['source']} option={labels.get(item['evidence_id'], '-')}"
        f" {item['content']}"
        for item in s["items"]
        if not item["injection_flagged"]
    ]
    prompt = (
        skill
        + "\n"
        + instruction
        + "\nUse source and UTC time to distinguish changes from symptoms. "
        "Respond with only the integer option number, or NONE if unsupported.\n"
        + "\n".join(f"{label} = {value}" for label, value in numbered.items())
    )
    messages = [
        {"role": "system", "content": prompt},
        {
            "role": "user",
            "content": "\n".join(sorted(evidence)),
        },
    ]
    digest = hashlib.sha256(str(messages).encode()).hexdigest()
    s["hashes"].append(digest)
    seconds = limits["INVESTIGATION_SECONDS"] - time.time() + s["start"]
    if (
        seconds <= 0
        or len(str(messages).encode()) + 512 > limits["LLM_TOKENS"] - s["tokens"]
    ):
        s["missing_evidence"].append("Model budget")
        return None
    try:
        result = litellm.completion(
            **options,
            model=model,
            messages=messages,
            temperature=0,
            seed=42,
            max_tokens=512,
            timeout=seconds,
            num_retries=0,
        )
    except (
        litellm.exceptions.APIError,
        litellm.exceptions.AuthenticationError,
        litellm.exceptions.RateLimitError,
        litellm.exceptions.BadRequestError,
        litellm.exceptions.Timeout,
        litellm.exceptions.APIConnectionError,
    ):
        s["missing_evidence"].append("Model unavailable")
        event(s, "Model", status="SOURCE_UNAVAILABLE", prompt_hash=digest)
        return None
    usage = {
        "provider": "offline_mock"
        if offline()
        else os.getenv("LLM_PROVIDER") or model.split("/")[0],
        "model": model,
        "version": "mock-v1" if offline() else result.model,
        "tokens": result.usage.total_tokens,
    }
    s["models"].append(usage)
    s["tokens"] += usage["tokens"]
    choice = (result.choices[0].message.content or "").strip()
    selected = numbered.get(choice, choice if choice in choices else None)
    event(
        s,
        "Model",
        prompt_hash=digest,
        finish=result.choices[0].finish_reason,
        selected=selected,
        **usage,
    )
    return selected
