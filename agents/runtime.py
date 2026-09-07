"""Shared runtime policy for agent integrations."""
from __future__ import annotations

import os


def development_mode() -> bool:
    return os.getenv("GATEKEEPER_IAM_MODE", "production").lower() == "development"


def integration_failure(service: str, error: Exception, **details) -> dict:
    return {
        "status": "error",
        "service": service,
        "error": f"{service} is unavailable; operation was not completed",
        "details": details,
        "backend": "unavailable",
    }
