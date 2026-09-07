# ClickHouse MCP Setup Guide

## Fixed Command Issue ✅

The `clickhouse_mcp.py` file previously used `command="uvx"` which was incorrect. 

**Verified against official ClickHouse/mcp-clickhouse repo**, the correct command is:
```python
command="uv"
args=["run", "--with", "mcp-clickhouse", "mcp-clickhouse"]
```

This has been corrected in both `_read_server_params()` and `_write_server_params()`.

---

## Environment Setup

### Step 1: Install Dependencies

```bash
# Install uv if you don't have it
pip install uv

# Verify uv is installed and accessible
which uv  # macOS/Linux
where uv  # Windows PowerShell
```

### Step 2: Set Environment Variables

**For read-only connection (risk scoring):**

```bash
export CLICKHOUSE_READ_HOST="your-clickhouse-host"
export CLICKHOUSE_READ_USER="read_user"
export CLICKHOUSE_READ_PASSWORD="read_password"
```

**For write connection (audit logging):**

```bash
export CLICKHOUSE_WRITE_HOST="your-clickhouse-host"
export CLICKHOUSE_WRITE_USER="write_user"  
export CLICKHOUSE_WRITE_PASSWORD="write_password"
export CLICKHOUSE_DATABASE="agentic_cinema"
```

**For local development with Docker:**

```bash
export CLICKHOUSE_READ_HOST="localhost"
export CLICKHOUSE_READ_USER="default"
export CLICKHOUSE_READ_PASSWORD="clickhouse"
export CLICKHOUSE_WRITE_HOST="localhost"
export CLICKHOUSE_WRITE_USER="default"
export CLICKHOUSE_WRITE_PASSWORD="clickhouse"
export CLICKHOUSE_DATABASE="agentic_cinema"
```

**For ClickHouse Cloud:**

```bash
export CLICKHOUSE_READ_HOST="your-instance.clickhouse.cloud"
export CLICKHOUSE_READ_USER="default"
export CLICKHOUSE_READ_PASSWORD="your-cloud-password"
export CLICKHOUSE_WRITE_HOST="your-instance.clickhouse.cloud"
export CLICKHOUSE_WRITE_USER="default"
export CLICKHOUSE_WRITE_PASSWORD="your-cloud-password"
export CLICKHOUSE_DATABASE="agentic_cinema"
```

### Step 3: Create ClickHouse Database & Table

Run these commands against your ClickHouse instance:

```sql
-- Create the database if it doesn't exist
CREATE DATABASE IF NOT EXISTS agentic_cinema;

-- Create the access_log table
CREATE TABLE IF NOT EXISTS agentic_cinema.access_log (
    agent_id String,
    agent_project String,
    resource_type String,
    resource_id String,
    resource_project String,
    action String,
    decision String,
    risk_score Float64,
    risk_reasons Array(String),
    request_id String,
    event_time DateTime64(3) DEFAULT now64(3),
    decision_source LowCardinality(String),
    execution_status LowCardinality(String)
) ENGINE = MergeTree()
  ORDER BY (agent_id, event_time);

-- GRANT read-only access to read_user
GRANT SELECT ON agentic_cinema.access_log TO read_user;

-- GRANT insert-only access to write_user  
GRANT INSERT ON agentic_cinema.access_log TO write_user;
```

---

## End-to-End Testing

The `tests/test_clickhouse_e2e.py` module verifies both connections. Run it after setting environment variables:

```bash
python -m pytest -q tests/test_clickhouse_e2e.py
```

This tests:
1. **Read connection**: Queries recent activity from `access_log`
2. **Write connection**: Inserts a test record into `access_log`
3. **Verification**: Re-reads the written data to confirm end-to-end integrity

---

## Alternative Installation Methods

If `uv` isn't available, you can also run mcp-clickhouse with:

### Using Python directly (after pip install):

```python
StdioServerParameters(
    command="python3",
    args=["-m", "mcp_clickhouse.main"],
    env={...}
)
```

Install: `pip install mcp-clickhouse`

### Using the console script directly:

```python
StdioServerParameters(
    command="mcp-clickhouse",
    args=[],
    env={...}
)
```

Install: `pip install mcp-clickhouse`

---

## Troubleshooting

### Connection Fails: "Port 9000 is for clickhouse-client program"

You're pointed at ClickHouse's native TCP protocol port (`9000` or `9440`), not the HTTP interface.

**Fix**: Use port `8123` (plain HTTP) or `8443` (HTTPS), not `9000`/`9440`.

### Permission Denied Writing to access_log

The write user doesn't have INSERT permissions.

**Fix**: Verify GRANT statement:
```sql
GRANT INSERT ON agentic_cinema.access_log TO write_user;
```

### Read Returns Empty History

Either the table is empty, or the SELECT time window needs adjustment. Check manually:

```sql
SELECT COUNT(*) FROM agentic_cinema.access_log;
```

### "CLICKHOUSE_ALLOW_WRITE_ACCESS" Not Recognized

Your version of mcp-clickhouse is too old. Upgrade with:

```bash
pip install --upgrade mcp-clickhouse
```

---

## Key Configuration Notes

- **CLICKHOUSE_SECURE**: 
  - Local Docker: `false` (uses HTTP port 8123)
  - ClickHouse Cloud: `true` (uses HTTPS port 8443)
  
- **CLICKHOUSE_VERIFY**: 
  - Defaults to `true`
  - Set to `false` only for self-signed certs in dev (not production)

- **CLICKHOUSE_ALLOW_WRITE_ACCESS**:
  - Read connection: omit (defaults to read-only)
  - Write connection: set to `"true"`

- **Privilege Isolation**:
  - MCP config sets the default behavior
  - Real boundary comes from ClickHouse GRANT statements
  - Write user should only have INSERT on `access_log`

---

## File Structure

```
clickhouse_mcp.py          # Main module with read/write connections
tests/test_clickhouse_e2e.py # End-to-end test module
CLICKHOUSE_SETUP.md        # This file
```
