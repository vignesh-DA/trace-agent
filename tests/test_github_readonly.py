from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.gateway import github_readonly as readonly


def test_inspection_is_scoped_and_read_only(monkeypatch):
    calls = []
    monkeypatch.setattr(readonly, "app_token", lambda installation, repo:
                        calls.append((installation, repo)) or "test-token")

    def get(url, **kwargs):
        calls.append(url)
        assert kwargs["follow_redirects"] is False
        if url.endswith("/repositories/42"):
            body = {"id": 42, "full_name": "owner/project", "default_branch": "main", "private": True}
        elif url.endswith("/commits"):
            body = [{"sha": "abc"}]
        else:
            body = {"workflow_runs": [{"head_sha": "abc", "status": "completed", "conclusion": "success"}]}
        return SimpleNamespace(status_code=200, json=lambda: body)

    monkeypatch.setattr(readonly.httpx, "get", get)
    result = readonly.inspect_repository(7, 42)
    assert calls == [(7, 42), "https://api.github.com/repositories/42",
                     "https://api.github.com/repos/owner/project/commits",
                     "https://api.github.com/repos/owner/project/actions/runs"]
    assert result["checks"]["latest_actions_run"]["conclusion"] == "success"


def test_missing_app_key_fails_closed(monkeypatch):
    monkeypatch.delenv("GITHUB_APP_PRIVATE_KEY_B64", raising=False)
    with pytest.raises(HTTPException) as exc:
        readonly.inspect_repository(7, 42)
    assert exc.value.status_code == 503
