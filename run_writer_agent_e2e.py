#!/usr/bin/env python3
"""
End-to-end demo: Wire an ADK Runner with the Writer agent and execute one turn.

This demonstrates:
1. Creating a ScriptedFakeLlm (no real Gemini API needed)
2. Wiring the agent with the gatekeeper callback
3. Creating an InMemoryRunner
4. Running one complete session turn
5. Capturing and displaying results

No live ClickHouse credentials needed — the callback's ClickHouse queries are mocked.

Run with: python run_writer_agent_e2e.py
"""
import asyncio
import os
import sys
from unittest.mock import AsyncMock, patch

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

sys.path.insert(0, os.path.dirname(__file__))

from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import PrivateAttr

from agents.writer_agent import revise_scene
from dashboard_simulation import append_simulation_log
from gatekeeper.check_access import check_access


class ScriptedFakeLlm(BaseLlm):
    """Plays back a fixed sequence of LlmResponses instead of calling a
    real model. Swapped in via Agent(model=...), which accepts any BaseLlm
    instance, not just a model-name string.
    """

    responses: list = []
    _call_count: int = PrivateAttr(default=0)

    async def generate_content_async(self, llm_request, stream: bool = False):
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        yield self.responses[idx]


def _function_call_response(tool_name: str, args: dict) -> LlmResponse:
    """Create an LlmResponse where the model has decided to call a tool."""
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


async def run_agent_e2e(agent, user_id: str, session_id: str, user_text: str) -> None:
    """Drives one real ADK session turn and prints the results.

    Args:
        agent: The ADK Agent to run.
        user_id: User identifier for the session.
        session_id: Session identifier.
        user_text: The user's message to send to the agent.
    """
    print(f"\n{'='*70}")
    print(f"Running Agent: {agent.name}")
    print(f"{'='*70}")
    print(f"User ID:  {user_id}")
    print(f"Session:  {session_id}")
    print(f"Message:  {user_text}\n")

    # Create the runner
    runner = InMemoryRunner(agent=agent, app_name=f"demo_app_{session_id}")
    
    # Create the session
    await runner.session_service.create_session(
        app_name=f"demo_app_{session_id}", 
        user_id=user_id, 
        session_id=session_id
    )

    # Run one complete turn and collect results
    print("Running turn...\n")
    tool_calls = []
    tool_responses = []
    final_response = None

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=types.Content(role="user", parts=[types.Part(text=user_text)]),
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                # Capture tool calls
                if getattr(part, "function_call", None):
                    tool_call = {
                        "name": part.function_call.name,
                        "args": dict(part.function_call.args),
                    }
                    tool_calls.append(tool_call)
                    print(f"  ✓ Tool Call: {tool_call['name']}")
                    print(f"    Args: {tool_call['args']}\n")

                # Capture tool responses (from gatekeeper or real tool)
                if getattr(part, "function_response", None):
                    response_data = part.function_response.response
                    tool_responses.append(response_data)
                    print(f"  ✓ Tool Response:")
                    print(f"    {response_data}\n")

                # Capture final text response
                if part.text:
                    final_response = part.text
                    print(f"  ✓ Final Response: {final_response}\n")

    # Print summary
    print(f"{'='*70}")
    print("TURN SUMMARY")
    print(f"{'='*70}")
    print(f"Tool calls:      {len(tool_calls)}")
    print(f"Tool responses:  {len(tool_responses)}")
    print(f"Final text:      {'Yes' if final_response else 'No'}")
    print(f"{'='*70}\n")


async def main():
    """Wire and run the Writer agent with a scripted LLM."""

    print("\n" + "="*70)
    print("ADK RUNNER END-TO-END DEMO: Writer Agent")
    print("="*70)
    print("Scenario: Writer revises a scene (routine, in-scope action)")
    print("Expected: Gatekeeper allows it (access was previously granted)\n")

    # Create the fake LLM with scripted responses
    fake_llm = ScriptedFakeLlm(
        model="fake-model-for-testing",
        responses=[
            # First turn: the model decides to call revise_scene
            _function_call_response("revise_scene", {
                "scene_id": "atlas-sc-042",
                "revision_text": "INT. BRIDGE - NIGHT\nCaptain at helm, storm outside.",
            }),
            # Second turn: after receiving the tool response, the model concludes
            _final_text_response("Done! I've revised scene atlas-sc-042 with the new dialogue."),
        ],
    )

    # Create the agent with the gatekeeper callback wired in
    writer_agent = Agent(
        name="writer_agent",
        model=fake_llm,  # Use the fake model, not a real Gemini model
        description="Drafts and revises screenplay scenes against the studio's story bible.",
        instruction=(
            "You are a screenwriting assistant for a film studio. Use "
            "revise_scene to write scene revisions when asked. Report the "
            "outcome plainly, including if a revision was denied or held for approval."
        ),
        tools=[revise_scene],
        before_tool_callback=check_access,  # Gatekeeper wired in here
    )

    # Mock ClickHouse calls so no real credentials are needed
    async def record_simulation_log(**row):
        append_simulation_log(row)

    with patch(
        "gatekeeper.check_access.query_behavioral_profile",
        new=AsyncMock(return_value=[
            {
                "resource_type": "story_bible",
                "resource_id": "atlas-sc-001",
                "resource_project": "project-atlas",
                "action": "write",
                "decision": "allow",
            },
        ]),
    ), patch(
        "gatekeeper.check_access.query_sequence_signature",
        new=AsyncMock(return_value=[]),
    ), patch("gatekeeper.check_access.write_access_log", new=record_simulation_log), \
       patch(
        "gatekeeper.check_access.issue_scoped_credential",
        return_value="FAKE-TOKEN-demo",
    ):
        # Run the agent
        await run_agent_e2e(
            writer_agent,
            user_id="writer-user-001",
            session_id="demo-session-001",
            user_text="Revise scene atlas-sc-042 with new dialogue for the bridge scene.",
        )

    print("\n Demo complete! The Writer agent ran end-to-end with:")
    print("   • ADK InMemoryRunner managing the session")
    print("   • ScriptedFakeLlm providing responses (no real Gemini API)")
    print("   • Gatekeeper callback wired in (decision logged)")
    print("   • Tool executed and response captured\n")


if __name__ == "__main__":
    asyncio.run(main())
