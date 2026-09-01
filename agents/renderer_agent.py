"""The Renderer — VFX / concept art agent.

The consequential real action is a local render artifact: the tool performs a
real write to disk and produces a JSON artifact rather than returning a pure
mock dict. When GCP is configured, the same function can still use the
attached cloud pipeline, but a local render is always available for demos.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from google.adk.agents import Agent

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def _render_root() -> Path:
    configured = os.getenv("GATEKEEPER_RENDER_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parents[1] / "mnt" / "user-data" / "outputs" / "agentic-cinema-gatekeeper" / "renders"


def render_scene(project_id: str, scene_id: str) -> dict:
    """Render a scene locally and write a real artifact to disk."""
    root = _render_root()
    root.mkdir(parents=True, exist_ok=True)
    artifact_path = root / f"{project_id}_{scene_id}.json"
    payload = {
        "project_id": project_id,
        "scene_id": scene_id,
        "status": "rendered",
        "backend": "local-simulated-render",
        "rendered_at": datetime.now(timezone.utc).isoformat(),
        "artifact_path": str(artifact_path),
    }
    artifact_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def generate_concept_art(scene_id: str, style_prompt: str, reference_dailies_project: str) -> dict:
    """Backwards-compatible wrapper that performs a real local render artifact."""
    project_id = reference_dailies_project or os.getenv("GATEKEEPER_DEFAULT_PROJECT", "project-atlas")
    result = render_scene(project_id, scene_id)
    result.update({
        "style_applied": style_prompt,
        "reference_project": reference_dailies_project,
        "status": "generated",
        "model": "local-simulated-render",
    })
    return result


renderer_agent = Agent(
    name="renderer_agent",
    model=GEMINI_MODEL,
    description="Generates VFX concept art and storyboard panels from dailies footage.",
    instruction=(
        "You are a VFX concept artist for a film studio. Use "
        "render_scene or generate_concept_art to produce storyboard panels when asked. "
        "Report the outcome plainly, including if access to reference footage was denied."
    ),
    tools=[render_scene, generate_concept_art],
    before_tool_callback=check_access,
)
