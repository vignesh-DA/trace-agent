from src.gateway.main import normalize
from src.gateway.tools import TOOLS, profile, records, scoped_sql, signatures
from src.simulator.cli import scenarios


def test_discovery():
    assert len(TOOLS) == 22
    for name in TOOLS:
        assert any(s.startswith(name + "(") for s in signatures(name))


def test_scope():
    statement = scoped_sql(
        "SELECT source FROM ro_views.events UNION SELECT source FROM ro_views.events LIMIT 2",
        "INC-01",
    )
    assert statement.count("incident_id = 'INC-01'") == 2


def test_window():
    _, events, _ = next(scenarios())
    rows = records(
        events["code_config"], "code_config", "list_commits", "", None, None, normalize
    )
    assert len(rows) == 1 and "retention" in rows[0][1]
    assert profile(events["data_schema"]["tools"]["get_dq_profile"]) == {
        "row_count": 3,
        "row_count_drop": 2,
        "duplicates": 1,
        "nulls": 1,
    }
