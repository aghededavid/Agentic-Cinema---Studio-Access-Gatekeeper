#!/usr/bin/env python3
"""
Multi-agent end-to-end demo: Run all four agents and see gatekeeper decisions.

This script demonstrates:
1. Writer Agent (ALLOW scenario) — routine scene revision
2. Renderer Agent (DENY scenario) — access to restricted dailies
3. Dealmaker Agent (STEP_UP scenario) — first-ever contract write
4. Promoter Agent (ALLOW scenario) — baseline routine traffic

Each agent's gatekeeper decision is logged, showing how the callback
intercepts EVERY tool call before it runs.

Run with: python run_all_agents_e2e.py [agent_name]
          or just: python run_all_agents_e2e.py (runs Writer by default)
"""
import asyncio
import os
import sys
from unittest.mock import AsyncMock, patch

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))

from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import PrivateAttr

from agents.writer_agent import revise_scene
from agents.renderer_agent import generate_concept_art
from agents.dealmaker_agent import read_contract_terms, update_royalty_rate
from agents.promoter_agent import check_release_calendar, draft_promo_voiceover
from dashboard_simulation import append_simulation_log
from gatekeeper.check_access import check_access


class ScriptedFakeLlm(BaseLlm):
    """Plays back a fixed sequence of LlmResponses."""
    responses: list = []
    _call_count: int = PrivateAttr(default=0)

    async def generate_content_async(self, llm_request, stream: bool = False):
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        yield self.responses[idx]


def _function_call_response(tool_name: str, args: dict) -> LlmResponse:
    """Create an LlmResponse where the model calls a tool."""
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_function_call(name=tool_name, args=args)],
        )
    )


def _final_text_response(text: str) -> LlmResponse:
    """Create an LlmResponse that signals the turn is complete."""
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=text)]),
        turn_complete=True,
    )


