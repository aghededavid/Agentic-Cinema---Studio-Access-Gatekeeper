import os

import pytest

from clickhouse_mcp import write_access_log_batch


@pytest.mark.asyncio
async def test_write_access_log_batch_uses_single_insert(monkeypatch):
    os.environ["CLICKHOUSE_WRITE_HOST"] = "localhost"
    os.environ["CLICKHOUSE_WRITE_USER"] = "default"
    os.environ["CLICKHOUSE_WRITE_PASSWORD"] = "clickhouse"
    os.environ["CLICKHOUSE_DATABASE"] = "agentic_cinema"

    captured = {}

    async def fake_run_query(server_params, sql):
        captured["sql"] = sql
        return []

    monkeypatch.setattr("clickhouse_mcp._run_query", fake_run_query)

    await write_access_log_batch([
        {
            "agent_id": "agent-1",
            "agent_project": "project-atlas",
            "resource_type": "story_bible",
            "resource_id": "atlas-sc-001",
            "resource_project": "project-atlas",
            "action": "write",
            "decision": "allow",
            "risk_score": 0.05,
            "risk_reasons": ["seeded baseline history"],
            "request_id": "req-1",
            "event_time": "2024-01-01 10:00:00",
        },
        {
            "agent_id": "agent-2",
            "agent_project": "project-atlas",
            "resource_type": "story_bible",
            "resource_id": "atlas-sc-002",
            "resource_project": "project-atlas",
            "action": "write",
            "decision": "allow",
            "risk_score": 0.07,
            "risk_reasons": ["seeded baseline history"],
            "request_id": "req-2",
            "event_time": "2024-01-02 11:00:00",
        },
    ])

    sql = captured["sql"]
    assert "INSERT INTO access_log" in sql
    assert "decision_source" in sql
    assert "execution_status" in sql
    assert "VALUES (" in sql
    assert sql.count("VALUES") == 1
    assert "req-1" in sql
    assert "req-2" in sql
