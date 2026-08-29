"""Backward-compatible import alias for the gatekeeper ClickHouse client."""
import sys

from gatekeeper import clickhouse_mcp as _implementation

sys.modules[__name__] = _implementation