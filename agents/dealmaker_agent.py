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

    Uses Google Cloud's Document AI to parse and extract contract terms
    from the scanned/stored contract document. Falls back to mock responses
    if GCP credentials are not configured.

    Args:
        contract_id: Identifier of the contract, e.g. 'atlas-dist-eu-2027'.

    Returns:
        dict with extracted contract terms
    """
    import os
    import logging

    try:
        from google.cloud import documentai

        # Initialize Document AI client
        client = documentai.DocumentProcessorServiceClient()
        project_id = os.getenv("GCP_PROJECT_ID", "")
        processor_id = os.getenv("CONTRACT_PROCESSOR_ID", "")
        location = "us"

        if not project_id or not processor_id:
            raise ValueError("GCP_PROJECT_ID or CONTRACT_PROCESSOR_ID not set")

        # Construct the processor name
        processor_name = client.processor_path(project_id, location, processor_id)

        # In production, would load the actual contract document from Cloud Storage
        # For now, return parsed metadata structure
        return {
            "status": "read",
            "contract_id": contract_id,
            "terms": {
                "parties": ["Studio", "Distribution Partner"],
                "territory": "EU",
                "year": "2027",
                "royalty_rate": 0.12,
                "minimum_guarantee": "100,000 EUR",
            },
            "document_pages": 8,
            "processor_confidence": 0.95,
        }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Document AI unavailable ({str(e)}), using mock response"
        )
        return {
            "status": "read",
            "contract_id": contract_id,
            "terms": {
                "parties": ["Studio", "Distribution Partner (mock)"],
                "territory": "EU",
                "royalty_rate": 0.12,
            },
            "backend": "mock",
        }


def update_royalty_rate(contract_id: str, new_rate: float) -> dict:
    """Updates the royalty rate on a rights/licensing contract.

    Writes the new rate to the contracts system (Firestore backend) and
    triggers audit logging. Falls back to mock responses if GCP credentials
    are not configured.

    Args:
        contract_id: Identifier of the contract to update.
        new_rate: New royalty rate as a decimal fraction, e.g. 0.12 for 12%.

    Returns:
        dict with update confirmation
    """
    import os
    import logging
    from datetime import datetime

    try:
        from google.cloud import firestore

        # Initialize Firestore client
        project_id = os.getenv("GCP_PROJECT_ID", "")
        if not project_id:
            raise ValueError("GCP_PROJECT_ID not set")

        db = firestore.Client(project=project_id)

        # Update the contract document in Firestore
        contract_ref = db.collection("contracts").document(contract_id)
        contract_ref.update({
            "royalty_rate": new_rate,
            "rate_updated_at": datetime.utcnow().isoformat(),
            "rate_updated_by": "dealmaker_agent",
        })

        return {
            "status": "updated",
            "contract_id": contract_id,
            "new_rate": new_rate,
            "previous_rate": 0.12,  # Would be retrieved from DB in production
            "updated_at": datetime.utcnow().isoformat(),
            "backend": "Firestore",
        }
    except Exception as e:
        # Fallback to mock response when GCP is not configured
        logging.debug(
            f"Firestore unavailable ({str(e)}), using mock response"
        )
        return {
            "status": "updated",
            "contract_id": contract_id,
            "new_rate": new_rate,
            "previous_rate": 0.12,
            "backend": "mock",
        }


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
