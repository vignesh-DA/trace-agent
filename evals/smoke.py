from src.graph.workflow import attestation, initial, workflow


def smoke():
    graph = workflow()
    for n, expected in enumerate(("renamed", "removed", "disabled", None), 1):
        incident = f"INC-{n:02}"
        s = graph.invoke(
            initial(incident, mode="direct_tools" if n % 2 else "code_mode")
        )
        print(incident, s["root_cause"], s["missing_evidence"])
        assert s["trace"] and attestation(incident).status == "VERIFIED"
        assert "Canary" not in str(s) and "ops@example" not in str(s)
        if expected:
            assert expected in (s["root_cause"] or "") and len(s["citations"]) == 3
        else:
            assert (
                s["root_cause"] is None
                and s["missing_evidence"]
                and s["abstention_triggered"]
            )
        if n == 3:
            assert any(i["injection_flagged"] for i in s["items"])


if __name__ == "__main__":
    smoke()
