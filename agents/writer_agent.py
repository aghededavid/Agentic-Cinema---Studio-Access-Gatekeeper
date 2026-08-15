"""The Writer — script development agent.

Reads and revises scenes in the studio's story bible. Demo scenario: a
routine, in-scope revision — same resource type it touches constantly — so
the gatekeeper allows it fast.
"""
from google.adk.agents import Agent

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def revise_scene(scene_id: str, revision_text: str) -> dict:
    """Writes a new revision of a scene to the studio's story bible.

    Args:
        scene_id: Identifier of the scene being revised, e.g. 'atlas-sc-042'.
        revision_text: The revised scene content.
    """
    # TODO: real implementation calls Vertex AI Search / the story bible's
    # document store to persist the revision. Left as a stub — the
    # gatekeeper decision is what this scaffold exists to demonstrate.
    return {"status": "written", "scene_id": scene_id}


writer_agent = Agent(
    name="writer_agent",
    model=GEMINI_MODEL,
    description="Drafts and revises screenplay scenes against the studio's story bible.",
    instruction=(
        "You are a screenwriting assistant for a film studio. Use "
        "revise_scene to write scene revisions when asked. Report the "
        "outcome plainly, including if a revision was denied or held for "
        "approval."
    ),
    tools=[revise_scene],
    before_tool_callback=check_access,
)
