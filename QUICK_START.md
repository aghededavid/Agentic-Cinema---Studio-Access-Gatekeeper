# 🚀 ADK Runner Quick Start Guide

## What You Have

A complete, end-to-end ADK (Agentic Development Kit) implementation with:
- ✅ Multi-agent orchestration
- ✅ Tool execution
- ✅ Gatekeeper access control
- ✅ Session management
- ✅ Deterministic local demos with explicit development-mode mocks

## Get Started in 2 Minutes

### Step 1: Install Dependencies
```bash
cd c:\Users\David\OneDrive\Documentos\agentic_cinema\files
pip install -r requirements.txt
```

### Step 2: Run a Demo
```bash
# Local demos explicitly use mock IAM credentials.
set GATEKEEPER_IAM_MODE=development

# Run the Writer agent
python run_writer_agent_e2e.py

# Or try a specific agent with different access decision
python run_all_agents_e2e.py writer       # ALLOW
python run_all_agents_e2e.py renderer     # DENY
python run_all_agents_e2e.py dealmaker    # STEP_UP
python run_all_agents_e2e.py promoter     # ALLOW (baseline)

# Or run all agents
python run_all_agents_e2e.py all
```

Every deterministic simulation appends its decision to the local dashboard
simulation log. Start `python dashboard_server.py` and refresh the dashboard
at `http://127.0.0.1:8765` to see the simulated allow, deny, and step-up events.
The Dealmaker step-up appears in the Approval queue. To start a fresh local
demo, delete `mnt/user-data/outputs/agentic-cinema-gatekeeper/simulation_access_log.json`.

## What You're Seeing

Each run shows:
1. **Tool Call** — The agent decided to call a tool
2. **Gatekeeper Decision** — Access was allowed/denied/stepped-up
3. **Tool Response** — Either the real tool result or gatekeeper short-circuit
4. **Final Response** — The agent's concluding text

Example:
```
✓ Tool Call: revise_scene
  Args: {'scene_id': 'atlas-sc-042', ...}

✓ Response:
  {'status': 'written', 'scene_id': 'atlas-sc-042'}

✓ Final Response:
  Done! I've revised scene atlas-sc-042 with the new dialogue.
```

## The Four Agents

| Agent | Tool | Scenario | Decision |
|-------|------|----------|----------|
| **Writer** | Revise scenes | Routine action | ✅ ALLOW |
| **Renderer** | Generate concept art | Cross-project access | ❌ DENY |
| **Dealmaker** | Update contracts | First-ever write | ⏸️ STEP_UP |
| **Promoter** | Check release calendar | Baseline traffic | ✅ ALLOW |

## How It Works (Simple Version)

```
User: "Revise scene atlas-sc-042"
  ↓
Agent: "I'll call revise_scene tool"
  ↓
Gatekeeper: "Let me check... this looks routine. ALLOW."
  ↓
Tool: "Done! Scene revised."
  ↓
Agent: "Scene revised successfully."
```

## Key Files

- **`run_writer_agent_e2e.py`** — Single agent demo (start here)
- **`run_all_agents_e2e.py`** — Multi-agent demo (try all scenarios)
- **`ADK_RUNNER_SETUP.md`** — Architecture & flow details
- **`ADK_RUNNER_IMPLEMENTATION_SUMMARY.md`** — Full documentation

## Understanding the Architecture

### Components:

1. **InMemoryRunner** — Manages session state
2. **Agent** — Orchestrates tools
3. **ScriptedFakeLlm** — Provides deterministic responses (no API calls)
4. **check_access (callback)** — Gatekeeper runs BEFORE every tool
5. **Mocked ClickHouse** — Simulates database (no credentials needed)

### Decision Flow:

```
Tool Call
  ↓
Gatekeeper checks:
  • Has this agent done this before?
  • Is this resource type sensitive?
  • What's the risk score?
  ↓
Decision:
  ✅ ALLOW   → Let tool run, issue scoped credential
  ❌ DENY    → Block tool, log reason
  ⏸️ STEP_UP → Hold for human approval, log for review
```

## Next Steps

### For Testing:
- Try each agent scenario: `python run_all_agents_e2e.py all`
- Read the architecture: [ADK_RUNNER_SETUP.md](ADK_RUNNER_SETUP.md)
- Review implementation details: [ADK_RUNNER_IMPLEMENTATION_SUMMARY.md](ADK_RUNNER_IMPLEMENTATION_SUMMARY.md)

### For Production:
1. Replace `ScriptedFakeLlm` with real Gemini model
2. Set up real ClickHouse database (see CLICKHOUSE_SETUP.md)
3. Replace mocked patches with real function implementations
4. Wire with production user IDs and session tracking
5. Add monitoring and audit dashboards

### For Customization:
- Add new agents: Copy pattern from `agents/writer_agent.py`
- Add new tools: Just add function and pass to agent's `tools=[]`
- Modify scenarios: Edit the mock_activity in the demo scripts
- Adjust risk rules: Modify `gatekeeper/risk_engine.py`

## Troubleshooting

**Q: "No module named 'google'"**
```bash
pip install -r requirements.txt
```

**Q: How do I run a specific agent?**
```bash
python run_all_agents_e2e.py renderer
```

**Q: How do I create a new scenario?**
Edit `run_all_agents_e2e.py` and modify the `mock_activity` parameter or add a new agent section.

**Q: Can I use real Gemini API?**
Yes! Replace:
```python
fake_llm = ScriptedFakeLlm(...)  # Current
# with
model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash")  # Real model (in Agent init)
```
But you'll need Google Cloud credentials configured.

## Questions?

- **Architecture**: See `ADK_RUNNER_SETUP.md`
- **Full Details**: See `ADK_RUNNER_IMPLEMENTATION_SUMMARY.md`
- **Risk Engine**: See `gatekeeper/risk_engine.py`
- **Gatekeeper**: See `gatekeeper/check_access.py`

## Success Indicators ✅

You'll know it's working when you see:
- ✓ Tool calls being logged
- ✓ Gatekeeper decisions (allow/deny/step_up)
- ✓ Tool responses with status
- ✓ Agent's final text conclusion
- ✓ Turn summary showing successful execution
