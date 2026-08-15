# Agentic Cinema — Studio Access Gatekeeper

A continuous, context-aware access-control layer for a multi-agent film
studio. Built for the Agentic Cinema hackathon, ClickHouse partner track.

Four Gemini agents — **Writer**, **Renderer**, **Dealmaker**, **Promoter** —
each represent a different studio department with access to different
systems. Before any of their tool calls actually run, a shared gatekeeper
scores the request against that agent's real behavioral history (read from
ClickHouse via the official `mcp-clickhouse` MCP server), then allows it,
holds it for human approval, or blocks it outright — logging every decision
back to ClickHouse through that same MCP server.

## How enforcement actually works

The gatekeeper is wired in as ADK's `before_tool_callback` on all four
agents (`agents/*.py` → `gatekeeper/check_access.py`). ADK calls this
**before every tool call, every time** — it does not depend on an agent's
own reasoning choosing to "check permissions first." A governance layer
that only works when the model cooperates isn't much of a governance layer.

The gatekeeper's two ClickHouse connections use the raw `mcp` SDK directly
rather than ADK's `McpToolset`. That's deliberate: `McpToolset` hands a
tool to the *agent's own LLM reasoning* to call when it decides to. The
enforcement path shouldn't go through LLM tool-selection at all — every SQL
statement in `gatekeeper/clickhouse_mcp.py` is built from typed function
arguments in that file, never from model-generated text. (`McpToolset` is
still worth knowing about — `google.adk.tools.mcp_tool.McpToolset` — if you
want an agent to query ClickHouse as part of its own reasoning elsewhere in
the project, just not for this enforcement path.)

## Repo layout

```
gatekeeper/
  check_access.py      the before_tool_callback itself
  risk_engine.py        deterministic risk heuristic (no ML — see below)
  clickhouse_mcp.py     the two mcp-clickhouse connections (read + write)
  cloud_iam.py           STUB — see "What's stubbed" below
  scenario_config.py    agent->project map, sensitive types, tool->resource map
  models.py              shared types
agents/
  writer_agent.py, renderer_agent.py, dealmaker_agent.py, promoter_agent.py
clickhouse/
  schema.sql              table + the GRANT statements the two connections need
  seed_synthetic_history.py
tests/
  test_risk_engine.py     pure logic, no network — 6 tests, all passing
  test_check_access.py    mocked-ClickHouse integration test of the callback wiring — 3 tests, all passing
```

## Setup

1. `pip install -r requirements.txt`
2. Redeem your ClickHouse Cloud credits and spin up a service. Run
   `clickhouse/schema.sql` against it — it also contains the two `CREATE
   USER` / `GRANT` statements you need (see "Privilege split" below).
3. Copy `.env.example` to `.env` and fill in both sets of ClickHouse
   credentials.
4. Seed baseline history so the risk engine has something to compare
   against: `python -m clickhouse.seed_synthetic_history`
5. Run the tests: `pytest tests/` (9 tests, no network needed — they mock
   ClickHouse rather than hitting it)

## Privilege split: why two connections, not one

`mcp-clickhouse` has no table-level write scoping of its own — just one
global `CLICKHOUSE_ALLOW_WRITE_ACCESS` switch that enables writes for
whatever credentials it's given. So the actual privilege boundary between
"can read risk history" and "can write to the audit log" has to come from
ClickHouse's own user/GRANT system, not from MCP server config:

- **Read connection**: a ClickHouse user with `GRANT SELECT` on
  `access_log` only. `CLICKHOUSE_ALLOW_WRITE_ACCESS` unset.
- **Write connection**: a ClickHouse user with `GRANT INSERT` on
  `access_log` only — no `DROP`, `ALTER`, `CREATE`, no access to other
  tables. `CLICKHOUSE_ALLOW_WRITE_ACCESS=true`.

That way, if anything ever goes wrong on the write path (a bug, a bad
input), the blast radius is capped at "can insert malformed rows into one
table" — not "can do arbitrary DDL/DML against the whole database."

## Why no ML in the risk engine

Deliberate, not a shortcut: a heuristic you can explain in one sentence per
rule (see `risk_engine.py`'s docstrings) is far more reliable to demo live,
or on tape, than a model that might behave unpredictably on camera. Worth
stating this explicitly in the submission write-up rather than letting it
read as an oversight — judges tend to respect "chose boring and reliable
over impressive and flaky" when it's framed as a decision.

## The four scenarios this is built to demonstrate

| Agent | Scenario | Expected outcome |
|---|---|---|
| Writer | Revises a scene it edits routinely | **allow** |
| Renderer | Requests dailies from a different, unrelated project | **deny** |
| Dealmaker | Attempts its first-ever contract *write* (only ever read before) | **step_up** |
| Promoter | Routine release-calendar traffic | **allow** (baseline) |

## What's stubbed, and why

- **`gatekeeper/cloud_iam.py`** returns a fake token string. Real
  implementation needs actual GCP service accounts — one per
  `resource_type`, each with narrow IAM bindings — which don't exist until
  you provision them. Once they do, wire in the IAM Credentials API's
  `generateAccessToken`, called via `google.auth.impersonated_credentials`
  or a direct REST call. This is real infrastructure this scaffold can't
  fake for you.
- **Each agent's real tool logic** (`revise_scene`, `generate_concept_art`,
  etc.) returns a canned dict rather than actually calling Vertex AI
  Search, Imagen 3, Document AI, or Gemini TTS. The gatekeeper decision is
  what this scaffold exists to demonstrate — wire in the real Gemini/Google
  Cloud calls once the governance layer is solid.

## Things to verify before you build further

I flagged these honestly rather than guess past them:

- **`mcp-clickhouse`'s exact run command.** `clickhouse_mcp.py` assumes
  `uvx mcp-clickhouse`. Confirm the actual install/run instructions in the
  server's own README and adjust `StdioServerParameters(command=...,
  args=...)` in both `_read_server_params()` and `_write_server_params()`
  if it's different.
- **The Gemini model id.** Every agent hardcodes `GEMINI_MODEL =
  "gemini-3.1-flash"` as a placeholder — confirm the current recommended
  model string in your Agent Builder / Gemini Enterprise console.
- **ClickHouse Cloud's exact RBAC syntax.** The GRANT statements in
  `clickhouse/schema.sql` are standard ClickHouse RBAC; Cloud-specific
  details may differ slightly — check against current docs before running
  them.

## What's verified, not guessed

Everything in `gatekeeper/` and `agents/` was checked against the actually
installed `google-adk==2.6.3` package source (not just written from
memory) — the `Agent`/`before_tool_callback` signature, the
`tool_context.agent_name` accessor, and the raw `mcp` SDK's
`StdioServerParameters` / `ClientSession.call_tool` shapes were all
confirmed by inspecting the installed packages directly. All four agents
construct successfully and all 9 tests pass.
