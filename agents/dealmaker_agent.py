"""The Dealmaker — the project's real consequential tool vertical.

Contract reads, mutations, publication, and deletion target either a local
JSON-backed datastore in demo mode or Firestore when configured. The
gatekeeper runs before each operation; this module never converts a backend
failure into a successful-looking result.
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


def _local_contract_store_path() -> Path:
    configured = os.getenv("GATEKEEPER_CONTRACTS_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parents[1] / "mnt" / "user-data" / "outputs" / "agentic-cinema-gatekeeper" / "contracts.json"

# use a local JSON-backed datastore for contracts if the environment variable is set, or if Firestore is not available. Otherwise, use Firestore for contract storage and retrieval.
def _use_local_contract_store() -> bool:
    env_flag = os.getenv("GATEKEEPER_USE_LOCAL_CONTRACT_STORE", "false").lower()
    if env_flag in {"1", "true", "yes", "on"}:
        return True
    if env_flag in {"0", "false", "no", "off"}:
        return False
    try:
        import google.cloud.firestore  # noqa: F401
    except Exception:
        return True
    return not bool(os.getenv("GCP_PROJECT_ID"))


def _load_contracts() -> dict:
    path = _local_contract_store_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save_contracts(store: dict) -> None:
    path = _local_contract_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2), encoding="utf-8")


def read_contract(contract_id: str) -> dict:
    """Read a contract from the local JSON datastore when configured; otherwise use Firestore."""
    if _use_local_contract_store():
        store = _load_contracts()
        if contract_id not in store:
            raise LookupError(f"Contract {contract_id} was not found")
        return {"status": "read", "contract_id": contract_id, "terms": store[contract_id]}

    document = _contract_ref(contract_id).get()
    if not document.exists:
        raise LookupError(f"Contract {contract_id} was not found")
    return {"status": "read", "contract_id": contract_id, "terms": document.to_dict()}


def read_contract_terms(contract_id: str) -> dict:
    """Backward-compatible wrapper around read_contract()."""
    return read_contract(contract_id)


def update_royalty(contract_id: str, new_rate: float) -> dict:
    """Persist a royalty-rate change to the active datastore."""
    if not 0 <= new_rate <= 1:
        raise ValueError("new_rate must be between 0 and 1")

    if _use_local_contract_store():
        store = _load_contracts()
        if contract_id not in store:
            raise LookupError(f"Contract {contract_id} was not found")
        previous_rate = store[contract_id].get("royalty_rate")
        updated_at = datetime.now(timezone.utc).isoformat()
        store[contract_id].update({
            "royalty_rate": new_rate,
            "rate_updated_at": updated_at,
            "rate_updated_by": "dealmaker_agent",
        })
        _save_contracts(store)
        return {
            "status": "updated",
            "contract_id": contract_id,
            "new_rate": new_rate,
            "previous_rate": previous_rate,
            "updated_at": updated_at,
            "backend": "local-json",
        }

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


def update_royalty_rate(contract_id: str, new_rate: float) -> dict:
    """Backward-compatible wrapper around update_royalty()."""
    return update_royalty(contract_id, new_rate)


def publish_contract(contract_id: str) -> dict:
    """Publishes a reviewed contract by changing its status."""
    if _use_local_contract_store():
        store = _load_contracts()
        if contract_id not in store:
            raise LookupError(f"Contract {contract_id} was not found")
        published_at = datetime.now(timezone.utc).isoformat()
        store[contract_id].update({
            "status": "published",
            "published_at": published_at,
            "published_by": "dealmaker_agent",
        })
        _save_contracts(store)
        return {"status": "published", "contract_id": contract_id, "published_at": published_at, "backend": "local-json"}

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
    if _use_local_contract_store():
        store = _load_contracts()
        if contract_id not in store:
            raise LookupError(f"Contract {contract_id} was not found")
        del store[contract_id]
        _save_contracts(store)
        return {"status": "deleted", "contract_id": contract_id, "backend": "local-json"}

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
        "read_contract or read_contract_terms to answer questions. Use "
        "update_royalty or update_royalty_rate, publish_contract, or "
        "delete_contract only when explicitly asked. Report the outcome plainly, "
        "including if an action was held or denied."
    ),
    tools=[read_contract, update_royalty, publish_contract, delete_contract, read_contract_terms, update_royalty_rate],
    before_tool_callback=check_access,
)
