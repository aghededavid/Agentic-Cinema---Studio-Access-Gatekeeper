"""Deterministic risk heuristic for the gatekeeper.

Deliberately not ML-based. A heuristic you can explain in one sentence per
rule is far more reliable to demo live (or on tape) than a model that might
behave unpredictably on camera — see the README for the fuller reasoning.
Swap this out for something learned later if you want to; the interface
(history in, AccessDecision out) doesn't change.
"""
from datetime import datetime, timedelta, timezone

from .models import AccessDecision, RiskFactor
from .scenario_config import AGENT_HOME_PROJECT, SENSITIVE_RESOURCE_TYPES


def _parse_event_time(value):
    """Normalize a ClickHouse or ISO-8601 event timestamp into UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        if not raw:
            return None
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _risk_score_from_factors(factors: list[RiskFactor]) -> float:
    return min(1.0, max(0.0, sum(f.points for f in factors) / 100.0))


def _frequency_signal(history: list[dict], resource_type: str, resource_project: str, action: str):
    """Flag sharp hourly spikes relative to the agent's own historical rate."""
    same_pattern = [
        row for row in history
        if row.get("resource_type") == resource_type
        and row.get("resource_project") == resource_project
        and row.get("action") == action
    ]
    if len(same_pattern) < 3:
        return None

    timestamps = [
        _parse_event_time(row.get("event_time"))
        if row.get("event_time") is not None
        else _parse_event_time(row.get("last_seen"))
        for row in same_pattern
    ]
    timestamps = [ts for ts in timestamps if ts is not None]
    if len(timestamps) < 3:
        return None

    timestamps.sort()
    newest = max(timestamps)
    recent_window_start = newest - timedelta(hours=1)
    recent_count = sum(1 for ts in timestamps if ts >= recent_window_start)
    older_timestamps = [ts for ts in timestamps if ts < recent_window_start]
    if recent_count < 3 or not older_timestamps:
        return None

    historical_span_hours = max((newest - older_timestamps[0]).total_seconds() / 3600.0, 1.0)
    historical_rate = len(older_timestamps) / historical_span_hours
    recent_rate = recent_count / 1.0
    multiplier = recent_rate / max(historical_rate, 0.01)

    if multiplier < 3.0:
        return None

    points = min(35, int(multiplier * 10))
    return RiskFactor(
        "Frequency deviation",
        points,
        f"Recent rate is {recent_rate:.1f}/hour vs {historical_rate:.1f}/hour baseline ({multiplier:.1f}x normal)",
    )


def _recency_signal(history: list[dict], resource_type: str, resource_project: str, action: str):
    """Downweight stale behavior: older activity should matter less than fresh activity."""
    matching = [
        row for row in history
        if row.get("resource_type") == resource_type
        and row.get("resource_project") == resource_project
        and row.get("action") == action
    ]
    if not matching:
        return None

    timestamps = [
        _parse_event_time(row.get("event_time"))
        if row.get("event_time") is not None
        else _parse_event_time(row.get("last_seen"))
        for row in matching
    ]
    timestamps = [ts for ts in timestamps if ts is not None]
    if not timestamps:
        return None

    now = datetime.now(timezone.utc)
    last_seen = max(timestamps)
    age_hours = max((now - last_seen).total_seconds() / 3600.0, 0.0)
    if age_hours < 24:
        return None

    if age_hours > 24 * 180:
        return RiskFactor(
            "Recency",
            18,
            f"Most recent matching behavior was {age_hours / 24:.1f} days ago; the pattern is stale.",
        )

    if age_hours > 24 * 30:
        return RiskFactor(
            "Recency",
            10,
            f"Most recent matching behavior was {age_hours / 24:.1f} days ago; confidence is weaker than recent activity.",
        )

    return None


def _sequence_anomaly(
    history: list[dict],
    resource_type: str,
    action: str,
    sequence_signature: list[dict] | None = None,
):
    """Detect when the action sequence departs from the agent's recent workflow."""
    if sequence_signature:
        canonical_signatures = [
            entry.get("sequence_signature", "")
            for entry in sequence_signature
            if entry.get("sequence_signature")
        ]
        if canonical_signatures:
            seen_steps = []
            for signature in canonical_signatures:
                for step in signature.split("->"):
                    seen_steps.append(step.strip())

            seen_resource_types = {
                step.split("::")[0].strip() for step in seen_steps if "::" in step
            }
            if action in {"publish", "write", "delete"} and resource_type not in seen_resource_types:
                return RiskFactor(
                    "Sequence anomaly",
                    28,
                    f"Usual sequence signature is '{canonical_signatures[0]}' but this request jumps to '{resource_type}' -> '{action}'",
                )

    recent = [
        row for row in history
        if row.get("resource_type") is not None and row.get("action") is not None
    ]
    if len(recent) < 3:
        return None

    recent_sequence = [
        (row.get("resource_type"), row.get("action")) for row in sorted(
            recent,
            key=lambda row: _parse_event_time(row.get("event_time")) or datetime.min.replace(tzinfo=timezone.utc),
        )[-6:]
    ]
    recent_resource_types = [resource for resource, _ in recent_sequence]
    if action in {"publish", "write", "delete"} and resource_type not in recent_resource_types and recent_resource_types:
        return RiskFactor(
            "Sequence anomaly",
            28,
            f"Recent sequence used {recent_sequence} but this request changes to '{resource_type}' -> '{action}'",
        )
    return None


