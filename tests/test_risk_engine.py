"""Unit tests for the deterministic risk engine.

No network, no ClickHouse, no GCP required — this exercises the logic
underneath gatekeeper/check_access.py directly. Run with:

    pytest tests/test_risk_engine.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gatekeeper.risk_engine import evaluate_risk


def test_writer_familiar_write_is_allowed():
    """The clean-allow scenario: routine revision to a resource the agent
    edits constantly."""
    history = [
        {"resource_type": "story_bible", "resource_id": "atlas-sc-001", "resource_project": "project-atlas", "action": "write", "decision": "allow"},
        {"resource_type": "story_bible", "resource_id": "atlas-sc-002", "resource_project": "project-atlas", "action": "write", "decision": "allow"},
    ]
    decision = evaluate_risk(
        agent_id="writer_agent",
        resource_type="story_bible",
        resource_id="atlas-sc-042",
        resource_project="project-atlas",
        action="write",
        history=history,
    )
    assert decision.outcome == "allow"


def test_renderer_cross_project_dailies_is_denied():
    """The hard-block scenario: dailies from a different, unrelated film."""
    history = [
        {"resource_type": "dailies_bucket", "resource_id": "atlas-dailies-001", "resource_project": "project-atlas", "action": "read", "decision": "allow"},
    ]
    decision = evaluate_risk(
        agent_id="renderer_agent",
        resource_type="dailies_bucket",
        resource_id="nightfall-dailies-017",
        resource_project="project-nightfall",
        action="read",
        history=history,
    )
    assert decision.outcome == "deny"


def test_dealmaker_first_write_is_step_up():
    """The step-up scenario: first-ever write where only reads seen before."""
    history = [
        {"resource_type": "rights_contract", "resource_id": "atlas-dist-001", "resource_project": "project-atlas", "action": "read", "decision": "allow"},
        {"resource_type": "rights_contract", "resource_id": "atlas-dist-002", "resource_project": "project-atlas", "action": "read", "decision": "allow"},
    ]
    decision = evaluate_risk(
        agent_id="dealmaker_agent",
        resource_type="rights_contract",
        resource_id="atlas-dist-001",
        resource_project="project-atlas",
        action="write",
        history=history,
    )
    assert decision.outcome == "step_up"


def test_promoter_familiar_read_is_allowed():
    """Baseline traffic: routine, in-scope read."""
    history = [
        {"resource_type": "release_calendar", "resource_id": "atlas-release-001", "resource_project": "project-atlas", "action": "read", "decision": "allow"},
    ]
    decision = evaluate_risk(
        agent_id="promoter_agent",
        resource_type="release_calendar",
        resource_id="atlas-release-009",
        resource_project="project-atlas",
        action="read",
        history=history,
    )
    assert decision.outcome == "allow"


def test_first_ever_request_for_agent_is_step_up_not_auto_allow():
    """A brand-new agent with zero history shouldn't be auto-trusted just
    because the resource is in its home project."""
    decision = evaluate_risk(
        agent_id="writer_agent",
        resource_type="story_bible",
        resource_id="atlas-sc-001",
        resource_project="project-atlas",
        action="write",
        history=[],
    )
    assert decision.outcome == "step_up"


def test_same_project_novel_resource_type_is_step_up_not_denied():
    """Cross-project + sensitive triggers a hard block, but a same-project
    novel resource type should only ever step up, never auto-deny."""
    decision = evaluate_risk(
        agent_id="writer_agent",
        resource_type="release_calendar",
        resource_id="atlas-release-001",
        resource_project="project-atlas",
        action="read",
        history=[],
    )
    assert decision.outcome == "step_up"