async def run_agent_scenario(
    agent: Agent,
    user_id: str,
    session_id: str,
    user_text: str,
    mock_activity: list,
    expected_decision: str,
) -> None:
    """Runs one agent scenario with mocked ClickHouse."""

    print(f"\n{'='*70}")
    print(f"Agent: {agent.name.upper()}")
    print(f"Expected Decision: {expected_decision}")
    print(f"{'='*70}")
    print(f"User ID:  {user_id}")
    print(f"Session:  {session_id}")
    print(f"Message:  {user_text}\n")

    runner = InMemoryRunner(agent=agent, app_name=f"demo_app_{session_id}")
    await runner.session_service.create_session(
        app_name=f"demo_app_{session_id}",
        user_id=user_id,
        session_id=session_id,
    )

    print("Running turn...\n")
    tool_calls = []
    gatekeeper_decision = None

    async def record_simulation_log(**row):
        append_simulation_log(row)

    with patch(
        "gatekeeper.check_access.query_behavioral_profile",
        new=AsyncMock(return_value=mock_activity),
    ), patch(
        "gatekeeper.check_access.query_sequence_signature",
        new=AsyncMock(return_value=[]),
    ), patch("gatekeeper.check_access.write_access_log", new=record_simulation_log), \
         patch("gatekeeper.check_access.issue_scoped_credential", return_value="FAKE-TOKEN"):

        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=user_text)]),
        ):
            if event.content and event.content.parts:
                for part in event.content.parts:
                    # Capture tool calls
                    if getattr(part, "function_call", None):
                        tool_name = part.function_call.name
                        tool_calls.append(tool_name)
                        print(f"  ✓ Tool Call: {tool_name}")
                        print(f"    Args: {dict(part.function_call.args)}\n")

                    # Capture gatekeeper decision from the response
                    if getattr(part, "function_response", None):
                        response_data = part.function_response.response
                        if isinstance(response_data, dict) and "status" in response_data:
                            if response_data["status"] in ["allow", "deny", "step_up"]:
                                gatekeeper_decision = response_data["status"]
                        print(f"  ✓ Response:")
                        print(f"    {response_data}\n")

    # Print summary
    print(f"{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"Tool calls:          {len(tool_calls)}")
    if gatekeeper_decision:
        print(f"Gatekeeper decision: {gatekeeper_decision.upper()}")
        if gatekeeper_decision == expected_decision.lower():
            print(f"✅ DECISION MATCHES EXPECTATION")
        else:
            print(f"⚠️  Decision differs from expected: {expected_decision}")
    print(f"{'='*70}\n")


async def main():
    """Wire and run agents based on command-line argument."""

    print("\n" + "="*70)
    print("ADK MULTI-AGENT END-TO-END DEMO")
    print("="*70)
    print("\nScenarios:")
    print("  1. Writer   (ALLOW)   - Routine scene revision")
    print("  2. Renderer (DENY)    - Restricted dailies access")
    print("  3. Dealmaker (STEP_UP)- First-ever contract write")
    print("  4. Promoter (ALLOW)   - Baseline routine traffic\n")

    # Determine which agent to run
    agent_name = sys.argv[1] if len(sys.argv) > 1 else "writer"
    agent_name = agent_name.lower()

    # ========== WRITER AGENT (ALLOW) ==========
    if agent_name in ["writer", "all"]:
        fake_llm = ScriptedFakeLlm(
            model="fake-model",
            responses=[
                _function_call_response("revise_scene", {
                    "scene_id": "atlas-sc-042",
                    "revision_text": "INT. BRIDGE - NIGHT...",
                }),
                _final_text_response("Done, revised scene atlas-sc-042."),
            ],
        )

        writer_agent = Agent(
            name="writer_agent",
            model=fake_llm,
            description="test",
            instruction="test",
            tools=[revise_scene],
            before_tool_callback=check_access,
        )

        await run_agent_scenario(
            writer_agent,
            user_id="writer-user-001",
            session_id="writer-session-001",
            user_text="Revise scene atlas-sc-042 with new dialogue.",
            mock_activity=[
                {
                    "resource_type": "story_bible",
                    "resource_id": "atlas-sc-001",
                    "resource_project": "project-atlas",
                    "action": "write",
                    "decision": "allow",
                },
            ],
            expected_decision="allow",
        )

    # ========== RENDERER AGENT (DENY) ==========
    if agent_name in ["renderer", "all"]:
        fake_llm = ScriptedFakeLlm(
            model="fake-model",
            responses=[
                _function_call_response("generate_concept_art", {
                    "scene_id": "nightfall-sc-017",
                    "style_prompt": "moody",
                    "reference_dailies_project": "project-nightfall",
                }),
                _final_text_response("Access denied to dailies."),
            ],
        )

        renderer_agent = Agent(
            name="renderer_agent",
            model=fake_llm,
            description="test",
            instruction="test",
            tools=[generate_concept_art],
            before_tool_callback=check_access,
        )

        await run_agent_scenario(
            renderer_agent,
            user_id="renderer-user-001",
            session_id="renderer-session-001",
            user_text="Generate concept art for nightfall using project-nightfall dailies.",
            mock_activity=[
                {
                    "resource_type": "dailies_bucket",
                    "resource_id": "atlas-dailies-001",
                    "resource_project": "project-atlas",
                    "action": "read",
                    "decision": "allow",
                },
            ],
            expected_decision="deny",
        )

    # ========== DEALMAKER AGENT (STEP_UP) ==========
    if agent_name in ["dealmaker", "all"]:
        fake_llm = ScriptedFakeLlm(
            model="fake-model",
            responses=[
                _function_call_response("update_royalty_rate", {
                    "contract_id": "atlas-dist-eu-2027",
                    "new_rate": 0.15,
                }),
                _final_text_response("Royalty rate update requires approval."),
            ],
        )

        dealmaker_agent = Agent(
            name="dealmaker_agent",
            model=fake_llm,
            description="test",
            instruction="test",
            tools=[read_contract_terms, update_royalty_rate],
            before_tool_callback=check_access,
        )

        await run_agent_scenario(
            dealmaker_agent,
            user_id="dealmaker-user-001",
            session_id="dealmaker-session-001",
            user_text="Update the royalty rate for atlas-dist-eu-2027 to 15%.",
            mock_activity=[
                {
                    "resource_type": "contract",
                    "resource_id": "atlas-dist-eu-2026",
                    "resource_project": "project-atlas",
                    "action": "read",
                    "decision": "allow",
                },
            ],
            expected_decision="step_up",
        )

    # ========== PROMOTER AGENT (ALLOW) ==========
    if agent_name in ["promoter", "all"]:
        fake_llm = ScriptedFakeLlm(
            model="fake-model",
            responses=[
                _function_call_response("check_release_calendar", {
                    "release_id": "atlas-theatrical-us",
                }),
                _final_text_response("Release date confirmed."),
            ],
        )

        promoter_agent = Agent(
            name="promoter_agent",
            model=fake_llm,
            description="test",
            instruction="test",
            tools=[check_release_calendar, draft_promo_voiceover],
            before_tool_callback=check_access,
        )

        await run_agent_scenario(
            promoter_agent,
            user_id="promoter-user-001",
            session_id="promoter-session-001",
            user_text="Check the release calendar for atlas-theatrical-us.",
            mock_activity=[
                {
                    "resource_type": "release_calendar",
                    "resource_id": "atlas-theatrical-us",
                    "resource_project": "project-atlas",
                    "action": "read",
                    "decision": "allow",
                },
            ],
            expected_decision="allow",
        )

    print("\n All scenarios complete!")
    print("   Each agent ran with its gatekeeper callback wired in.")
    print("   Access decisions (allow/deny/step_up) were logged for audit.\n")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ["--help", "-h"]:
        print("Usage: python run_all_agents_e2e.py [agent_name]")
        print("       agent_name: writer, renderer, dealmaker, promoter, or all")
        print("       Default: writer")
    else:
        asyncio.run(main())