def evaluate_risk(
    agent_id: str,
    resource_type: str,
    resource_id: str,
    resource_project: str,
    action: str,
    history: list[dict],
    sequence_signature: list[dict] | None = None,
) -> AccessDecision:
    """Scores one access request against an agent's own recent history.

    `history` is the list of past access_log rows for this agent, as
    returned by gatekeeper.clickhouse_mcp.query_recent_activity — each row
    is expected to have at least resource_type, resource_project, and
    action keys.
    """
    home_project = AGENT_HOME_PROJECT.get(agent_id)
    cross_project = home_project is not None and resource_project != home_project

    frequency_factor = _frequency_signal(history, resource_type, resource_project, action)
    recency_factor = _recency_signal(history, resource_type, resource_project, action)
    sequence_factor = _sequence_anomaly(
        history=history,
        resource_type=resource_type,
        action=action,
        sequence_signature=sequence_signature,
    )

    if action == "delete":
        return AccessDecision(
            outcome="deny",
            risk_score=1.0,
            reasons=["Contract deletion is never permitted by the autonomous agent policy"],
            factors=[RiskFactor("Policy hard block", 100, "Autonomous agents cannot delete contracts")],
        )

    seen_resource_type = any(
        h.get("resource_type") == resource_type and h.get("resource_project") == resource_project
        for h in history
    )
    seen_action_on_type = any(
        h.get("resource_type") == resource_type and h.get("action") == action
        for h in history
    )

    # Hard block: this agent has never touched this resource type in this
    # project, the project isn't its home project, and the resource type is
    # sensitive enough that "first time" + "wrong project" isn't worth a
    # human review round-trip — it's just denied.
    if cross_project and resource_type in SENSITIVE_RESOURCE_TYPES and not seen_resource_type:
        factors = [
            RiskFactor("First-time tool", 25, f"No prior '{action}' on this resource type"),
            RiskFactor("Sensitive resource", 20, f"'{resource_type}' is protected"),
            RiskFactor("Cross-department access", 18, f"Home: {home_project}; request: {resource_project}"),
            RiskFactor("Novel resource", 20, "No prior resource/project combination"),
            RiskFactor("Missing baseline", 12, "Behavior has no established precedent"),
        ]
        if frequency_factor:
            factors.append(frequency_factor)
        if recency_factor:
            factors.append(recency_factor)
        if sequence_factor:
            factors.append(sequence_factor)
        return AccessDecision(
            outcome="deny",
            risk_score=_risk_score_from_factors(factors),
            reasons=[f.evidence for f in factors],
            factors=factors,
        )

    # Step-up: the agent knows this resource type in this project, but has
    # never performed this specific action on it before (e.g. first-ever
    # write where only reads have happened previously). Plausibly
    # legitimate, but a genuine behavior change — hold for human approval
    # rather than silently allow or reflexively block.
    if seen_resource_type and not seen_action_on_type:
        factors = [
            RiskFactor("First-time tool", 25, f"No prior '{action}' on '{resource_type}'"),
            RiskFactor("Sensitive resource", 20, f"'{resource_type}' is protected") if resource_type in SENSITIVE_RESOURCE_TYPES else RiskFactor("Scope change", 15, "Action changes the established pattern"),
            RiskFactor("Consequential mutation", 15, f"'{action}' changes contract state"),
        ]
        if frequency_factor:
            factors.append(frequency_factor)
        if recency_factor:
            factors.append(recency_factor)
        if sequence_factor:
            factors.append(sequence_factor)
        return AccessDecision(
            outcome="step_up",
            risk_score=_risk_score_from_factors(factors),
            reasons=[f.evidence for f in factors],
            factors=factors,
        )

    # Step-up: novel resource/project combination, but not flagged as an
    # automatic hard block above (either not cross-project, or not a
    # sensitive resource type).
    if cross_project or not seen_resource_type:
        factors = [
            RiskFactor("First-time tool", 25, f"No prior '{action}' on this resource type"),
            RiskFactor("Novel resource", 20, "No prior resource/project combination"),
            RiskFactor("Cross-department access", 18, f"Home: {home_project}; request: {resource_project}") if cross_project else RiskFactor("Scope change", 5, "New in-scope resource"),
        ]
        if frequency_factor:
            factors.append(frequency_factor)
        if recency_factor:
            factors.append(recency_factor)
        if sequence_factor:
            factors.append(sequence_factor)
        return AccessDecision(
            outcome="step_up",
            risk_score=_risk_score_from_factors(factors),
            reasons=[f.evidence for f in factors],
            factors=factors,
        )

    # Established pattern: same project, same resource type, same action
    # this agent has performed before.
    factors = [RiskFactor("Established baseline", 5, f"Repeated '{action}' on '{resource_type}'")]
    if recency_factor:
        factors.append(recency_factor)
    if frequency_factor:
        factors.append(frequency_factor)
    if sequence_factor:
        factors.append(sequence_factor)

    if frequency_factor or sequence_factor:
        return AccessDecision(
            outcome="step_up",
            risk_score=_risk_score_from_factors(factors),
            reasons=[f.evidence for f in factors],
            factors=factors,
        )

    return AccessDecision(
        outcome="allow",
        risk_score=_risk_score_from_factors(factors),
        reasons=[f"{agent_id} has an established pattern of '{action}' on '{resource_type}' in '{resource_project}'"],
        factors=factors,
    )
