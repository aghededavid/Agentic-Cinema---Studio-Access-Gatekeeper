"""Deterministic risk heuristic for the gatekeeper.

Deliberately not ML-based. A heuristic you can explain in one sentence per
rule is far more reliable to demo live (or on tape) than a model that might
behave unpredictably on camera — see the README for the fuller reasoning.
Swap this out for something learned later if you want to; the interface
(history in, AccessDecision out) doesn't change.
"""
from .models import AccessDecision
from .scenario_config import AGENT_HOME_PROJECT, SENSITIVE_RESOURCE_TYPES


def evaluate_risk(
    agent_id: str,
    resource_type: str,
    resource_id: str,
    resource_project: str,
    action: str,
    history: list[dict],
) -> AccessDecision:
    """Scores one access request against an agent's own recent history.

    `history` is the list of past access_log rows for this agent, as
    returned by gatekeeper.clickhouse_mcp.query_recent_activity — each row
    is expected to have at least resource_type, resource_project, and
    action keys.
    """
    home_project = AGENT_HOME_PROJECT.get(agent_id)
    cross_project = home_project is not None and resource_project != home_project

    seen_resource_type = any(
        h["resource_type"] == resource_type and h["resource_project"] == resource_project
        for h in history
    )
    seen_action_on_type = any(
        h["resource_type"] == resource_type and h["action"] == action
        for h in history
    )

    # Hard block: this agent has never touched this resource type in this
    # project, the project isn't its home project, and the resource type is
    # sensitive enough that "first time" + "wrong project" isn't worth a
    # human review round-trip — it's just denied.
    if cross_project and resource_type in SENSITIVE_RESOURCE_TYPES and not seen_resource_type:
        return AccessDecision(
            outcome="deny",
            risk_score=0.95,
            reasons=[
                f"{agent_id} has no history touching '{resource_type}' in "
                f"project '{resource_project}' (home project: '{home_project}')",
                f"'{resource_type}' is treated as a sensitive resource type",
            ],
        )

    # Step-up: the agent knows this resource type in this project, but has
    # never performed this specific action on it before (e.g. first-ever
    # write where only reads have happened previously). Plausibly
    # legitimate, but a genuine behavior change — hold for human approval
    # rather than silently allow or reflexively block.
    if seen_resource_type and not seen_action_on_type:
        return AccessDecision(
            outcome="step_up",
            risk_score=0.6,
            reasons=[
                f"{agent_id} has never performed action '{action}' on "
                f"resource type '{resource_type}' before"
            ],
        )

    # Step-up: novel resource/project combination, but not flagged as an
    # automatic hard block above (either not cross-project, or not a
    # sensitive resource type).
    if cross_project or not seen_resource_type:
        return AccessDecision(
            outcome="step_up",
            risk_score=0.5,
            reasons=["first time seeing this resource/project combination for this agent"],
        )

    # Established pattern: same project, same resource type, same action
    # this agent has performed before.
    return AccessDecision(
        outcome="allow",
        risk_score=0.05,
        reasons=[
            f"{agent_id} has an established pattern of '{action}' on "
            f"'{resource_type}' in '{resource_project}'"
        ],
    )
