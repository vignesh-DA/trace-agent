"""Exercise the GitHub routes with real PostgreSQL in an isolated transaction."""
import hashlib
import hmac
import json
import os
import secrets
from contextlib import contextmanager
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api import github
from src.api.main import app


def exercise():
    secret = secrets.token_hex(32)
    os.environ.update(GITHUB_APP_SLUG="trace-integration-test", GITHUB_ACCOUNT_ID="42",
                      GITHUB_WEBHOOK_SECRET=secret, TRACE_REQUIRE_AUTH="true",
                      TRACE_REVIEW_TOKEN=secrets.token_hex(32))
    client = TestClient(app)
    operator = {"Authorization":"Bearer "+os.environ["TRACE_REVIEW_TOKEN"]}
    installation = {"id":123,"account":{"id":42}}
    repository = {"id":73,"full_name":"owner/example","owner":{"id":42}}
    with github.db() as connection:
        schema = "github_test_" + uuid4().hex
        connection.execute("CREATE SCHEMA "+schema)
        connection.execute("SET LOCAL search_path TO "+schema)
        connection.execute(github.DDL)

        @contextmanager
        def transaction():
            with connection.transaction():
                yield connection

        original = github.db
        github.db = transaction
        def send(event, payload, delivery=None, invalid=False):
            raw=json.dumps({"installation":installation,**payload}).encode()
            signature=hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()
            return client.post(github.HOOK,content=raw,headers={
                "X-GitHub-Event":event,"X-GitHub-Delivery":str(delivery or uuid4()),
                "X-Hub-Signature-256":"sha256="+("0"*64 if invalid else signature)})
        def view():
            return client.get(github.BASE,headers=operator).raise_for_status().json()
        try:
            assert view()["install_url"].endswith("/trace-integration-test/installations/new")
            setup={"action":"created"}
            assert send("installation",setup,invalid=True).status_code==403
            assert view()["repositories"]==[]
            assert view()["last_repository_delivery"] is None
            assert send("installation",setup).json()["status"]=="updated"
            assert view()["last_repository_delivery"] and view()["repositories"] == []
            added={"action":"added","repositories_added":[repository]}
            added_id=uuid4()
            assert send("installation_repositories",added,added_id).json()["status"]=="updated"
            assert send("installation_repositories",added,added_id).json()["status"]=="duplicate"
            assert send("installation",setup).json()["status"]=="updated"
            assert len(view()["repositories"])==1
            assert view()["repositories"][0]["name"]=="owner/example"
            selector={"installation":123,"repo":73}
            assert client.post(github.BASE+"/select",json=selector).status_code==401
            client.post(github.BASE+"/select",json=selector,headers=operator).raise_for_status()
            push={"repository":repository,"after":"a"*40,"ref":"refs/heads/main"}
            delivery=uuid4()
            assert send("push",push,delivery).json()["status"]=="recorded"
            assert send("push",push,delivery).json()["status"]=="duplicate"
            assert send("push",{**push,"repository":dict(repository,id=74)}).json()["status"]=="ignored"
            for status in ("in_progress","completed"):
                run={"id":1234,"head_sha":"a"*40,"head_branch":"main","run_attempt":1,"status":status,
                     "conclusion":"success" if status=="completed" else None}
                assert send("workflow_run",{"repository":repository,"workflow_run":run}).json()["status"]=="recorded"
            activities=view()["activity"]
            assert len(activities)==3 and {x["status"] for x in activities}=={None,"completed","in_progress"}
            removed={"action":"removed","repositories_removed":[repository]}
            removed_id=uuid4()
            assert send("installation_repositories",removed,removed_id).json()["status"]=="updated"
            assert send("installation_repositories",removed,removed_id).json()["status"]=="duplicate"
            assert view()["repositories"]==[] and view()["activity"]==[]
            assert send("push",push).json()["status"]=="ignored"
        finally:
            github.db=original
            connection.rollback()
    print("GitHub installation, repo selection, push, Actions transitions, invalid signature, duplicate, scope and removal passed")


if __name__=="__main__":
    exercise()
