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


def test_frequency_spike_is_flagged_as_unusual_activity():
    """A sharp burst in the last hour should stand out against the agent's
    slower longer-term pattern."""
    history = [
        {"resource_type": "story_bible", "resource_id": f"atlas-sc-{i:03d}", "resource_project": "project-atlas", "action": "write", "decision": "allow", "event_time": f"2026-09-01T{hour:02d}:00:00Z"}
        for hour, i in zip(range(0, 8), range(1, 9))
    ] + [
        {"resource_type": "story_bible", "resource_id": f"atlas-sc-burst-{i:03d}", "resource_project": "project-atlas", "action": "write", "decision": "allow", "event_time": "2026-09-01T10:00:00Z"}
        for i in range(1, 21)
    ]
    decision = evaluate_risk(
        agent_id="writer_agent",
        resource_type="story_bible",
        resource_id="atlas-sc-042",
        resource_project="project-atlas",
        action="write",
        history=history,
    )
    assert decision.outcome == "step_up"
    assert any(f.label == "Frequency deviation" for f in decision.factors)


def test_stale_activity_is_downweighted_against_current_risk():
    """Old behavior should not dominate a fresh request; stale history
    should add a recency penalty rather than looking established."""
    history = [{
        "resource_type": "story_bible",
        "resource_id": "atlas-sc-001",
        "resource_project": "project-atlas",
        "action": "write",
        "decision": "allow",
        "event_time": "2025-03-01T09:00:00Z",
    }]
    decision = evaluate_risk(
        agent_id="writer_agent",
        resource_type="story_bible",
        resource_id="atlas-sc-042",
        resource_project="project-atlas",
        action="write",
        history=history,
    )
    assert any(f.label == "Recency" for f in decision.factors)


def test_sequence_anomaly_detects_unusual_transition_chain():
    """A request that breaks the agent's recent sequence should be treated as
    a behavioral anomaly even if the resource type itself looks familiar."""
    history = [
        {"resource_type": "release_calendar", "resource_id": "atlas-release-001", "resource_project": "project-atlas", "action": "read", "decision": "allow", "event_time": "2026-09-01T08:00:00Z"},
        {"resource_type": "release_calendar", "resource_id": "atlas-release-002", "resource_project": "project-atlas", "action": "read", "decision": "allow", "event_time": "2026-09-01T08:05:00Z"},
        {"resource_type": "campaign", "resource_id": "atlas-campaign-001", "resource_project": "project-atlas", "action": "read", "decision": "allow", "event_time": "2026-09-01T08:10:00Z"},
        {"resource_type": "campaign", "resource_id": "atlas-campaign-001", "resource_project": "project-atlas", "action": "publish", "decision": "allow", "event_time": "2026-09-01T08:15:00Z"},
    ]
    sequence_signature = [
        {"sequence_signature": "release_calendar::read -> campaign::read -> campaign::publish", "occurrences": 12, "last_seen": "2026-09-01T08:15:00Z"},
    ]
    decision = evaluate_risk(
        agent_id="promoter_agent",
        resource_type="rights_contract",
        resource_id="atlas-dist-007",
        resource_project="project-atlas",
        action="publish",
        history=history,
        sequence_signature=sequence_signature,
    )
    assert any(f.label == "Sequence anomaly" for f in decision.factors)
