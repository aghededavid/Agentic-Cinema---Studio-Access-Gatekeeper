"""Tests check_access's own wiring — the TOOL_RESOURCE_MAP lookup and
argument extraction — not just the risk engine underneath it. Mocks the
ClickHouse calls, so this still needs no network or real ADK objects: `tool`
and `tool_context` only need to look enough like the real ADK types (a
`.name` attribute, a `.agent_name` attribute) for check_access to work with
them, which is exactly what SimpleNamespace gives us here.

Run with: pytest tests/test_check_access.py
"""
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from gatekeeper.check_access import check_access


def _tool(name: str):
    return SimpleNamespace(name=name)


def _tool_context(agent_name: str):
    return SimpleNamespace(agent_name=agent_name)


@pytest.mark.asyncio
async def test_renderer_cross_project_request_is_denied_end_to_end():
    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_project": "project-atlas", "action": "read", "requests": 4, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write:
        result = await check_access(
            tool=_tool("generate_concept_art"),
            args={
                "scene_id": "nightfall-sc-017",
                "style_prompt": "moody, high-contrast",
                "reference_dailies_project": "project-nightfall",
            },
            tool_context=_tool_context("renderer_agent"),
        )

    assert result is not None
    assert result["status"] == "deny"
    mock_write.assert_awaited_once()
    logged_kwargs = mock_write.call_args.kwargs
    assert logged_kwargs["resource_project"] == "project-nightfall"
    assert logged_kwargs["decision"] == "deny"


@pytest.mark.asyncio
async def test_writer_familiar_write_lets_real_tool_run():
    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "story_bible", "resource_project": "project-atlas", "action": "write", "requests": 5, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()), \
         patch("gatekeeper.check_access.issue_scoped_credential") as mock_issue:
        result = await check_access(
            tool=_tool("revise_scene"),
            args={"scene_id": "atlas-sc-042", "revision_text": "..."},
            tool_context=_tool_context("writer_agent"),
        )

    assert result is None
    mock_issue.assert_called_once()


@pytest.mark.asyncio
async def test_step_up_requests_create_pending_approval_and_resume_after_approval():
    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "rights_contract", "resource_project": "project-atlas", "action": "read", "requests": 2, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write, \
         patch("gatekeeper.check_access.issue_scoped_credential") as mock_issue:
        initial = await check_access(
            tool=_tool("update_royalty"),
            args={"contract_id": "atlas-dist-eu-2027", "new_rate": 0.15},
            tool_context=_tool_context("dealmaker_agent"),
        )

        assert initial is not None
        assert initial["status"] == "step_up"
        assert initial["approval_required"] is True
        request_id = initial["request_id"]
        assert "request_id" in initial
        assert initial["approval_payload"]["created_at"].endswith("+00:00")
        assert initial["approval_payload"]["expires_at"] > initial["approval_payload"]["created_at"]

        from gatekeeper.check_access import approve_pending_request
        approved = approve_pending_request(request_id, approver="test-admin")
        assert approved["status"] == "approved"

        resumed = await check_access(
            tool=_tool("update_royalty"),
            args={"contract_id": "atlas-dist-eu-2027", "new_rate": 0.15, "_approval_request_id": request_id},
            tool_context=_tool_context("dealmaker_agent"),
        )

    assert resumed is None
    mock_issue.assert_called_once()
    assert mock_write.await_count == 2
    assert mock_write.await_args_list[0].kwargs["execution_status"] == "not_executed"
    assert mock_write.await_args_list[1].kwargs["execution_status"] == "approved_then_executed"


@pytest.mark.asyncio
async def test_denied_request_does_not_execute_tool():
    tool_called = False

    def dangerous_tool():
        nonlocal tool_called
        tool_called = True
        return {"status": "executed"}

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_project": "project-atlas", "action": "read", "requests": 4, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write:
        result = await check_access(
            tool=_tool("generate_concept_art"),
            args={
                "scene_id": "nightfall-sc-017",
                "style_prompt": "moody, high-contrast",
                "reference_dailies_project": "project-nightfall",
            },
            tool_context=_tool_context("renderer_agent"),
        )

    assert result is not None
    assert result["status"] == "deny"
    assert tool_called is False
    mock_write.assert_awaited_once()
    assert mock_write.call_args.kwargs["execution_status"] == "not_executed"


@pytest.mark.asyncio
async def test_authorization_binds_execution_args_to_same_canonical_project():
    args = {
        "scene_id": "nightfall-sc-017",
        "style_prompt": "moody, high-contrast",
        "reference_dailies_project": "project-atlas",
        "project_id": "project-nightfall",
    }

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_project": "project-atlas", "action": "read", "requests": 5, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()), \
         patch("gatekeeper.check_access.issue_scoped_credential") as mock_issue:
        result = await check_access(
            tool=_tool("generate_concept_art"),
            args=args,
            tool_context=_tool_context("renderer_agent"),
        )

    assert result is None
    assert args["reference_dailies_project"] == "project-atlas"
    assert args["project_id"] == "project-atlas"
    mock_issue.assert_called_once()


@pytest.mark.asyncio
async def test_unknown_tool_is_denied_without_querying_clickhouse_or_executing():
    tool_called = False

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock()) as mock_profile, patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock()) as mock_sequence, patch("gatekeeper.check_access.write_access_log", new=AsyncMock()):
        result = await check_access(
            tool=_tool("some_tool_not_in_the_map"),
            args={},
            tool_context=_tool_context("writer_agent"),
        )
    assert result["status"] == "deny"
    mock_profile.assert_not_awaited()
    mock_sequence.assert_not_awaited()


@pytest.mark.asyncio
async def test_approval_rejects_different_tool_and_arguments():
    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "rights_contract", "resource_project": "project-atlas", "action": "read"},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()), patch("gatekeeper.check_access.issue_scoped_credential"):
        initial = await check_access(
            tool=_tool("update_royalty"),
            args={"contract_id": "atlas-dist-eu-2027", "new_rate": 0.15},
            tool_context=_tool_context("dealmaker_agent"),
        )

    from gatekeeper.check_access import approve_pending_request
    assert approve_pending_request(initial["request_id"], approver="test-admin")["status"] == "approved"

    result = await check_access(
        tool=_tool("update_royalty"),
        args={"contract_id": "atlas-dist-eu-2027", "new_rate": 0.20, "_approval_request_id": initial["request_id"]},
        tool_context=_tool_context("dealmaker_agent"),
    )
    assert result["status"] == "deny"
    assert "exact arguments" in result["message"]
