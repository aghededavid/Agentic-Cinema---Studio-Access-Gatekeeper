"""Small local audit store shared by deterministic demos and the dashboard."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def simulation_log_path() -> Path:
    configured = os.getenv("GATEKEEPER_SIMULATION_LOG_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parent / "mnt" / "user-data" / "outputs" / "agentic-cinema-gatekeeper" / "simulation_access_log.json"


def append_simulation_log(row: dict) -> None:
    path = simulation_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = read_simulation_logs()
    rows.append({**row, "event_time": row.get("event_time") or datetime.now(timezone.utc).isoformat()})
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


def read_simulation_logs() -> list[dict]:
    path = simulation_log_path()
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return payload if isinstance(payload, list) else []
