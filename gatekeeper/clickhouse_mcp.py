"""The gatekeeper's two connections to ClickHouse, both via the official
`mcp-clickhouse` MCP server (the required partner integration for this
track), but with different privileges:

- The READ connection queries an agent's recent history for risk scoring.
  Its ClickHouse user should only ever have SELECT on the relevant tables.
- The WRITE connection logs every decision to `access_log`. Its ClickHouse
  user should only ever have INSERT on that one table.

Important: `mcp-clickhouse` has no table-level write scoping of its own —
just a global CLICKHOUSE_ALLOW_WRITE_ACCESS switch. The privilege boundary
between "can read risk history" and "can write to the audit log" has to
come from ClickHouse's own user/GRANT system, not from MCP server config.
See README for the GRANT statements this assumes.

This talks to mcp-clickhouse with the raw `mcp` SDK directly, rather than
through ADK's McpToolset. That's deliberate: McpToolset hands a tool to the
*agent's own LLM reasoning* to call when it decides to. The gatekeeper's
ClickHouse access should not go through LLM tool-selection at all — every
SQL statement here is built from typed function arguments in this file,
never from model-generated text. (google.adk.tools.mcp_tool.McpToolset is
still there and worth knowing about if you want an agent to query
ClickHouse directly as part of its own reasoning elsewhere in the project —
just not for this enforcement path.)
"""
import json
import os
import shutil
import sys
from datetime import datetime

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _escape(value: str) -> str:
    """Minimal SQL string escaping for values built into run_query calls.

    This is NOT a substitute for real parameterized queries — mcp-clickhouse's
    run_query tool takes a raw SQL string, so the only safety net here is
    that every value passing through this file is code-constructed from
    typed arguments, never free text from an LLM. For anything beyond
    hackathon scope, look at clickhouse-connect's parameter binding instead
    of hand-rolled escaping like this.
    """
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _read_server_params() -> StdioServerParameters:
    # Verified against official ClickHouse/mcp-clickhouse repo README:
    # The correct invocation is `uv run --with mcp-clickhouse mcp-clickhouse`
    # (not `uvx mcp-clickhouse` as initially assumed).
    return StdioServerParameters(
        command=_uv_command(),
        args=["run", "--with", "mcp-clickhouse", "mcp-clickhouse"],
        env=_server_env(
            CLICKHOUSE_HOST=os.environ["CLICKHOUSE_READ_HOST"],
            CLICKHOUSE_USER=os.environ["CLICKHOUSE_READ_USER"],
            CLICKHOUSE_PASSWORD=os.environ["CLICKHOUSE_READ_PASSWORD"],
            CLICKHOUSE_DATABASE=os.environ.get("CLICKHOUSE_DATABASE", "agentic_cinema"),
            CLICKHOUSE_PORT=os.environ.get("CLICKHOUSE_PORT", "8443"),
            CLICKHOUSE_SECURE=os.environ.get("CLICKHOUSE_SECURE", "true"),
            # CLICKHOUSE_ALLOW_WRITE_ACCESS intentionally omitted: defaults
            # to read-only. The real boundary is the READ user's GRANTs.
        ),
    )


def _write_server_params() -> StdioServerParameters:
    # Same verified command as _read_server_params: `uv run --with mcp-clickhouse mcp-clickhouse`
    return StdioServerParameters(
        command=_uv_command(),
        args=["run", "--with", "mcp-clickhouse", "mcp-clickhouse"],
        env=_server_env(
            CLICKHOUSE_HOST=os.environ["CLICKHOUSE_WRITE_HOST"],
            CLICKHOUSE_USER=os.environ["CLICKHOUSE_WRITE_USER"],
            CLICKHOUSE_PASSWORD=os.environ["CLICKHOUSE_WRITE_PASSWORD"],
            CLICKHOUSE_DATABASE=os.environ.get("CLICKHOUSE_DATABASE", "agentic_cinema"),
            CLICKHOUSE_PORT=os.environ.get("CLICKHOUSE_PORT", "8443"),
            CLICKHOUSE_SECURE=os.environ.get("CLICKHOUSE_SECURE", "true"),
            CLICKHOUSE_ALLOW_WRITE_ACCESS="true",
        ),
    )


def _server_env(**overrides: str) -> dict[str, str]:
    """Preserve the host environment needed to launch uv and its runtime."""
    environment = os.environ.copy()
    environment.update(overrides)
    return environment


def _uv_command() -> str:
    """Find uv even when the active virtual environment is not on PATH."""
    resolved = shutil.which("uv")
    if resolved:
        return resolved

    executable_name = "uv.exe" if os.name == "nt" else "uv"
    sibling = os.path.join(os.path.dirname(sys.executable), executable_name)
    if os.path.isfile(sibling):
        return sibling

    return "uv"


