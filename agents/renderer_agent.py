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

    Uses Google Cloud's Imagen 3 image generation API to create concept art
    based on the style prompt, with reference to dailies from the specified
    project. Falls back to mock responses if GCP credentials are not configured.

    Args:
        scene_id: Scene the concept art is for.
        style_prompt: Visual style guidance for image generation.
        reference_dailies_project: Which film's dailies bucket to pull
            reference footage from, e.g. 'project-atlas'.

    Returns:
        dict with status and generated image metadata
    """
    import os
    import logging

    try:
        from google.cloud import aiplatform

        # Initialize Vertex AI (Imagen)
        project_id = os.getenv("GCP_PROJECT_ID", "")
        location = os.getenv("GCP_LOCATION", "us-central1")

        if not project_id:
            raise ValueError("GCP_PROJECT_ID not set, using mock response")

        aiplatform.init(project=project_id, location=location)

        # Construct the prompt with style and reference guidance
        full_prompt = (
            f"Generate concept art for scene '{scene_id}'. "
            f"Style: {style_prompt}. "
            f"Reference visual continuity from {reference_dailies_project} dailies footage. "
            f"Professional film production quality."
        )

        # Call Imagen 3 to generate the image
        responses = aiplatform.ImageGenerationModel.from_pretrained(
            "imagegeneration@006"
        ).generate_images(
            prompt=full_prompt,
            number_of_images=1,
            width=1280,
            height=720,
            safety_filter_level="block_some",
            person_generation_policy="allow_adult",
        )

        # Get the generated image (in production, would be stored to Cloud Storage)
        image_url = responses[0]._image_bytes if responses else None

        return {
            "status": "generated",
            "scene_id": scene_id,
            "model": "Imagen 3",
            "image_dimensions": "1280x720",
            "reference_project": reference_dailies_project,
            "style_applied": style_prompt,
        }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Imagen 3 unavailable ({str(e)}), using mock response"
        )
        return {
            "status": "generated",
            "scene_id": scene_id,
            "model": "Imagen 3 (mock)",
            "image_dimensions": "1280x720",
            "reference_project": reference_dailies_project,
            "style_applied": style_prompt,
            "backend": "mock",
        }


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
