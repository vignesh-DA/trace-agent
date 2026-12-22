"""From the Compose host, exercise the web proxy using fresh synthetic cases."""

import argparse
import io
import json
import subprocess
import uuid
import zipfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def query(service, statement):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            service,
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-Atc",
            statement,
        ],
        text=True,
    ).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--aicredits", action="store_true")
    args = parser.parse_args()
    for decision in ("APPROVE", "REJECT"):
        key = "TEST-" + uuid.uuid4().hex
        url = "http://127.0.0.1:3000/api/v1/incidents/" + key
        query(
            "sim-db",
            f"INSERT INTO app.events SELECT '{key}',source,payload FROM app.events WHERE incident_id='INC-03'",
        )

        def fetch(suffix="", data=None, url=url):
            payload = None if data is None else json.dumps(data).encode()
            request = Request(
                url + suffix, data=payload, headers={"Content-Type": "application/json"}
            )
            with urlopen(request, timeout=120) as response:
                return response.read()

        fetch(data={})
        assert b"event: done" in fetch("/events")
        original = json.loads(fetch())
        if args.aicredits:
            usage = original["usage_manifest"]
            print(
                key,
                usage["tokens"],
                [m["version"] for m in usage["models"]],
                original["missing_evidence"],
                flush=True,
            )
            assert usage["tokens"] > 0
            assert all(m["provider"] == "aicredits" for m in usage["models"])
            assert any(
                e["stage"] == "Embedding" and e.get("tokens") for e in original["trace"]
            )
        assert (
            original["root_cause"]
            and original["read_only_attestation"]["status"] == "VERIFIED"
        )
        revised = json.loads(
            fetch("/review", {"expected_version": 1, "decision": "SEND_BACK"})
        )
        assert revised["package_version"] == 2
        assert revised["root_cause"] and revised["root_cause"] == original["root_cause"]
        assert set(original["citations"]) <= {
            e["evidence_id"] for e in revised["evidence_items"]
        }
        reviewed = json.loads(
            fetch("/review", {"expected_version": 2, "decision": decision})
        )
        assert reviewed["review_status"] == decision
        assert reviewed["trace"][-1]["decision"] == decision
        assert json.loads(fetch("?version=1"))["review_status"] == "SEND_BACK"
        try:
            fetch("/review", {"expected_version": 2, "decision": decision})
        except HTTPError as error:
            assert error.code == 409
        else:
            raise AssertionError("Duplicate review accepted")
        with zipfile.ZipFile(io.BytesIO(fetch("?format=zip&version=2"))) as archive:
            assert json.loads(archive.read("approval_package.json")) == reviewed
            assert json.loads(archive.read("trace.json")) == reviewed["trace"]
            assert (
                json.loads(archive.read("usage_declaration.json"))
                == reviewed["usage_manifest"]
            )
            assert decision.encode() in archive.read("approval_package.md")
            for name in archive.namelist():
                assert b"CanaryZZ44" not in archive.read(name)
        count = query(
            "trace-db",
            f"SELECT count(*) FROM episodic_memories WHERE incident_id='{key}'",
        )
        assert count == ("1" if decision == "APPROVE" else "0")
        print(f"{decision} passed, version 2, {count} memories", flush=True)


if __name__ == "__main__":
    main()
