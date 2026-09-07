# ClickHouse MCP Quick Start Guide

## 🚀 TL;DR - Setup in 5 Minutes

### Step 1: Configure Environment Variables

**For ClickHouse Cloud:**
```bash
export CLICKHOUSE_READ_HOST="your-instance.clickhouse.cloud"
export CLICKHOUSE_READ_USER="default"
export CLICKHOUSE_READ_PASSWORD="your-password"
export CLICKHOUSE_WRITE_HOST="your-instance.clickhouse.cloud"
export CLICKHOUSE_WRITE_USER="default"
export CLICKHOUSE_WRITE_PASSWORD="your-password"
export CLICKHOUSE_DATABASE="agentic_cinema"
```

**Or use the interactive setup wizard:**
```bash
python setup_clickhouse_config.py
```

### Step 2: Create Database Schema

Run these SQL commands against your ClickHouse instance:

```sql
CREATE DATABASE IF NOT EXISTS agentic_cinema;

CREATE TABLE IF NOT EXISTS agentic_cinema.access_log (
    event_time DateTime64(3) DEFAULT now64(3),
    agent_id String,
    agent_project String,
    resource_type String,
    resource_id String,
    resource_project String,
    action String,
    decision_source String,
    execution_status String,
    decision String,
    risk_score Float64,
    risk_reasons Array(String),
    request_id String
) ENGINE = MergeTree()
  ORDER BY (agent_id, event_time);
```

### Step 3: Verify Connection Works

```bash
python -m pytest -q tests/test_clickhouse_e2e.py
```

Expected output is a passing pytest result. These tests require configured
ClickHouse credentials; the rest of the project tests do not require a live
database.

---

## 📋 What Was Fixed

### The `uvx` Bug

**Before (❌ Wrong):**
```python
def _read_server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command="uvx",  # ← WRONG!
        args=["mcp-clickhouse"],
        ...
    )
```

**After (✅ Correct):**
```python
def _read_server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command="uv",
        args=["run", "--with", "mcp-clickhouse", "mcp-clickhouse"],  # ✓ Verified
        ...
    )
```

The correction was **verified against the official ClickHouse/mcp-clickhouse repository README** here:
https://github.com/ClickHouse/mcp-clickhouse

---

## 🔧 Configuration Details

### Environment Variables Explained

| Variable | Purpose | Example |
|----------|---------|---------|
| `CLICKHOUSE_READ_HOST` | Read connection hostname | `your-instance.clickhouse.cloud` |
| `CLICKHOUSE_READ_USER` | Read-only user | `default` or `read_user` |
| `CLICKHOUSE_READ_PASSWORD` | Read user password | |
| `CLICKHOUSE_WRITE_HOST` | Write connection hostname | Usually same as READ |
| `CLICKHOUSE_WRITE_USER` | Write user (INSERT only) | `default` or `write_user` |
| `CLICKHOUSE_WRITE_PASSWORD` | Write user password | |
| `CLICKHOUSE_DATABASE` | Default database | `agentic_cinema` |

### Two Connections Architecture

```
┌─────────────────────────────────────────┐
│       clickhouse_mcp.py                 │
├─────────────────────────────────────────┤
│                                         │
│  ┌──────────────────┐                   │
│  │ READ Connection  │                   │
│  │ • read_user      │ ──────► ClickHouse
│  │ • SELECT only    │  (Risk scoring)
│  │ • query_recent_  │
│  │   activity()     │
│  └──────────────────┘
│                                         │
│  ┌──────────────────┐                   │
│  │ WRITE Connection │                   │
│  │ • write_user     │ ──────► ClickHouse
│  │ • INSERT only    │  (Audit logging)
│  │ • write_access_  │
│  │   log()          │
│  └──────────────────┘
│                                         │
└─────────────────────────────────────────┘
```

### Privilege Boundary

The real security boundary is in **ClickHouse GRANT statements**, not MCP config:

