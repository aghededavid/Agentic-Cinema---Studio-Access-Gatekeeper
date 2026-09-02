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
from threading import Lock
from typing import Any

from .clickhouse_mcp import query_behavioral_profile, query_sequence_signature, write_access_log
from .cloud_iam import issue_scoped_credential
from .risk_engine import evaluate_risk
from .scenario_config import AGENT_HOME_PROJECT, TOOL_RESOURCE_MAP

_PENDING_APPROVALS: dict[str, dict[str, Any]] = {}
_APPROVAL_LOCK = Lock()


def _bind_validated_tool_args(tool_name: str, args: dict, *, agent_id: str) -> tuple[dict, str, str]:
    mapping = TOOL_RESOURCE_MAP.get(tool_name)
    if mapping is None:
        return args, "unknown", AGENT_HOME_PROJECT.get(agent_id, "unknown")

    validated = dict(args)
    resource_id = validated.get(mapping["resource_id_arg"], "unknown")
    resource_project = (
        validated.get(mapping["resource_project_arg"])
        if mapping["resource_project_arg"] and mapping["resource_project_arg"] in validated
        else AGENT_HOME_PROJECT.get(agent_id, "unknown")
    )

    if mapping["resource_id_arg"]:
        validated[mapping["resource_id_arg"]] = resource_id
    if mapping["resource_project_arg"]:
        validated[mapping["resource_project_arg"]] = resource_project

    # The actual tool may read a different project field than the governance
    # mapping uses. Normalize all project aliases to the same canonical value so
    # the decision and the real execution are bound to one argument set.
    if "project_id" in validated or mapping["resource_project_arg"] == "project_id":
        validated["project_id"] = resource_project
    if "reference_dailies_project" in validated or mapping["resource_project_arg"] == "reference_dailies_project":
        validated["reference_dailies_project"] = resource_project

    args.clear()
    args.update(validated)
    return args, resource_id, resource_project


def create_pending_approval(request_id: str, *, agent_id: str, action: str, tool_name: str, args: dict, decision: dict) -> dict:
    with _APPROVAL_LOCK:
        _PENDING_APPROVALS[request_id] = {
            "request_id": request_id,
            "agent_id": agent_id,
            "action": action,
            "tool_name": tool_name,
            "args": args,
            "decision": decision,
            "status": "pending",
            "approved": False,
            "created_at": str(uuid.uuid4()),
        }
    return _PENDING_APPROVALS[request_id]


def approve_pending_request(request_id: str) -> dict:
    with _APPROVAL_LOCK:
        approval = _PENDING_APPROVALS.get(request_id)
        if approval is None:
            return {"status": "not_found", "request_id": request_id}
        approval["status"] = "approved"
        approval["approved"] = True
        return {"status": "approved", "request_id": request_id, "agent_id": approval["agent_id"], "tool_name": approval["tool_name"]}


def deny_pending_request(request_id: str) -> dict:
    with _APPROVAL_LOCK:
        approval = _PENDING_APPROVALS.get(request_id)
        if approval is None:
            return {"status": "not_found", "request_id": request_id}
        approval["status"] = "denied"
        approval["approved"] = False
        return {"status": "denied", "request_id": request_id, "agent_id": approval["agent_id"], "tool_name": approval["tool_name"]}


async def check_access(tool, args: dict, tool_context) -> dict | None:
    approval_request_id = args.get("_approval_request_id")
    if approval_request_id:
        with _APPROVAL_LOCK:
            approval = _PENDING_APPROVALS.get(approval_request_id)
        if approval is not None and approval.get("status") == "approved":
            approval_args = dict(approval.get("args", {}))
            args.clear()
            args.update(approval_args)
            approval_entry = approval["decision"]
            resource_type = approval_entry.get("resource_type", "unknown")
            resource_project = approval_entry.get("resource_project", "unknown")
            await write_access_log(
                agent_id=approval["agent_id"],
                agent_project=AGENT_HOME_PROJECT.get(approval["agent_id"], "unknown"),
                resource_type=resource_type,
                resource_id=approval_args.get("contract_id", approval_args.get("scene_id", "unknown")),
                resource_project=resource_project,
                action=approval["action"],
                decision="allow",
                risk_score=float(approval_entry.get("risk_score", 0.0)),
                reasons=[str(r) for r in approval_entry.get("reasons", [])],
                request_id=approval_request_id,
                decision_source="human",
                execution_status="approved_then_executed",
            )
            issue_scoped_credential(
                agent_id=approval["agent_id"],
                resource_type=resource_type,
                resource_project=resource_project,
            )
            return None
        if approval is not None and approval.get("status") == "denied":
            return {"status": "denied", "request_id": approval_request_id, "approval_required": True, "message": "This request was denied by a human reviewer."}

    mapping = TOOL_RESOURCE_MAP.get(tool.name)
    if mapping is None:
        return None

    agent_id = tool_context.agent_name
    resource_type = mapping["resource_type"]
    action = mapping["action"]
    args, resource_id, resource_project = _bind_validated_tool_args(tool.name, args, agent_id=agent_id)

    request_id = str(uuid.uuid4())
    behavior_profile = await query_behavioral_profile(agent_id)
    sequence_signature = await query_sequence_signature(agent_id)
    decision = evaluate_risk(
        agent_id=agent_id,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_project=resource_project,
        action=action,
        history=behavior_profile,
        sequence_signature=sequence_signature,
    )

    decision_source = "policy"
    if decision.outcome == "allow" and any(
        h.get("resource_type") == resource_type and h.get("resource_project") == resource_project
        for h in behavior_profile
    ):
        decision_source = "behavior"
    if decision.outcome == "step_up":
        decision_source = "human" if any(f.label == "First-time tool" for f in decision.factors) else "policy"

    execution_status = "executed" if decision.outcome == "allow" else "not_executed"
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
        decision_source=decision_source,
        execution_status=execution_status,
    )

    if decision.outcome == "allow":
        issue_scoped_credential(
            agent_id=agent_id,
            resource_type=resource_type,
            resource_project=resource_project,
        )
        return None

    if decision.outcome == "step_up":
        pending = create_pending_approval(
            request_id,
            agent_id=agent_id,
            action=action,
            tool_name=tool.name,
            args=dict(args),
            decision={
                "status": decision.outcome,
                "risk_score": decision.risk_score,
                "reasons": decision.reasons,
                "risk_factors": [factor.__dict__ for factor in decision.factors],
                "resource_type": resource_type,
                "resource_project": resource_project,
            },
        )
        return {
            "status": "step_up",
            "approval_required": True,
            "risk_score": decision.risk_score,
            "reasons": decision.reasons,
            "risk_factors": [factor.__dict__ for factor in decision.factors],
            "request_id": request_id,
            "message": "Approval required before this operation can continue.",
            "approval_url": f"/approval/{request_id}",
            "approval_payload": pending,
        }

    return {
        "status": decision.outcome,
        "risk_score": decision.risk_score,
        "reasons": decision.reasons,
        "risk_factors": [factor.__dict__ for factor in decision.factors],
        "request_id": request_id,
    }
