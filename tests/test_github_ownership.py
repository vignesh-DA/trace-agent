from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from src.api import github


def test_each_user_receives_only_its_linked_account(monkeypatch):
    monkeypatch.setenv("CLERK_ENABLED", "true")
    connection = MagicMock()
    connection.execute.return_value.fetchone.side_effect = [(11,), (22,), None]

    @contextmanager
    def database():
        yield connection

    monkeypatch.setattr(github, "db", database)
    alice = SimpleNamespace(state=SimpleNamespace(owner="user_alice"))
    bob = SimpleNamespace(state=SimpleNamespace(owner="user_bob"))
    stranger = SimpleNamespace(state=SimpleNamespace(owner="user_other"))
    assert github.account_for_request(alice) == 11
    assert connection.execute.call_args.args[1] == ("user_alice",)
    assert github.account_for_request(bob) == 22
    assert connection.execute.call_args.args[1] == ("user_bob",)
    with pytest.raises(HTTPException) as error:
        github.select_repo(github.Selection(installation=1, repo=2), stranger)
    assert error.value.status_code == 404


def test_repository_check_uses_signed_in_user(monkeypatch):
    from src.api import connector_rpc
    monkeypatch.setenv("CLERK_ENABLED", "true")
    request = SimpleNamespace(state=SimpleNamespace(owner="user_alice"))
    monkeypatch.setattr(github, "account_for_request", lambda received: 11 if received is request else None)
    connection = MagicMock()
    connection.execute.return_value.fetchone.return_value = (42, 73)

    @contextmanager
    def database():
        yield connection

    monkeypatch.setattr(github, "db", database)
    gateway = MagicMock(return_value={"repository": "alice/project"})
    monkeypatch.setattr(connector_rpc, "request", gateway)
    assert github.dry_run(request) == {"repository": "alice/project"}
    gateway.assert_called_once_with("github/read", installation=42, repo=73)
