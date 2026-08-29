"""Static checks for the ClickHouse read/write privilege contract."""
from pathlib import Path

from gatekeeper.clickhouse_mcp import _read_server_params, _write_server_params


def test_read_server_is_read_only_by_configuration(monkeypatch):
    monkeypatch.setenv("CLICKHOUSE_READ_HOST", "read.example")
    monkeypatch.setenv("CLICKHOUSE_READ_USER", "reader")
    monkeypatch.setenv("CLICKHOUSE_READ_PASSWORD", "secret")

    environment = _read_server_params().env

    assert environment["CLICKHOUSE_USER"] == "reader"
    assert "CLICKHOUSE_ALLOW_WRITE_ACCESS" not in environment


def test_write_server_enables_mcp_insert_path_only(monkeypatch):
    monkeypatch.setenv("CLICKHOUSE_WRITE_HOST", "write.example")
    monkeypatch.setenv("CLICKHOUSE_WRITE_USER", "writer")
    monkeypatch.setenv("CLICKHOUSE_WRITE_PASSWORD", "secret")

    environment = _write_server_params().env

    assert environment["CLICKHOUSE_USER"] == "writer"
    assert environment["CLICKHOUSE_ALLOW_WRITE_ACCESS"] == "true"


def test_schema_documents_separate_single_table_grants():
    schema = Path(__file__).parents[1].joinpath("clickhouse", "schema.sql").read_text()

    assert "GRANT SELECT ON agentic_cinema.access_log TO gatekeeper_reader" in schema
    assert "GRANT INSERT ON agentic_cinema.access_log TO gatekeeper_writer" in schema