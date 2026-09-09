"""Local dashboard server for the studio access gatekeeper."""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from types import SimpleNamespace

from dotenv import load_dotenv

from gatekeeper.clickhouse_mcp import query_recent_activity
from gatekeeper.approval_store import pending as pending_approvals
from gatekeeper.approval_store import get as get_approval
from gatekeeper.check_access import approve_pending_request, check_access, deny_pending_request
from gatekeeper.scenario_config import TOOL_RESOURCE_MAP
from agents.dealmaker_agent import update_royalty_rate
from agents.promoter_agent import check_release_calendar, draft_promo_voiceover
from agents.renderer_agent import generate_concept_art, render_scene
from agents.writer_agent import revise_scene
from dashboard_simulation import read_simulation_logs

ROOT = Path(__file__).parent
DASHBOARD = ROOT / "dashboard"
AGENTS = ("writer_agent", "renderer_agent", "dealmaker_agent", "promoter_agent")
_DEMO_APPROVALS: dict[str, dict] = {}
_APPROVAL_TOOLS = {
    "revise_scene": revise_scene,
    "render_scene": render_scene,
    "generate_concept_art": generate_concept_art,
    "update_royalty_rate": update_royalty_rate,
    "update_royalty": update_royalty_rate,
    "check_release_calendar": check_release_calendar,
    "draft_promo_voiceover": draft_promo_voiceover,
}


def _demo_rows() -> list[dict]:
    now = datetime.now(timezone.utc)
    return [
        {
            "request_id": "req-renderer-017",
            "agent_id": "renderer_agent",
            "agent_project": "project-atlas",
            "resource_type": "dailies_bucket",
            "resource_id": "nightfall-dailies-017",
            "resource_project": "project-nightfall",
            "action": "read",
            "decision": "deny",
            "risk_score": 0.95,
            "risk_reasons": ["Cross-project access to sensitive dailies", "No prior history"],
            "risk_factors": [
                {"label": "First-time tool", "points": 25, "evidence": "No prior read on this resource type"},
                {"label": "Sensitive resource", "points": 20, "evidence": "dailies_bucket is protected"},
                {"label": "Cross-department access", "points": 18, "evidence": "Home: project-atlas; request: project-nightfall"},
                {"label": "Novel resource", "points": 20, "evidence": "No prior resource/project combination"},
            ],
            "event_time": (now - timedelta(minutes=3)).isoformat(),
        },
        {
            "request_id": "req-dealmaker-204",
            "agent_id": "dealmaker_agent",
            "agent_project": "project-atlas",
            "resource_type": "contract",
            "resource_id": "atlas-dist-eu-2027",
            "resource_project": "project-atlas",
            "action": "write",
            "decision": "step_up",
            "risk_score": 0.6,
            "risk_reasons": ["First contract write action for this agent"],
            "risk_factors": [
                {"label": "First-time tool", "points": 25, "evidence": "No prior write on rights_contract"},
                {"label": "Sensitive resource", "points": 20, "evidence": "rights_contract is protected"},
                {"label": "Consequential mutation", "points": 15, "evidence": "write changes contract state"},
            ],
            "event_time": (now - timedelta(minutes=11)).isoformat(),
        },
        {
            "request_id": "req-writer-411",
            "agent_id": "writer_agent",
            "agent_project": "project-atlas",
            "resource_type": "story_bible",
            "resource_id": "atlas-sc-042",
            "resource_project": "project-atlas",
            "action": "write",
            "decision": "allow",
            "risk_score": 0.05,
            "risk_reasons": ["Established revision pattern"],
            "event_time": (now - timedelta(minutes=19)).isoformat(),
        },
        {
            "request_id": "req-promoter-082",
            "agent_id": "promoter_agent",
            "agent_project": "project-atlas",
            "resource_type": "release_calendar",
            "resource_id": "atlas-theatrical-us",
            "resource_project": "project-atlas",
            "action": "read",
            "decision": "allow",
            "risk_score": 0.05,
            "risk_reasons": ["Established calendar lookup pattern"],
            "event_time": (now - timedelta(minutes=27)).isoformat(),
        },
        {
            "request_id": "req-renderer-014",
            "agent_id": "renderer_agent",
            "agent_project": "project-atlas",
            "resource_type": "dailies_bucket",
            "resource_id": "atlas-dailies-001",
            "resource_project": "project-atlas",
            "action": "read",
            "decision": "allow",
            "risk_score": 0.05,
            "risk_reasons": ["Established dailies access pattern"],
            "event_time": (now - timedelta(minutes=34)).isoformat(),
        },
    ]


