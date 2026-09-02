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
arguments in that file, never from model-generated text. For the read side,
we intentionally push a meaningful aggregate into ClickHouse before Python
computes the decision: `query_behavioral_profile()` rolls recent access rows
into a per-resource-type/per-action summary (`requests`, `last_seen`,
`projects`) and the risk engine consumes that behavioral baseline instead of
a raw pile of audit rows. (`McpToolset` is still worth knowing about —
`google.adk.tools.mcp_tool.McpToolset` — if you want an agent to query
ClickHouse as part of its own reasoning elsewhere in the project, just not
for this enforcement path.)

<<<<<<< HEAD


=======
>>>>>>> 38875090a24de1cb84c17cb91af2ab927e1e2af3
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

## Development mode and production IAM

- **`gatekeeper/cloud_iam.py`** calls the IAM Credentials API in production
   and fails closed if configuration, credentials, or token issuance fails.
   For deterministic local demos only, set
   `GATEKEEPER_IAM_MODE=development`; this explicitly enables clearly marked
   mock tokens. Never use development mode in a deployed environment.
- **Each agent's real tool logic** (`revise_scene`, `generate_concept_art`,
   etc.) returns a canned dict rather than actually calling Vertex AI Search,
   Imagen 3, Document AI, or Gemini TTS. The gatekeeper decision is what this
   scaffold exists to demonstrate — wire in the real Gemini/Google Cloud calls
   once the governance layer is solid.
- **Each agent's real tool logic** (`revise_scene`, `generate_concept_art`,
  etc.) returns a canned dict rather than actually calling Vertex AI
  Search, Imagen 3, Document AI, or Gemini TTS. The gatekeeper decision is
  what this scaffold exists to demonstrate — wire in the real Gemini/Google
  Cloud calls once the governance layer is solid.
<<<<<<< HEAD
=======


>>>>>>> 38875090a24de1cb84c17cb91af2ab927e1e2af3
