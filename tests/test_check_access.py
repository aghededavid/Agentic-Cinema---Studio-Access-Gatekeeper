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
    with patch("gatekeeper.check_access.query_recent_activity", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_id": "atlas-dailies-001", "resource_project": "project-atlas", "action": "read", "decision": "allow"},
    ])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write:
        result = await check_access(
            tool=_tool("generate_concept_art"),
            args={
                "scene_id": "nightfall-sc-017",
                "style_prompt": "moody, high-contrast",
                "reference_dailies_project": "project-nightfall",
            },
            tool_context=_tool_context("renderer_agent"),
        )

    assert result is not None  # short-circuited, real tool did not run
    assert result["status"] == "deny"
    mock_write.assert_awaited_once()
    logged_kwargs = mock_write.call_args.kwargs
    assert logged_kwargs["resource_project"] == "project-nightfall"
    assert logged_kwargs["decision"] == "deny"


@pytest.mark.asyncio
async def test_writer_familiar_write_lets_real_tool_run():
    with patch("gatekeeper.check_access.query_recent_activity", new=AsyncMock(return_value=[
        {"resource_type": "story_bible", "resource_id": "atlas-sc-001", "resource_project": "project-atlas", "action": "write", "decision": "allow"},
    ])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()), \
         patch("gatekeeper.check_access.issue_scoped_credential") as mock_issue:
        result = await check_access(
            tool=_tool("revise_scene"),
            args={"scene_id": "atlas-sc-042", "revision_text": "..."},
            tool_context=_tool_context("writer_agent"),
        )

    assert result is None  # not short-circuited — the real tool runs next
    mock_issue.assert_called_once()


@pytest.mark.asyncio
async def test_ungoverned_tool_passes_through_without_querying_clickhouse():
    with patch("gatekeeper.check_access.query_recent_activity", new=AsyncMock()) as mock_query:
        result = await check_access(
            tool=_tool("some_tool_not_in_the_map"),
            args={},
            tool_context=_tool_context("writer_agent"),
        )
    assert result is None
    mock_query.assert_not_awaited()
