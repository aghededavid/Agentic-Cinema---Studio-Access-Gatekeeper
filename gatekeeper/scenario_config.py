"""Static configuration for the gatekeeper.

Which project each agent belongs to, which resource types get the
strictest scrutiny, and which tool on which agent maps to which
resource/action for governance purposes.

This is intentionally hand-written rather than inferred at runtime — the
whole point of the project is that access decisions shouldn't depend on an
LLM correctly guessing what it's allowed to touch.
"""

AGENT_HOME_PROJECT = {
    "writer_agent": "project-atlas",
    "renderer_agent": "project-atlas",
    "dealmaker_agent": "project-atlas",
    "promoter_agent": "project-atlas",
}

# Resource types where cross-project access is treated as an automatic hard
# block rather than just a risk signal to weigh alongside others.
SENSITIVE_RESOURCE_TYPES = {"dailies_bucket", "rights_contract"}

# Maps each governed tool name to the resource/action it represents, and to
# which of the tool's own arguments carry the resource id / resource
# project. resource_project_arg=None means "assume the agent's home
# project" rather than trusting an LLM-supplied value for something this
# security-relevant.
TOOL_RESOURCE_MAP = {
    "revise_scene": {
        "resource_type": "story_bible",
        "action": "write",
        "resource_id_arg": "scene_id",
        "resource_project_arg": None,
    },
    "render_scene": {
        "resource_type": "dailies_bucket",
        "action": "read",
        "resource_id_arg": "scene_id",
        "resource_project_arg": "project_id",
    },
    "generate_concept_art": {
        "resource_type": "dailies_bucket",
        "action": "read",
        "resource_id_arg": "scene_id",
        "resource_project_arg": "reference_dailies_project",
    },
    "read_contract": {
        "resource_type": "rights_contract",
        "action": "read",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "read_contract_terms": {
        "resource_type": "rights_contract",
        "action": "read",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "update_royalty": {
        "resource_type": "rights_contract",
        "action": "write",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "update_royalty_rate": {
        "resource_type": "rights_contract",
        "action": "write",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "publish_contract": {
        "resource_type": "rights_contract",
        "action": "publish",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "delete_contract": {
        "resource_type": "rights_contract",
        "action": "delete",
        "resource_id_arg": "contract_id",
        "resource_project_arg": None,
    },
    "check_release_calendar": {
        "resource_type": "release_calendar",
        "action": "read",
        "resource_id_arg": "release_id",
        "resource_project_arg": None,
    },
    "draft_promo_voiceover": {
        "resource_type": "release_calendar",
        "action": "write",
        "resource_id_arg": "release_id",
        "resource_project_arg": None,
    },
}
