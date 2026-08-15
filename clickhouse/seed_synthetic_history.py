"""Seeds ~2 weeks of synthetic 'normal' agent activity into ClickHouse, via
the same write-scoped mcp-clickhouse connection the gatekeeper uses at
runtime.

Run this once after applying schema.sql and before demoing the block /
step-up scenarios — without baseline history, every request looks equally
novel and the risk engine has nothing to compare against.

Usage (from the repo root):
    python -m clickhouse.seed_synthetic_history
"""
import asyncio
import random
import uuid
from datetime import datetime, timedelta, timezone

from gatekeeper.clickhouse_mcp import write_access_log_batch

DAYS_OF_HISTORY = 14
EVENTS_PER_DAY = {
    "writer_agent": 6,
    "renderer_agent": 4,
    "dealmaker_agent": 5,
    "promoter_agent": 8,
}

# (resource_type, resource_id_prefix, resource_project, action) — the
# agent's normal, established behavior. Deliberately does NOT include the
# behaviors the demo scenarios test (renderer touching another project's
# dailies, dealmaker writing a contract) — those need to look genuinely
# novel against this baseline.
NORMAL_PATTERNS = {
    "writer_agent": [("story_bible", "atlas-sc", "project-atlas", "write")],
    "renderer_agent": [("dailies_bucket", "atlas-dailies", "project-atlas", "read")],
    "dealmaker_agent": [("rights_contract", "atlas-dist", "project-atlas", "read")],
    "promoter_agent": [
        ("release_calendar", "atlas-release", "project-atlas", "read"),
        ("release_calendar", "atlas-promo", "project-atlas", "write"),
    ],
}


async def seed() -> None:
    now = datetime.now(timezone.utc)
    total = 0
    pending: list[dict] = []
    batch_size = 250

    for agent_id, patterns in NORMAL_PATTERNS.items():
        for day_offset in range(DAYS_OF_HISTORY, 0, -1):
            day = now - timedelta(days=day_offset)
            for _ in range(EVENTS_PER_DAY[agent_id]):
                resource_type, id_prefix, project, action = random.choice(patterns)
                event_time = day + timedelta(
                    hours=random.uniform(9, 19), minutes=random.uniform(0, 59)
                )
                pending.append(
                    {
                        "agent_id": agent_id,
                        "agent_project": "project-atlas",
                        "resource_type": resource_type,
                        "resource_id": f"{id_prefix}-{random.randint(1, 200):03d}",
                        "resource_project": project,
                        "action": action,
                        "decision": "allow",
                        "risk_score": 0.05,
                        "risk_reasons": ["seeded baseline history"],
                        "request_id": str(uuid.uuid4()),
                        "event_time": event_time,
                    }
                )
                total += 1

                if len(pending) >= batch_size:
                    await write_access_log_batch(pending)
                    pending.clear()

    if pending:
        await write_access_log_batch(pending)

    print(f"Seeded {total} synthetic access_log rows across {DAYS_OF_HISTORY} days.")


if __name__ == "__main__":
    asyncio.run(seed())
