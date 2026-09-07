"""End-to-end test for ClickHouse read and write connections.

This script verifies that:
1. The READ connection can query existing data
2. The WRITE connection can insert new records
3. The READ connection can see newly written data (end-to-end integrity)

Run with:
    python -m pytest -q tests/test_clickhouse_e2e.py

Set environment variables first:
    export CLICKHOUSE_READ_HOST="..."
    export CLICKHOUSE_READ_USER="..."
    export CLICKHOUSE_READ_PASSWORD="..."
    export CLICKHOUSE_WRITE_HOST="..."
    export CLICKHOUSE_WRITE_USER="..."
    export CLICKHOUSE_WRITE_PASSWORD="..."
"""

import asyncio
import os
import sys
from datetime import datetime
from uuid import uuid4

# Import from the main module
from gatekeeper.clickhouse_mcp import query_recent_activity, write_access_log


async def run_read_connection() -> bool:
    """Test that READ connection can query data."""
    print("\n" + "="*60)
    print("TEST 1: READ Connection")
    print("="*60)
    
    try:
        print("Querying recent activity for agent 'test_agent'...")
        result = await query_recent_activity("test_agent", days=30)
        print(f"✓ READ connection successful!")
        print(f"  Returned {len(result)} rows")
        if result:
            print(f"  Sample row: {result[0]}")
        return True
    except Exception as e:
        print(f"✗ READ connection FAILED: {e}")
        return False


async def run_write_connection() -> bool:
    """Test that WRITE connection can insert data."""
    print("\n" + "="*60)
    print("TEST 2: WRITE Connection")
    print("="*60)
    
    try:
        request_id = str(uuid4())
        print(f"Writing test record (request_id={request_id})...")
        
        await write_access_log(
            agent_id="test_agent",
            agent_project="test_project",
            resource_type="test_resource",
            resource_id="test_123",
            resource_project="test_proj",
            action="read",
            decision="ALLOWED",
            risk_score=0.1,
            reasons=["low_risk", "whitelisted"],
            request_id=request_id,
        )
        
        print(f"✓ WRITE connection successful!")
        print(f"  Inserted record with request_id: {request_id}")
        return True, request_id
        
    except Exception as e:
        print(f"✗ WRITE connection FAILED: {e}")
        return False, None


async def run_read_after_write(request_id: str) -> bool:
    """Test that the written data is visible via READ connection."""
    print("\n" + "="*60)
    print("TEST 3: END-TO-END Integrity")
    print("="*60)
    
    try:
        print(f"Waiting 2 seconds for data to replicate...")
        await asyncio.sleep(2)
        
        print(f"Querying for newly written record (request_id={request_id})...")
        result = await query_recent_activity("test_agent", days=1)
        
        # Check if our written record appears in the results
        found = any(row.get("request_id") == request_id for row in result)
        
        if found:
            print(f"✓ END-TO-END integrity verified!")
            print(f"  Newly written data is visible via READ connection")
            matching_row = next(
                row for row in result
                if row.get("request_id") == request_id
            )
            print(f"  Retrieved row: {matching_row}")
            return True
        else:
            print(f"✗ Written data NOT found via READ connection")
            print(f"  This indicates isolation between read/write connections")
            if result:
                print(f"  Sample rows returned: {result[0]}")
            else:
                print(f"  No rows returned at all")
            return False
            
    except Exception as e:
        print(f"✗ END-TO-END check FAILED: {e}")
        return False


async def main():
    """Run all tests."""
    print("\n" + "CLICKHOUSE E2E TEST SUITE".center(60))
    
    # Verify environment variables are set
    required_env = [
        "CLICKHOUSE_READ_HOST",
        "CLICKHOUSE_READ_USER",
        "CLICKHOUSE_READ_PASSWORD",
        "CLICKHOUSE_WRITE_HOST",
        "CLICKHOUSE_WRITE_USER",
        "CLICKHOUSE_WRITE_PASSWORD",
    ]
    
    missing = [var for var in required_env if var not in os.environ]
    if missing:
        print(f"\n✗ ERROR: Missing environment variables:")
        for var in missing:
            print(f"  - {var}")
        sys.exit(1)
    
    print(f"\n✓ Environment variables configured")
    print(f"  Read Host:  {os.environ['CLICKHOUSE_READ_HOST']}")
    print(f"  Read User:  {os.environ['CLICKHOUSE_READ_USER']}")
    print(f"  Write Host: {os.environ['CLICKHOUSE_WRITE_HOST']}")
    print(f"  Write User: {os.environ['CLICKHOUSE_WRITE_USER']}")
    
    results = []
    
    # Test 1: READ connection
    read_ok = await run_read_connection()
    results.append(("READ Connection", read_ok))
    
    # Test 2: WRITE connection
    write_result = await run_write_connection()
    if isinstance(write_result, tuple):
        write_ok, request_id = write_result
    else:
        write_ok = write_result
        request_id = None
    results.append(("WRITE Connection", write_ok))
    
    # Test 3: END-TO-END integrity (only if write succeeded)
    if write_ok and request_id:
        e2e_ok = await run_read_after_write(request_id)
        results.append(("END-TO-END Integrity", e2e_ok))
    else:
        print("\n⊘ Skipping END-TO-END test (WRITE connection failed)")
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    for test_name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {test_name}")
    
    all_passed = all(passed for _, passed in results)
    
    print("\n" + "="*60)
    if all_passed:
        print("✓ ALL TESTS PASSED - Ready for production!")
    else:
        print("✗ SOME TESTS FAILED - Review configuration above")
    print("="*60 + "\n")
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
