"""Shared data types for the gatekeeper."""
from dataclasses import dataclass, field
from typing import Literal

Outcome = Literal["allow", "step_up", "deny"]


@dataclass
class RiskFactor:
    label: str
    points: int
    evidence: str


@dataclass
class AccessDecision:
    outcome: Outcome
    risk_score: float
    reasons: list[str] = field(default_factory=list)
    factors: list[RiskFactor] = field(default_factory=list)
