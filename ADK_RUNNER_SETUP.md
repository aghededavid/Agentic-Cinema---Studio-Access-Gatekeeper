# ADK Runner End-to-End Setup Guide

## What Was Wired

A complete ADK (Agentic Development Kit) session with the **Writer Agent**, demonstrating:

1. **InMemoryRunner** — ADK's session manager
2. **Agent** — The Writer agent with tools and gatekeeper callback
3. **ScriptedFakeLlm** — Fake model that plays back predefined responses (no real Gemini API)
4. **Before-Tool Callback** — Gatekeeper access control wired in
5. **Tool Execution** — The `revise_scene` tool runs and returns a result

## How It Works

### The Setup

```python
# 1. Create a fake LLM with scripted responses
fake_llm = ScriptedFakeLlm(
    model="fake-model-for-testing",
    responses=[
        # Model decides to call revise_scene
        _function_call_response("revise_scene", {
            "scene_id": "atlas-sc-042",
            "revision_text": "INT. BRIDGE - NIGHT\nCaptain at helm, storm outside.",
        }),
        # Model concludes with final text
        _final_text_response("Done! I've revised scene atlas-sc-042..."),
    ],
)

# 2. Create the agent with gatekeeper wired in
writer_agent = Agent(
    name="writer_agent",
    model=fake_llm,                    # Use fake model (no real API)
    tools=[revise_scene],
    before_tool_callback=check_access, # Gatekeeper intercepts EVERY tool call
)

# 3. Create the runner
runner = InMemoryRunner(agent=agent, app_name="demo_app")

# 4. Run the turn
async for event in runner.run_async(
    user_id="writer-user-001",
    session_id="demo-session-001",
    new_message=types.Content(role="user", parts=[...]),
):
    # Process events
```

### The Flow

```
User Message
    ↓
InMemoryRunner.run_async()
    ↓
[MODEL TURN] ScriptedFakeLlm generates tool call
    ↓
[CALLBACK] check_access(before_tool_callback) intercepts the tool call
    ├─ Queries gatekeeper for risk scoring (mocked ClickHouse)
    ├─ Makes access decision (allow/deny/step_up)
    └─ If ALLOW: lets the real tool run
         OR If DENY/STEP_UP: returns short-circuit response
    ↓
Tool Result (real or gatekeeper-generated)
    ↓
[MODEL TURN] ScriptedFakeLlm receives result and generates final text
    ↓
Final Response (text output)
```

## Demo Results

The script `run_writer_agent_e2e.py` demonstrated:

```
✓ Tool Call: revise_scene
  Args: {'scene_id': 'atlas-sc-042', 'revision_text': '...'}

✓ Tool Response:
  {'status': 'written', 'scene_id': 'atlas-sc-042'}

✓ Final Response:
  Done! I've revised scene atlas-sc-042 with the new dialogue.
```

### What Happened:

1. **User sent message** → "Revise scene atlas-sc-042..."
2. **ADK Runner created session** → managed state
3. **Model turn 1** → ScriptedFakeLlm returned tool call
4. **Gatekeeper intercepted** → check_access() was called
5. **Mocked ClickHouse** → returned history (no real DB needed)
6. **Risk score evaluated** → decision = "allow"
7. **Tool executed** → revise_scene() ran and returned result
8. **Model turn 2** → ScriptedFakeLlm received tool result
9. **Model concluded** → final text response generated
10. **Session complete** → runner.run_async() finished

## Key Features Wired

| Component | Role | Status |
|-----------|------|--------|
| `InMemoryRunner` | Session management | ✓ Working |
| `Agent` | Tool orchestration | ✓ Working |
| `check_access` callback | Access control interception | ✓ Wired |
| `ScriptedFakeLlm` | Model substitute | ✓ Working |
| `revise_scene` tool | Business logic | ✓ Executed |
| Gatekeeper decision logging | Audit trail | ✓ Mocked |

## Running It Yourself

```bash
# Install dependencies
pip install -r requirements.txt

# Run the demo (no credentials needed)
python run_writer_agent_e2e.py
```

## Next Steps

To run with real infrastructure:

1. **Real ClickHouse**: Set up credentials in `.env` (see CLICKHOUSE_SETUP.md)
2. **Real Gemini API**: Replace `fake_llm` with the configured model name. The
    agents default to `GEMINI_MODEL=gemini-2.5-flash`; override that environment
    variable only with a model ID supported by the target Vertex AI region.
3. **Real Tools**: Implement actual tool bodies (stub versions exist)

## Agents Available for Testing

All follow the same pattern — any can be wired with InMemoryRunner:

- **Writer Agent** (`agents/writer_agent.py`) — Revises scenes
- **Renderer Agent** (`agents/renderer_agent.py`) — Generates concept art
- **Dealmaker Agent** (`agents/dealmaker_agent.py`) — Negotiates contracts
- **Promoter Agent** (`agents/promoter_agent.py`) — Manages release calendars

Each has its own gatekeeper scenario demonstrating different access decisions.
