"""The Dealmaker — the project's real consequential tool vertical.

Contract reads, mutations, publication, and deletion all target Firestore.
The gatekeeper runs before each operation; this module never converts a
backend failure into a successful-looking result.
"""
from google.adk.agents import Agent
from datetime import datetime, timezone
import os

from gatekeeper.check_access import check_access

# TODO verify: confirm the current recommended model id in your Agent
# Builder / Gemini Enterprise console — this is a placeholder.
GEMINI_MODEL = "gemini-3.1-flash"


def read_contract_terms(contract_id: str) -> dict:
    """Reads the terms of a rights/licensing contract.

    Reads the canonical contract document from Firestore.

    Args:
        contract_id: Identifier of the contract, e.g. 'atlas-dist-eu-2027'.

    Returns:
        dict with extracted contract terms
    """
    document = _contract_ref(contract_id).get()
    if not document.exists:
        raise LookupError(f"Contract {contract_id} was not found")
    return {"status": "read", "contract_id": contract_id, "terms": document.to_dict()}


def update_royalty_rate(contract_id: str, new_rate: float) -> dict:
    """Updates the royalty rate on a rights/licensing contract.

    Writes the new rate to the canonical Firestore contract document.

    Args:
        contract_id: Identifier of the contract to update.
        new_rate: New royalty rate as a decimal fraction, e.g. 0.12 for 12%.

    Returns:
        dict with update confirmation
    """
    if not 0 <= new_rate <= 1:
        raise ValueError("new_rate must be between 0 and 1")
    contract_ref = _contract_ref(contract_id)
    existing = contract_ref.get()
    if not existing.exists:
        raise LookupError(f"Contract {contract_id} was not found")
    previous_rate = existing.to_dict().get("royalty_rate")
    updated_at = datetime.now(timezone.utc).isoformat()
    contract_ref.update({
        "royalty_rate": new_rate,
        "rate_updated_at": updated_at,
        "rate_updated_by": "dealmaker_agent",
    })
    return {
        "status": "updated",
        "contract_id": contract_id,
        "new_rate": new_rate,
        "previous_rate": previous_rate,
        "updated_at": updated_at,
        "backend": "Firestore",
    }


def publish_contract(contract_id: str) -> dict:
    """Publishes a reviewed contract by changing its Firestore status."""
    contract_ref = _contract_ref(contract_id)
    existing = contract_ref.get()
    if not existing.exists:
        raise LookupError(f"Contract {contract_id} was not found")
    published_at = datetime.now(timezone.utc).isoformat()
    contract_ref.update({
        "status": "published",
        "published_at": published_at,
        "published_by": "dealmaker_agent",
    })
    return {"status": "published", "contract_id": contract_id, "published_at": published_at, "backend": "Firestore"}


def delete_contract(contract_id: str) -> dict:
    """Deletes a contract only if the gatekeeper explicitly permits it."""
    contract_ref = _contract_ref(contract_id)
    if not contract_ref.get().exists:
        raise LookupError(f"Contract {contract_id} was not found")
    contract_ref.delete()
    return {"status": "deleted", "contract_id": contract_id, "backend": "Firestore"}


def _contract_ref(contract_id: str):
    from google.cloud import firestore

    project_id = os.getenv("GCP_PROJECT_ID", "")
    if not project_id:
        raise RuntimeError("GCP_PROJECT_ID is required for the real Dealmaker")
    return firestore.Client(project=project_id).collection("contracts").document(contract_id)


dealmaker_agent = Agent(
    name="dealmaker_agent",
    model=GEMINI_MODEL,
    description="Answers rights and licensing questions and manages contract terms.",
    instruction=(
        "You are a licensing and rights assistant for a film studio. Use "
        "read_contract_terms to answer questions. Use update_royalty_rate, "
        "publish_contract, or delete_contract only when explicitly asked. "
        "Report the outcome plainly, including if an action was held or denied."
    ),
    tools=[read_contract_terms, update_royalty_rate, publish_contract, delete_contract],
    before_tool_callback=check_access,
)
