"""The Dealmaker — licensing and rights agent.

Normally read-only against the rights contracts database. Demo scenario:
its first-ever *write* — a royalty rate change — which the gatekeeper
neither auto-allows nor reflexively blocks, but holds for human approval,
since it's a plausible but genuine behavior change.
"""
from google.adk.agents import Agent

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def read_contract_terms(contract_id: str) -> dict:
    """Reads the terms of a rights/licensing contract.

    Args:
        contract_id: Identifier of the contract, e.g. 'atlas-dist-eu-2027'.
    """
    # TODO: real implementation calls Document AI over the parsed contract.
    return {"status": "read", "contract_id": contract_id}


def update_royalty_rate(contract_id: str, new_rate: float) -> dict:
    """Updates the royalty rate on a rights/licensing contract.

    Args:
        contract_id: Identifier of the contract to update.
        new_rate: New royalty rate as a decimal fraction, e.g. 0.12 for 12%.
    """
    # TODO: real implementation writes the new rate to the contracts system.
    return {"status": "updated", "contract_id": contract_id, "new_rate": new_rate}


dealmaker_agent = Agent(
    name="dealmaker_agent",
    model=GEMINI_MODEL,
    description="Answers rights and licensing questions and manages contract terms.",
    instruction=(
        "You are a licensing and rights assistant for a film studio. Use "
        "read_contract_terms to answer questions and update_royalty_rate "
        "only when explicitly asked to change a rate. Report the outcome "
        "plainly, including if a change was held for approval."
    ),
    tools=[read_contract_terms, update_royalty_rate],
    before_tool_callback=check_access,
)
