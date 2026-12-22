import json
import time

import pytest

from src.core.memory import vector
from src.core.provider import connection


def test_live_requires_key(monkeypatch):
    monkeypatch.setenv("OFFLINE_MOCK_LLM", "false")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        connection()


def test_offline_vector(monkeypatch):
    monkeypatch.setenv("OFFLINE_MOCK_LLM", "true")
    monkeypatch.setenv("TRACE_MODELS", "1")
    monkeypatch.setattr("src.core.memory.event", lambda *args, **kwargs: None)
    state = {"root_cause": "example", "start": time.time(), "tokens": 0}
    limits = {"INVESTIGATION_SECONDS": 90, "LLM_TOKENS": 30000}
    result = vector(state, limits)
    assert len(json.loads(result)) == 1536 and result == vector(state, limits)
