"""Integration test proving `before_tool_callback` actually fires inside a
real ADK `Runner` session — not just that the agents construct correctly.

This is the layer flagged as unverified when the scaffold first shipped:
agent construction was checked against the real `google-adk` package, but
nothing had driven an actual session turn through `Runner` to confirm the
callback fires the way `check_access` assumes.

No live Gemini or ClickHouse credentials needed. Two things stand in for
real infrastructure:
  - A `ScriptedFakeLlm` plays back a fixed sequence of responses instead of
    calling a real Gemini endpoint, so the *Runner and session machinery*
    is real, only the model backing it is swapped out.
  - `query_recent_activity` / `write_access_log` are mocked, since they'd
    otherwise try to launch a real `mcp-clickhouse` subprocess against
    infrastructure that doesn't exist in a test environment.

Run with: pytest tests/test_runner_integration.py
"""
import os
import sys
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import PrivateAttr

from agents.renderer_agent import generate_concept_art
from agents.writer_agent import revise_scene
from gatekeeper.check_access import check_access


class ScriptedFakeLlm(BaseLlm):
    """Plays back a fixed sequence of LlmResponses instead of calling a
    real model. Swapped in via Agent(model=...), which accepts any BaseLlm
    instance, not just a model-name string."""

    responses: list = []
    _call_count: int = PrivateAttr(default=0)

    async def generate_content_async(self, llm_request, stream: bool = False):
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        yield self.responses[idx]


def _function_call_response(tool_name: str, args: dict) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_function_call(name=tool_name, args=args)],
        )
    )


def _final_text_response(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=text)]),
        turn_complete=True,
    )


async def _run_one_turn(agent, user_id: str, session_id: str, user_text: str) -> dict:
    """Drives one real ADK session turn and returns the function_response
    dict the calling agent actually received back (i.e. what check_access
    returned, or what the real tool returned if it wasn't short-circuited).
    """
    runner = InMemoryRunner(agent=agent, app_name=f"test_app_{session_id}")
    await runner.session_service.create_session(
        app_name=f"test_app_{session_id}", user_id=user_id, session_id=session_id
    )
    function_response = None
    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=types.Content(role="user", parts=[types.Part(text=user_text)]),
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if getattr(part, "function_response", None):
                    function_response = part.function_response.response
    return function_response


@pytest.mark.asyncio
async def test_deny_short_circuits_before_real_tool_runs():
    fake_model = ScriptedFakeLlm(
        model="fake-model-for-testing",
        responses=[
            _function_call_response("generate_concept_art", {
                "scene_id": "nightfall-sc-017",
                "style_prompt": "moody, high-contrast",
                "reference_dailies_project": "project-nightfall",
            }),
            _final_text_response("Understood, access was denied."),
        ],
    )
    test_agent = Agent(
        name="renderer_agent", model=fake_model, description="test", instruction="test",
        tools=[generate_concept_art], before_tool_callback=check_access,
    )

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_project": "project-atlas", "action": "read", "requests": 4, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write:
        result = await _run_one_turn(test_agent, "u1", "s1", "Generate concept art from project-nightfall dailies")

    assert result is not None
    assert result["status"] == "deny"
    assert "generated" not in str(result)  # the real tool's return shape never appears
    mock_write.assert_awaited_once()
    assert mock_write.call_args.kwargs["decision"] == "deny"


@pytest.mark.asyncio
async def test_deny_short_circuits_before_tool_invocation_and_logs_not_executed():
    invocation_count = {"count": 0}

    def dangerous_tool(scene_id: str, style_prompt: str, reference_dailies_project: str):
        invocation_count["count"] += 1
        return {"status": "executed"}

    dangerous_tool.__name__ = "generate_concept_art"

    fake_model = ScriptedFakeLlm(
        model="fake-model-for-testing",
        responses=[
            _function_call_response("generate_concept_art", {
                "scene_id": "nightfall-sc-017",
                "style_prompt": "moody, high-contrast",
                "reference_dailies_project": "project-nightfall",
            }),
            _final_text_response("Access denied."),
        ],
    )
    test_agent = Agent(
        name="renderer_agent", model=fake_model, description="test", instruction="test",
        tools=[dangerous_tool], before_tool_callback=check_access,
    )

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "dailies_bucket", "resource_project": "project-atlas", "action": "read", "requests": 4, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), \
         patch("gatekeeper.check_access.write_access_log", new=AsyncMock()) as mock_write:
        result = await _run_one_turn(test_agent, "u2", "s2", "Run dangerous tool against project-nightfall dailies")

    assert result is not None
    assert result["status"] == "deny"
    assert invocation_count["count"] == 0
    mock_write.assert_awaited_once()
    assert mock_write.call_args.kwargs["execution_status"] == "not_executed"


@pytest.mark.asyncio
async def test_allow_lets_the_real_tool_run_and_issues_a_credential(monkeypatch):
    monkeypatch.setenv("GATEKEEPER_IAM_MODE", "development")
    fake_model = ScriptedFakeLlm(
        model="fake-model-for-testing",
        responses=[
            _function_call_response("revise_scene", {
                "scene_id": "atlas-sc-042",
                "revision_text": "INT. BRIDGE - NIGHT...",
            }),
            _final_text_response("Done, revision saved."),
        ],
    )
    test_agent = Agent(
        name="writer_agent", model=fake_model, description="test", instruction="test",
        tools=[revise_scene], before_tool_callback=check_access,
    )

    with patch("gatekeeper.check_access.query_behavioral_profile", new=AsyncMock(return_value=[
        {"resource_type": "story_bible", "resource_project": "project-atlas", "action": "write", "requests": 5, "last_seen": "2026-09-01T08:00:00Z", "projects": 1},
    ])), patch("gatekeeper.check_access.query_sequence_signature", new=AsyncMock(return_value=[])), patch("gatekeeper.check_access.write_access_log", new=AsyncMock()), \
         patch("gatekeeper.check_access.issue_scoped_credential", return_value="FAKE-TOKEN-test") as mock_issue:
        result = await _run_one_turn(test_agent, "u2", "s2", "Revise scene atlas-sc-042")

    assert result is not None
    assert result["status"] == "written"  # the REAL tool body ran, not a short-circuit dict
    mock_issue.assert_called_once()
