"""Map AI Credits to LiteLLM's OpenAI-compatible transport."""

import os


def offline():
    flag = os.getenv("OFFLINE_MOCK_LLM", "true").lower()
    if flag not in ("true", "false"):
        raise ValueError("OFFLINE_MOCK_LLM must be true or false")
    if flag == "false" and not os.getenv("GEMINI_API_KEY", "").strip():
        raise ValueError("Live inference requires GEMINI_API_KEY")
    return flag == "true"


def connection():
    if offline() or os.getenv("LLM_PROVIDER") != "aicredits":
        return {}
    base = os.environ["LLM_BASE_URL"].rstrip("/")
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if base != "https://aicredits.in/v1" or not key:
        raise ValueError("Invalid AI Credits endpoint or missing API key")
    return {"api_base": base, "api_key": key}
