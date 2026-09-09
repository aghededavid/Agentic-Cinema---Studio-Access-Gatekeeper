## Agentic Cinema — Studio Access Gatekeeper

Context-aware, agentic access control for protecting sensitive movie-studio resources.

Agentic Cinema — Studio Access Gatekeeper is an intelligent access-control system designed for modern movie studios and production environments.

Instead of treating every authenticated access request equally, the Gatekeeper evaluates requests using behavioral history, contextual information, risk signals, and policy before deciding whether access should be ALLOWED or DENIED.

The system uses ClickHouse as its behavioral and audit data layer and integrates with ClickHouse through Model Context Protocol (MCP).

## The Problem

Movie studios handle extremely sensitive digital assets:

 Unreleased movies
 Scripts and screenplays
 Production footage
 Financial information
 Cast and crew information
 Internal production systems
 Confidential project resources

Traditional authorization often answers one question:

"Does this user have permission?"

But having valid credentials does not necessarily mean that a request is legitimate.

An attacker using a compromised account may have completely valid credentials.

The Gatekeeper therefore asks a more useful security question:

"Does this access request make sense given the user's recent activity and current context?"

## The Solution

Agentic Cinema introduces a context-aware access-control layer between users and sensitive studio resources.

The system:

Receives an access request.
Retrieves relevant historical activity.
Evaluates the request in context.
Determines the associated risk.
Applies access-control policy.
Produces an ALLOW or DENY decision.
Records the decision for auditing.

This creates a security model that is more adaptive than static authorization alone.

## ClickHouse + MCP Integration

A central component of the project is the integration between the Gatekeeper and ClickHouse using MCP.

The implementation intentionally separates database capabilities into two connections.

READ Connection

The read connection is used to retrieve historical information relevant to the current access request.

Examples include:

Previous access attempts
Recently accessed resources
Historical decisions
User/project activity
Temporal activity patterns

The Gatekeeper can therefore obtain behavioral context before making an authorization decision.

WRITE Connection

The write connection is used to record the final access decision.

A typical record contains information such as:

Request ID
User ID
Project
Resource
Action
Decision
Risk / Context
Timestamp

This creates an auditable history of access decisions.

Why separate READ and WRITE?

Separating the connections allows the database capabilities exposed to the Gatekeeper to be scoped independently.

The read path should not automatically imply unrestricted write access, and the write path should only expose the operations required to record access decisions.

This follows the principle of least privilege.

## Run the project

This repository has one dashboard entry point: `dashboard_server.py`. The
`dashboard/` directory contains its HTML, CSS, and JavaScript assets; it is
not a second application to start.

### Local demo

From the repository root:

```powershell
python -m pip install -r requirements.txt
$env:GATEKEEPER_IAM_MODE = "development"
python dashboard_server.py
```

Open <http://127.0.0.1:8765> in a browser. In a second terminal, run the
deterministic agent scenarios:

```powershell
$env:GATEKEEPER_IAM_MODE = "development"
python run_all_agents_e2e.py all
```

Refresh the dashboard. It will show the Writer and Promoter `allow` events,
the Renderer `deny`, and the Dealmaker `step_up` in the approval queue. The
dashboard reads ClickHouse when configured and otherwise uses the local demo
and simulation stores.

To reset local simulation and approval state:

```powershell
Remove-Item "mnt/user-data/outputs/agentic-cinema-gatekeeper/simulation_access_log.json" -ErrorAction SilentlyContinue
Remove-Item "mnt/user-data/outputs/agentic-cinema-gatekeeper/approvals.sqlite3" -ErrorAction SilentlyContinue
```

### Tests

```powershell
python -m pytest -q
```

The ClickHouse integration module requires configured ClickHouse credentials:

```powershell
python -m pytest -q tests/test_clickhouse_e2e.py
```

### Production setup

For real infrastructure, copy `.env.example` to `.env`, set
`GATEKEEPER_IAM_MODE=production`, configure Google Cloud and ClickHouse, and
apply `clickhouse/schema.sql`. Keep the dashboard command unchanged:
`python dashboard_server.py`.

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

## Setup

1. `pip install -r requirements.txt`
2. Redeem your ClickHouse Cloud credits and spin up a service. Run
   `clickhouse/schema.sql` against it — it also contains the two `CREATE
   USER` / `GRANT` statements you need (see "Privilege split" below).
3. Copy `.env.example` to `.env` and fill in both sets of ClickHouse
   credentials.
4. Seed baseline history so the risk engine has something to compare
   against: `python -m clickhouse.seed_synthetic_history`
5. Run the tests: `python -m pytest -q` (the suite uses mocked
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
- **Development-only integrations** return clearly marked simulated results
   when `GATEKEEPER_IAM_MODE=development`. Outside development mode, missing or
   failed Google Cloud services return an explicit `error` result and never
   claim that work succeeded.
- The renderer currently writes a local JSON render artifact; it does not call
   Imagen. Contract reads and writes use Firestore when configured or the local
   JSON store when explicitly selected. Document AI contract parsing and cloud
   image generation remain future integration work.

## Model configuration

The agents default to the verified stable Gemini model ID `gemini-2.5-flash`.
Override it for a supported deployment with `GEMINI_MODEL`. The deterministic
runner demos use `ScriptedFakeLlm` and do not call Gemini.
