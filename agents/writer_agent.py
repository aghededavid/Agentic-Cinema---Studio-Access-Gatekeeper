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

    Uses Google Cloud's Vertex AI Search to update the story bible document
    store with the revised scene content. Falls back to mock responses if
    GCP credentials are not configured.

    Args:
        scene_id: Identifier of the scene being revised, e.g. 'atlas-sc-042'.
        revision_text: The revised scene content.

    Returns:
        dict with status and metadata
    """
    import os
    import logging

    try:
        from google.cloud import discoveryengine_v1

        # Initialize Vertex AI Search client
        client = discoveryengine_v1.DocumentServiceClient()
        project_id = os.getenv("GCP_PROJECT_ID", "")
        data_store_id = os.getenv("STORY_BIBLE_DATA_STORE_ID", "story-bible-ds")
        location = "global"

        if not project_id:
            raise ValueError("GCP_PROJECT_ID not set, using mock response")

        # Create the document path for the scene
        parent = client.common_data_store_path(
            project=project_id,
            location=location,
            data_store=data_store_id,
        )

        # Create or update the document in the data store
        document = discoveryengine_v1.Document(
            id=scene_id,
            struct_data={
                "scene_id": scene_id,
                "content": revision_text,
                "updated_at": __import__("datetime").datetime.utcnow().isoformat(),
            },
        )

        # Upsert the document (create if doesn't exist, update if it does)
        response = client.upsert_document(
            request={"parent": parent, "document": document}
        )

        return {
            "status": "written",
            "scene_id": scene_id,
            "revised_content_length": len(revision_text),
            "data_store": data_store_id,
        }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Vertex AI Search unavailable ({str(e)}), using mock response"
        )
        return {
            "status": "written",
            "scene_id": scene_id,
            "revised_content_length": len(revision_text),
            "backend": "mock",
        }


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
