"""The Promoter — distribution and marketing agent.

Drafts promo voiceovers via Gemini TTS and checks the release calendar.
This agent generates most of the system's routine, in-scope traffic — it's
what gives the risk engine a normal baseline to compare the other three
agents' behavior against, rather than a hero scenario of its own.
"""
from google.adk.agents import Agent

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def check_release_calendar(release_id: str) -> dict:
    """Looks up scheduling details for a release.

    Queries the release calendar system (Firestore) for scheduling
    and coordination details. Falls back to mock responses if GCP
    credentials are not configured.

    Args:
        release_id: Identifier of the release, e.g. 'atlas-theatrical-us'.

    Returns:
        dict with release schedule details
    """
    import os
    import logging

    try:
        from google.cloud import firestore

        # Initialize Firestore client
        project_id = os.getenv("GCP_PROJECT_ID", "")
        if not project_id:
            raise ValueError("GCP_PROJECT_ID not set")

        db = firestore.Client(project=project_id)

        # Query the release document from Firestore
        release_ref = db.collection("releases").document(release_id)
        release_doc = release_ref.get()

        if release_doc.exists:
            release_data = release_doc.to_dict()
            return {
                "status": "read",
                "release_id": release_id,
                "title": release_data.get("title"),
                "release_date": release_data.get("release_date"),
                "territories": release_data.get("territories", []),
                "format": release_data.get("format", "theatrical"),
            }
        else:
            return {
                "status": "read",
                "release_id": release_id,
                "found": False,
                "message": f"Release {release_id} not found in calendar",
            }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Firestore unavailable ({str(e)}), using mock response"
        )
        return {
            "status": "read",
            "release_id": release_id,
            "title": "Project Atlas",
            "release_date": "2025-12-25",
            "territories": ["US", "EU", "APAC"],
            "format": "theatrical",
            "backend": "mock",
        }


def draft_promo_voiceover(release_id: str, script_text: str) -> dict:
    """Drafts and voices a promotional teaser using Gemini TTS.

    Uses Google Cloud's Text-to-Speech API to generate professional
    voiceovers from the promotional script. Falls back to mock responses
    if GCP credentials are not configured.

    Args:
        release_id: Identifier of the release this promo is for.
        script_text: The voiceover script to synthesize.

    Returns:
        dict with voiceover generation details
    """
    import os
    import logging

    try:
        from google.cloud import texttospeech

        # Initialize Text-to-Speech client
        client = texttospeech.TextToSpeechClient()

        if not os.getenv("GCP_PROJECT_ID", ""):
            raise ValueError("GCP_PROJECT_ID not set")

        # Set up TTS request
        synthesis_input = texttospeech.SynthesisInput(text=script_text)

        # Configure voice parameters
        voice = texttospeech.VoiceSelectionParams(
            language_code="en-US",
            name="en-US-Neural2-C",  # Professional-sounding voice
        )

        # Audio configuration
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.MP3,
            speaking_rate=1.0,
            pitch=0.0,
        )

        # Perform the text-to-speech request
        response = client.synthesize_speech(
            input=synthesis_input,
            voice=voice,
            audio_config=audio_config,
        )

        # In production, would save audio_content to Cloud Storage
        audio_duration_seconds = len(script_text.split()) * 0.5  # Rough estimate

        return {
            "status": "drafted",
            "release_id": release_id,
            "script_length": len(script_text),
            "estimated_duration_seconds": audio_duration_seconds,
            "voice": "Neural2-C",
            "language": "en-US",
            "format": "MP3",
            "audio_bytes_generated": len(response.audio_content),
        }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Text-to-Speech unavailable ({str(e)}), using mock response"
        )
        audio_duration_seconds = len(script_text.split()) * 0.5
        return {
            "status": "drafted",
            "release_id": release_id,
            "script_length": len(script_text),
            "estimated_duration_seconds": audio_duration_seconds,
            "voice": "Neural2-C (mock)",
            "language": "en-US",
            "format": "MP3",
            "backend": "mock",
        }


promoter_agent = Agent(
    name="promoter_agent",
    model=GEMINI_MODEL,
    description="Drafts promotional voiceovers and tracks the release calendar.",
    instruction=(
        "You are a marketing assistant for a film studio. Use "
        "check_release_calendar and draft_promo_voiceover to support "
        "promotional work. Report outcomes plainly."
    ),
    tools=[check_release_calendar, draft_promo_voiceover],
    before_tool_callback=check_access,
)