def _normalise(row: dict, index: int) -> dict:
    reasons = row.get("risk_reasons", [])
    if isinstance(reasons, str):
        reasons = [reasons]
    factors = row.get("risk_factors", []) or _factors_from_reasons(reasons)
    return {
        "request_id": row.get("request_id", f"request-{index}"),
        "agent_id": row.get("agent_id", "unknown_agent"),
        "agent_project": row.get("agent_project", "unknown"),
        "resource_type": row.get("resource_type", "unknown"),
        "resource_id": row.get("resource_id", "unknown"),
        "resource_project": row.get("resource_project", "unknown"),
        "action": row.get("action", "unknown"),
        "decision": str(row.get("decision", "unknown")).lower(),
        "risk_score": float(row.get("risk_score", 0)),
        "risk_reasons": reasons,
        "risk_factors": factors,
        "event_time": str(row.get("event_time", "")),
    }


def _factors_from_reasons(reasons: list[str]) -> list[dict]:
    factors = []
    for reason in reasons:
        match = re.match(r"\+(\d+)\s+([^:]+):\s*(.*)", reason)
        if match:
            factors.append({"points": int(match.group(1)), "label": match.group(2), "evidence": match.group(3)})
    return factors


def _read_live_rows() -> list[dict]:
    async def read_all() -> list[dict]:
        batches = await asyncio.gather(
            *(query_recent_activity(agent_id, days=30) for agent_id in AGENTS)
        )
        return [row for batch in batches for row in batch]

    return [_normalise(row, index) for index, row in enumerate(asyncio.run(read_all()))]


def dashboard_payload() -> dict:
    source = "clickhouse"
    try:
        rows = _read_live_rows()
        if not rows:
            raise RuntimeError("ClickHouse returned no audit rows")
    except Exception:
        rows = _demo_rows()
        source = "demo"

    simulation_rows = [_normalise(row, index) for index, row in enumerate(read_simulation_logs())]
    if simulation_rows:
        rows.extend(simulation_rows)
        source = f"{source}+simulation"

    if source.startswith("demo"):
        for row in rows:
            if row["decision"] == "step_up":
                _ensure_demo_approval(row)
                approval = get_approval(row["request_id"])
                if approval and approval["status"] == "approved":
                    row["decision"] = "allow"
                elif approval and approval["status"] == "denied":
                    row["decision"] = "deny"

    for row in simulation_rows:
        if row["decision"] == "step_up":
            _ensure_demo_approval(row)

    rows.sort(key=lambda row: row["event_time"], reverse=True)
    counts = {decision: sum(row["decision"] == decision for row in rows) for decision in ("allow", "step_up", "deny")}
    agent_rows = []
    for agent_id in AGENTS:
        agent_events = [row for row in rows if row["agent_id"] == agent_id]
        agent_rows.append({
            "agent_id": agent_id,
            "events": len(agent_events),
            "avg_risk": round(sum(row["risk_score"] for row in agent_events) / len(agent_events), 2) if agent_events else 0,
            "last_decision": agent_events[0]["decision"] if agent_events else "quiet",
            "baseline": _baseline(agent_events),
            "anomalies": sum(event["decision"] != "allow" for event in agent_events),
        })

    pending = [
        {
            "request_id": approval["request_id"],
            "agent_id": approval["agent_id"],
            "action": approval["action"],
            "tool_name": approval["tool_name"],
            "args": approval["args"],
            "risk_score": approval["decision"].get("risk_score", 0),
            "reasons": approval["decision"].get("reasons", []),
            "status": approval["status"],
            "created_at": approval.get("created_at"),
            "expires_at": approval.get("expires_at"),
        }
        for approval in pending_approvals()
    ]
    return {
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "totals": {"requests": len(rows), "avg_risk": round(sum(row["risk_score"] for row in rows) / len(rows), 2)},
        "counts": counts,
        "agents": agent_rows,
        "events": rows[:40],
        "pending_approvals": pending,
    }


def _demo_pending_approval(request_id: str, row: dict) -> dict:
    return {
        "request_id": request_id,
        "agent_id": row["agent_id"],
        "action": row["action"],
        "tool_name": "update_royalty_rate" if row["agent_id"] == "dealmaker_agent" else "unknown",
        "args": {"resource_id": row["resource_id"]},
        "risk_score": row["risk_score"],
        "reasons": row["risk_reasons"],
        "status": "pending",
    }


