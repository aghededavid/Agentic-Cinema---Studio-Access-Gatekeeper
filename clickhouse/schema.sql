-- Run this once against your ClickHouse Cloud service before seeding
-- synthetic history or running any agent.
--
-- After this, create the two scoped users referenced in .env.example:
--
--   CREATE USER gatekeeper_reader IDENTIFIED WITH sha256_password BY '<password>';
--   GRANT SELECT ON agentic_cinema.access_log TO gatekeeper_reader;
--
--   CREATE USER gatekeeper_writer IDENTIFIED WITH sha256_password BY '<password>';
--   GRANT INSERT ON agentic_cinema.access_log TO gatekeeper_writer;
--
-- Neither user should have anything beyond these single-table grants —
-- that's the actual privilege boundary, since mcp-clickhouse itself only
-- has one global read/write toggle, not table-level scoping. Confirm the
-- exact GRANT syntax against ClickHouse Cloud's current docs; the general
-- shape (CREATE USER / GRANT SELECT|INSERT ON db.table TO user) is
-- standard ClickHouse RBAC, but Cloud-specific details may differ from
-- what's shown here.

CREATE DATABASE IF NOT EXISTS agentic_cinema;

CREATE TABLE IF NOT EXISTS agentic_cinema.access_log
(
    event_time        DateTime64(3) DEFAULT now64(3),
    agent_id          LowCardinality(String),
    agent_project     LowCardinality(String),
    resource_type     LowCardinality(String),
    resource_id       String,
    resource_project  LowCardinality(String),
    action            LowCardinality(String),
    decision          LowCardinality(String),
    decision_source   LowCardinality(String),
    execution_status  LowCardinality(String),
    risk_score        Float32,
    risk_reasons      Array(String),
    request_id        String
)
ENGINE = MergeTree
ORDER BY (agent_id, event_time);
