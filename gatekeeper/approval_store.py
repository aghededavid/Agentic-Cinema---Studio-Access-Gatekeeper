"""Persistent, cross-process storage for human approval requests."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_TTL_SECONDS = 15 * 60


def _path() -> Path:
    configured = os.getenv("GATEKEEPER_APPROVALS_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parents[1] / "mnt" / "user-data" / "outputs" / "agentic-cinema-gatekeeper" / "approvals.sqlite3"


def _connect() -> sqlite3.Connection:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """CREATE TABLE IF NOT EXISTS approvals (
            request_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            action TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            exact_args TEXT NOT NULL,
            decision TEXT NOT NULL,
            status TEXT NOT NULL,
            approver TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )"""
    )
    connection.commit()
    return connection


def _decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    approval = dict(row)
    approval["exact_args"] = json.loads(approval["exact_args"])
    approval["decision"] = json.loads(approval["decision"])
    approval["args"] = dict(approval["exact_args"])
    approval["approved"] = approval["status"] == "approved"
    return approval


def create(request_id: str, *, agent_id: str, action: str, tool_name: str, args: dict, decision: dict, created_at: str, expires_at: str) -> dict:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO approvals (request_id, agent_id, action, tool_name, exact_args, decision, status, approver, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?)",
            (request_id, agent_id, action, tool_name, json.dumps(args, sort_keys=True), json.dumps(decision, sort_keys=True), created_at, expires_at),
        )
        row = connection.execute("SELECT * FROM approvals WHERE request_id = ?", (request_id,)).fetchone()
    return _decode(row)  # type: ignore[return-value]


def get(request_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM approvals WHERE request_id = ?", (request_id,)).fetchone()
    return _decode(row)


def pending() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        connection.execute("UPDATE approvals SET status = 'expired' WHERE status = 'pending' AND expires_at <= ?", (now,))
        rows = connection.execute("SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at DESC").fetchall()
        connection.commit()
    return [_decode(row) for row in rows]  # type: ignore[misc]


def decide(request_id: str, *, status: str, approver: str) -> dict[str, Any]:
    if status not in {"approved", "denied"}:
        raise ValueError("status must be approved or denied")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as connection:
        connection.execute("UPDATE approvals SET status = 'expired' WHERE request_id = ? AND status = 'pending' AND expires_at <= ?", (request_id, now))
        cursor = connection.execute(
            "UPDATE approvals SET status = ?, approver = ? WHERE request_id = ? AND status = 'pending'",
            (status, approver.strip(), request_id),
        )
        row = connection.execute("SELECT * FROM approvals WHERE request_id = ?", (request_id,)).fetchone()
        connection.commit()
    approval = _decode(row)
    if approval is None:
        return {"status": "not_found", "request_id": request_id}
    if cursor.rowcount == 0:
        return {"status": approval["status"], "request_id": request_id}
    return {"status": status, "request_id": request_id, "agent_id": approval["agent_id"], "tool_name": approval["tool_name"], "approver": approver.strip()}


def claim_execution(request_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        cursor = connection.execute("UPDATE approvals SET status = 'executing' WHERE request_id = ? AND status = 'approved'", (request_id,))
        row = connection.execute("SELECT * FROM approvals WHERE request_id = ?", (request_id,)).fetchone()
        connection.commit()
    if cursor.rowcount == 0:
        return None
    return _decode(row)