```sql
-- READ user: SELECT only
GRANT SELECT ON agentic_cinema.access_log TO read_user;

-- WRITE user: INSERT only
GRANT INSERT ON agentic_cinema.access_log TO write_user;
```

MCP's `CLICKHOUSE_ALLOW_WRITE_ACCESS` is just a default behavior flag—the database enforces the actual permissions.

---

## 🧪 End-to-End Testing

The `tests/test_clickhouse_e2e.py` module runs three tests:

### Test 1: READ Connection ✓
```
Querying recent activity...
✓ READ connection successful!
  Returned 5 rows
```

### Test 2: WRITE Connection ✓
```
Writing test record...
✓ WRITE connection successful!
  Inserted record with request_id: abc123...
```

### Test 3: END-TO-END Integrity ✓
```
Querying for newly written record...
✓ END-TO-END integrity verified!
  Newly written data is visible via READ connection
```

---

## 🐛 Troubleshooting

### "Connection refused" or "Unable to connect"

**Cause:** Wrong hostname or port
- Check hostname is reachable: `ping your-instance.clickhouse.cloud`
- For ClickHouse Cloud, use HTTPS (port 8443)
- For local Docker, use `localhost:8123` (HTTP)

**Fix:**
```bash
# ClickHouse Cloud
export CLICKHOUSE_READ_HOST="your-instance.clickhouse.cloud"

# Local Docker
export CLICKHOUSE_READ_HOST="localhost"
```

### "Port 9000 is for clickhouse-client program"

**Cause:** You're pointing at the native TCP port (9000/9440) instead of HTTP (8123/8443)

**Fix:** Update to correct HTTP port
```bash
# WRONG - native protocol
CLICKHOUSE_READ_HOST="your-host:9000"

# RIGHT - HTTP protocol
CLICKHOUSE_READ_HOST="your-host:8443"  # or :8123 for plain HTTP
```

### "Authentication failed" or "Invalid user/password"

**Cause:** Wrong credentials

**Fix:** Verify credentials in ClickHouse Cloud console and re-export:
```bash
python setup_clickhouse_config.py
```

### Write test fails but read test passes

**Cause:** Write user doesn't have INSERT permission

**Fix:** Verify GRANT statement:
```sql
GRANT INSERT ON agentic_cinema.access_log TO write_user;
```

### "Table access_log not found"

**Cause:** Table doesn't exist in database

**Fix:** Create the schema (see Step 2 above)

---

## 📁 File Structure

```
agentic_cinema/
├── clickhouse_mcp.py                 # ✅ FIXED: uvx → uv command
├── tests/test_clickhouse_e2e.py      # 🧪 End-to-end test suite
├── setup_clickhouse_config.py        # 🔧 Interactive setup wizard
├── CLICKHOUSE_SETUP.md               # 📖 Detailed setup guide
└── CLICKHOUSE_QUICK_START.md         # ← You are here
```

---

## ✅ Production Checklist

- [ ] Environment variables configured
- [ ] Database and table created
- [ ] GRANT statements applied to users
- [ ] `python -m pytest -q tests/test_clickhouse_e2e.py` passes all 3 tests
- [ ] Backup plan for ClickHouse downtime
- [ ] Monitoring configured for `access_log` table growth
- [ ] Retention policy set (old audit logs cleanup)

---

## 🎯 What to Do Next

1. **Quick test (now):**
   ```bash
  python -m pytest -q tests/test_clickhouse_e2e.py
   ```

2. **Integration test (next):**
   - Import and call `query_recent_activity()` and `write_access_log()` from your agents
   - Verify data flows through the system

3. **Production deployment:**
   - Use ClickHouse Cloud for durability and scale
   - Set up monitoring/alerts on `access_log` table
   - Run periodic backups
   - Document retention policies

---

## 📚 More Details

- See [CLICKHOUSE_SETUP.md](CLICKHOUSE_SETUP.md) for comprehensive setup guide
- See [ClickHouse MCP README](https://github.com/ClickHouse/mcp-clickhouse) for official docs
- See [clickhouse_mcp.py](clickhouse_mcp.py) for implementation details
