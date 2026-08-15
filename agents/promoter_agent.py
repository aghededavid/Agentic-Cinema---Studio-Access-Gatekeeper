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

    Args:
        release_id: Identifier of the release, e.g. 'atlas-theatrical-us'.
    """
    return {"status": "read", "release_id": release_id}


def draft_promo_voiceover(release_id: str, script_text: str) -> dict:
    """Drafts and voices a promotional teaser using Gemini TTS.

    Args:
        release_id: Identifier of the release this promo is for.
        script_text: The voiceover script to synthesize.
    """
    # TODO: real implementation calls the Gemini TTS API.
    return {"status": "drafted", "release_id": release_id}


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
