"""Export sanitized samples from stateless investigations in the API container."""

import json
from pathlib import Path

from src.graph.workflow import initial, workflow
from src.outputs.package_exporter import compile_package, markdown


def write(p, root):
    folder = Path(root) / p.incident_id
    folder.mkdir(exist_ok=True, parents=True)
    for name, text in {
        "approval_package.json": p.model_dump_json(indent=2),
        "approval_package.md": markdown(p),
        "trace.json": json.dumps(p.trace, indent=2),
        "usage_declaration.json": p.usage_manifest.model_dump_json(indent=2),
    }.items():
        (folder / name).write_text(text, encoding="utf8")


if __name__ == "__main__":
    graph = workflow()
    for i in range(1, 5):
        s = graph.invoke(dict(initial(f"INC-{i:02}"), stateless=True))
        package = compile_package(s)
        assert package.read_only_attestation.status == "VERIFIED"
        write(package, "/tmp/samples")
