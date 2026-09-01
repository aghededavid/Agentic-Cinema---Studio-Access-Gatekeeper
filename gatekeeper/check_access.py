"""The gatekeeper's core enforcement point.

Wired as `before_tool_callback` on all four media agents (see agents/*.py).
ADK calls this before every single tool call those agents make — it does
not depend on the agent's own reasoning deciding to "check permissions
first." Returning a dict here short-circuits the real tool call, with that
dict handed back as if it were the tool's own result. Returning None lets
the real tool proceed normally.

`tool` / `tool_context` are intentionally left loosely typed (they're
google.adk.tools.base_tool.BaseTool and .tool_context.ToolContext) so this
module stays easy to unit test without spinning up real ADK objects — see
tests/test_risk_engine.py, which exercises the logic underneath this
without touching ADK at all.
"""
import uuid

from .clickhouse_mcp import query_recent_activity, write_access_log
from .cloud_iam import issue_scoped_credential
from .risk_engine import evaluate_risk
from .scenario_config import AGENT_HOME_PROJECT, TOOL_RESOURCE_MAP


async def check_access(tool, args: dict, tool_context) -> dict | None:
    mapping = TOOL_RESOURCE_MAP.get(tool.name)
    if mapping is None:
        # Not a governed tool (no resource impact) — let it through as-is.
        return None

    agent_id = tool_context.agent_name
    resource_type = mapping["resource_type"]
    action = mapping["action"]
    resource_id = args.get(mapping["resource_id_arg"], "unknown")
    resource_project = (
        args.get(mapping["resource_project_arg"])
        if mapping["resource_project_arg"]
        else AGENT_HOME_PROJECT.get(agent_id, "unknown")
    )

    request_id = str(uuid.uuid4())
    history = await query_recent_activity(agent_id)
    decision = evaluate_risk(
        agent_id=agent_id,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_project=resource_project,
        action=action,
        history=history,
    )

    if decision.outcome == "allow":
        issue_scoped_credential(
            agent_id=agent_id,
            resource_type=resource_type,
            resource_project=resource_project,
        )

    await write_access_log(
        agent_id=agent_id,
        agent_project=AGENT_HOME_PROJECT.get(agent_id, "unknown"),
        resource_type=resource_type,
        resource_id=resource_id,
        resource_project=resource_project,
        action=action,
        decision=decision.outcome,
        risk_score=decision.risk_score,
        reasons=[f"+{factor.points:02d} {factor.label}: {factor.evidence}" for factor in decision.factors],
        request_id=request_id,
    )

    if decision.outcome == "allow":
        return None

    return {
        "status": decision.outcome,
        "risk_score": decision.risk_score,
        "reasons": decision.reasons,
        "risk_factors": [factor.__dict__ for factor in decision.factors],
        "request_id": request_id,
    }