async def _run_query(
    server_params: StdioServerParameters,
    sql: str,
) -> list[dict]:
    """Open a fresh MCP session, run one query, and return rows."""

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            result = await session.call_tool(
                "run_query",
                {"query": sql},
            )

            if result.isError:
                text = (
                    result.content[0].text
                    if result.content
                    else "unknown error"
                )
                raise RuntimeError(
                    f"mcp-clickhouse run_query failed: {text}"
                )

            if result.structuredContent is not None:
                data = result.structuredContent

                # mcp-clickhouse may return structured data wrapped
                # in a result/data field rather than directly as rows.
                if isinstance(data, list):
                    return data

                if isinstance(data, dict):
                    for key in ("result", "data", "rows"):
                        value = data.get(key)
                        if isinstance(value, list):
                            return value

            text = result.content[0].text if result.content else "[]"
            data = json.loads(text)

            if isinstance(data, list):
                return data

            if isinstance(data, dict):
                for key in ("result", "data", "rows"):
                    value = data.get(key)
                    if isinstance(value, list):
                        return value

            raise RuntimeError(
                f"Unexpected mcp-clickhouse response shape: "
                f"{type(data).__name__}"
            )


async def query_recent_activity(agent_id: str, days: int = 30) -> list[dict]:
    """Read path. Always goes through the read-scoped connection.

    Raises on failure rather than returning an empty history — if
    ClickHouse is unreachable, the gatekeeper can't verify anything, and a
    governance layer that fails open when it can't check isn't much of a
    governance layer. Handle/retry at the call site if you want different
    behavior for a live demo.
    """
    sql = (
        "SELECT request_id, agent_id, agent_project, resource_type, "
        "resource_id, resource_project, action, decision, risk_score, "
        "risk_reasons, event_time "
        "FROM access_log "
        f"WHERE agent_id = '{_escape(agent_id)}' "
        f"AND event_time >= now() - INTERVAL {int(days)} DAY "
        "ORDER BY event_time DESC"
    )
    rows = await _run_query(_read_server_params(), sql)

    columns = [
        "request_id",
        "agent_id",
        "agent_project",
        "resource_type",
        "resource_id",
        "resource_project",
        "action",
        "decision",
        "risk_score",
        "risk_reasons",
        "event_time",
    ]

    return [
        row if isinstance(row, dict) else dict(zip(columns, row))
        for row in rows
    ]
    
async def write_access_log_batch(rows: list[dict]) -> None:
    """Insert many rows in one SQL statement to avoid repeated MCP startup.

    Each row should match the shape accepted by write_access_log(): keys for the
    standard access_log fields plus an optional `event_time` datetime/string.
    """
    if not rows:
        return

    has_event_time = any(row.get("event_time") is not None for row in rows)
    if has_event_time and any(row.get("event_time") is None for row in rows):
        raise ValueError(
            "A batch cannot mix rows with and without event_time; use one mode per batch."
        )

    base_columns = [
        "agent_id", "agent_project", "resource_type", "resource_id",
        "resource_project", "action", "decision", "risk_score",
        "risk_reasons", "request_id",
    ]
    columns = base_columns + ["event_time"] if has_event_time else base_columns

    row_sql_values: list[str] = []
    for row in rows:
        reasons = row.get("risk_reasons", [])
        reasons_sql = "[" + ",".join(f"'{_escape(str(r))}'" for r in reasons) + "]"

        values = [
            f"'{_escape(str(row['agent_id']))}'",
            f"'{_escape(str(row['agent_project']))}'",
            f"'{_escape(str(row['resource_type']))}'",
            f"'{_escape(str(row['resource_id']))}'",
            f"'{_escape(str(row['resource_project']))}'",
            f"'{_escape(str(row['action']))}'",
            f"'{_escape(str(row['decision']))}'",
            str(float(row["risk_score"])),
            reasons_sql,
            f"'{_escape(str(row['request_id']))}'",
        ]

        if has_event_time:
            event_time = row["event_time"]
            if isinstance(event_time, datetime):
                event_time_sql = event_time.strftime("%Y-%m-%d %H:%M:%S")
            else:
                event_time_sql = str(event_time)
            values.append(f"'{_escape(event_time_sql)}'")

        row_sql_values.append(f"({', '.join(values)})")

    sql = (
        f"INSERT INTO access_log ({', '.join(columns)}) VALUES "
        f"{', '.join(row_sql_values)}"
    )
    await _run_query(_write_server_params(), sql)


async def write_access_log(
    agent_id: str,
    agent_project: str,
    resource_type: str,
    resource_id: str,
    resource_project: str,
    action: str,
    decision: str,
    risk_score: float,
    reasons: list[str],
    request_id: str,
    event_time: datetime | None = None,
) -> None:
    """Write path. Always goes through the write-scoped connection.

    `event_time` is optional and only meant for the synthetic history
    seeder to backdate rows — real gatekeeper calls should leave it unset
    and let ClickHouse's DEFAULT now64(3) handle it.
    """
    await write_access_log_batch([
        {
            "agent_id": agent_id,
            "agent_project": agent_project,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "resource_project": resource_project,
            "action": action,
            "decision": decision,
            "risk_score": risk_score,
            "risk_reasons": reasons,
            "request_id": request_id,
            "event_time": event_time,
        }
    ])
