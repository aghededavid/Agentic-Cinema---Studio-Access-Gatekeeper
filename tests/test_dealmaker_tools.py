import sys
from types import ModuleType
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agents import dealmaker_agent


class FakeDocument:
    def __init__(self, data=None):
        self.data = data
        self.updated = None
        self.deleted = False

    @property
    def exists(self):
        return self.data is not None and not self.deleted

    def to_dict(self):
        return self.data.copy()

    def get(self):
        return self

    def update(self, values):
        self.data.update(values)
        self.updated = values

    def delete(self):
        self.deleted = True


@pytest.fixture
def firestore_client(monkeypatch):
    document = FakeDocument({
        "title": "Project Atlas EU distribution",
        "royalty_rate": 0.12,
        "status": "draft",
    })
    client = Mock()
    client.collection.return_value.document.return_value = document
    firestore_module = SimpleNamespace(Client=Mock(return_value=client))
    cloud_module = ModuleType("google.cloud")
    cloud_module.firestore = firestore_module
    monkeypatch.setitem(sys.modules, "google.cloud", cloud_module)
    monkeypatch.setitem(sys.modules, "google.cloud.firestore", firestore_module)
    monkeypatch.setenv("GCP_PROJECT_ID", "studio-project")
    return document


def test_read_contract_returns_firestore_document(firestore_client):
    result = dealmaker_agent.read_contract_terms("atlas-dist-eu-2027")

    assert result["status"] == "read"
    assert result["terms"]["royalty_rate"] == 0.12


def test_update_royalty_rate_persists_real_change(firestore_client):
    result = dealmaker_agent.update_royalty_rate("atlas-dist-eu-2027", 0.15)

    assert result["previous_rate"] == 0.12
    assert result["new_rate"] == 0.15
    assert firestore_client.updated["royalty_rate"] == 0.15


def test_publish_contract_persists_published_state(firestore_client):
    result = dealmaker_agent.publish_contract("atlas-dist-eu-2027")

    assert result["status"] == "published"
    assert firestore_client.updated["status"] == "published"


def test_delete_contract_is_blocked_before_tool_execution():
    from gatekeeper.risk_engine import evaluate_risk

    decision = evaluate_risk(
        agent_id="dealmaker_agent",
        resource_type="rights_contract",
        resource_id="atlas-dist-eu-2027",
        resource_project="project-atlas",
        action="delete",
        history=[],
    )

    assert decision.outcome == "deny"
    assert decision.risk_score == 1.0