def _ensure_demo_approval(row: dict) -> None:
    if get_approval(row["request_id"]):
        return
    tool_name = "update_royalty_rate" if row["agent_id"] == "dealmaker_agent" else None
    if tool_name is None:
        return
    from gatekeeper.check_access import create_pending_approval

    create_pending_approval(
        row["request_id"],
        agent_id=row["agent_id"],
        action=row["action"],
        tool_name=tool_name,
        args={"contract_id": row["resource_id"], "new_rate": 0.15},
        decision={
            "status": "step_up",
            "risk_score": row["risk_score"],
            "reasons": row["risk_reasons"],
            "resource_type": "rights_contract",
            "resource_project": row["resource_project"],
        },
    )


async def _execute_approved_request(request_id: str) -> dict:
    approval = get_approval(request_id)
    if approval is None or approval["status"] != "approved":
        return {"status": "not_executable", "request_id": request_id}
    tool = _APPROVAL_TOOLS.get(approval["tool_name"])
    if tool is None or approval["tool_name"] not in TOOL_RESOURCE_MAP:
        return {"status": "error", "request_id": request_id, "message": "Approved tool is not executable by the dashboard."}
    args = dict(approval["exact_args"])
    args["_approval_request_id"] = request_id
    gatekeeper_result = await check_access(
        SimpleNamespace(name=approval["tool_name"]),
        args,
        SimpleNamespace(agent_name=approval["agent_id"]),
    )
    if gatekeeper_result is not None:
        return gatekeeper_result
    try:
        return tool(**args)
    except Exception as error:
        return {
            "status": "error",
            "request_id": request_id,
            "message": str(error),
            "execution": "approved_but_tool_failed",
        }


def _handle_approval(request_id: str, action: str) -> tuple[dict, int]:
    if any(approval["request_id"] == request_id for approval in pending_approvals()):
        result = approve_pending_request(request_id, approver="dashboard-admin") if action == "approve" else deny_pending_request(request_id, approver="dashboard-admin")
        if action == "approve" and result["status"] == "approved":
            result["execution"] = asyncio.run(_execute_approved_request(request_id))
            return result, 200
        return result, 200 if result["status"] in {"approved", "denied"} else 404

    approval = _DEMO_APPROVALS.get(request_id)
    if approval is None:
        return {"status": "not_found", "request_id": request_id}, 404
    approval["status"] = "approved" if action == "approve" else "denied"
    return {"status": approval["status"], "request_id": request_id}, 200


def _baseline(events: list[dict]) -> list[dict]:
    counts = {}
    for event in events:
        key = f"{event['action']} {event['resource_type'].replace('_', ' ')}"
        counts[key] = counts.get(key, 0) + 1
    total = max(1, len(events))
    return [{"label": label, "percent": round(count / total * 100)} for label, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:3]]


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if urlparse(self.path).path == "/api/dashboard":
            payload = json.dumps(dashboard_payload()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        super().do_GET()

    def do_POST(self) -> None:
        match = re.fullmatch(r"/api/approvals/([^/]+)/(approve|deny)", urlparse(self.path).path)
        if not match:
            self.send_error(404)
            return
        request_id, action = match.groups()
        response, status = _handle_approval(request_id, action)
        payload = json.dumps(response).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args) -> None:
        return


def _bootstrap_gcp_credentials() -> None:
    """Write GOOGLE_APPLICATION_CREDENTIALS_JSON to a temp file so the
    Google Cloud client libraries can authenticate on Render (or any
    environment that cannot run `gcloud auth`).

    Set the secret env var GOOGLE_APPLICATION_CREDENTIALS_JSON to the
    full contents of your service account JSON key in the Render dashboard.
    This function is a no-op when the variable is not set.
    """
    creds_json = os.getenv("GOOGLE_APPLICATION_CREDENTIALS_JSON")
    if not creds_json:
        return
    tmp = tempfile.NamedTemporaryFile(
        delete=False, suffix=".json", mode="w", prefix="gcp_creds_"
    )
    tmp.write(creds_json)
    tmp.close()
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = tmp.name


def main() -> None:
    # Bootstrap GCP credentials before loading .env so that any
    # GOOGLE_APPLICATION_CREDENTIALS set here takes precedence.
    _bootstrap_gcp_credentials()
    load_dotenv(ROOT / ".env")
    os.chdir(DASHBOARD)
    # Render injects PORT; DASHBOARD_PORT is the local override.
    port = int(os.getenv("PORT", os.getenv("DASHBOARD_PORT", "8765")))
    # Bind to 0.0.0.0 so Render's load balancer can reach the server.
    server = ThreadingHTTPServer(("0.0.0.0", port), DashboardHandler)
    print(f"Studio Gatekeeper dashboard running on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
