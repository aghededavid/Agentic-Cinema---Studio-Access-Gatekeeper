"""The Renderer — VFX / concept art agent.

Generates concept art via Imagen 3, referencing raw dailies footage for
visual continuity. Demo scenario: asked to reference dailies from a
different, unrelated film it has no history with — the gatekeeper's hard
block, since dailies_bucket is a sensitive resource type.
"""
from google.adk.agents import Agent

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def generate_concept_art(scene_id: str, style_prompt: str, reference_dailies_project: str) -> dict:
    """Generates a concept-art panel for a scene, referencing dailies
    footage from a specific project for visual continuity.

    Args:
        scene_id: Scene the concept art is for.
        style_prompt: Visual style guidance for image generation.
        reference_dailies_project: Which film's dailies bucket to pull
            reference footage from, e.g. 'project-atlas'.
    """
    # TODO: real implementation calls the Imagen 3 image generation API.
    return {"status": "generated", "scene_id": scene_id}


renderer_agent = Agent(
    name="renderer_agent",
    model=GEMINI_MODEL,
    description="Generates VFX concept art and storyboard panels from dailies footage.",
    instruction=(
        "You are a VFX concept artist for a film studio. Use "
        "generate_concept_art to produce storyboard panels when asked. "
        "Report the outcome plainly, including if access to reference "
        "footage was denied."
    ),
    tools=[generate_concept_art],
    before_tool_callback=check_access,
)
