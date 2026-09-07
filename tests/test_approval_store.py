import importlib


def test_approval_store_survives_new_connections(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEKEEPER_APPROVALS_PATH", str(tmp_path / "approvals.sqlite3"))
    store = importlib.import_module("gatekeeper.approval_store")
    request_id = "req-persistent-test"
    created = store.create(
        request_id,
        agent_id="dealmaker_agent",
        action="write",
        tool_name="update_royalty_rate",
        args={"contract_id": "atlas-dist-eu-2027", "new_rate": 0.15},
        decision={"risk_score": 0.5, "resource_type": "rights_contract", "resource_project": "project-atlas"},
        created_at="2026-09-07T10:00:00+00:00",
        expires_at="2099-09-07T10:15:00+00:00",
    )

    assert created["status"] == "pending"
    reloaded = importlib.reload(store)
    pending = reloaded.pending()
    assert pending[0]["request_id"] == request_id
    assert reloaded.decide(request_id, status="approved", approver="admin")["status"] == "approved"
    assert reloaded.claim_execution(request_id)["status"] == "executing"


def test_approval_store_expiry_blocks_decision(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEKEEPER_APPROVALS_PATH", str(tmp_path / "approvals.sqlite3"))
    store = importlib.import_module("gatekeeper.approval_store")
    store.create(
        "req-expired-test",
        agent_id="dealmaker_agent",
        action="write",
        tool_name="update_royalty_rate",
        args={},
        decision={},
        created_at="2020-01-01T00:00:00+00:00",
        expires_at="2020-01-01T00:15:00+00:00",
    )

    assert store.decide("req-expired-test", status="approved", approver="admin")["status"] == "expired"
