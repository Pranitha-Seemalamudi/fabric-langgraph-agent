"""Run this to diagnose the Fabric SQL connection."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from dotenv import load_dotenv
load_dotenv()

from src.tools.sql_tools import _get_fabric_connection

print("Testing Fabric SQL connection...")
print(f"  Endpoint : {os.getenv('FABRIC_SQL_ENDPOINT')}")
print(f"  Database : {os.getenv('FABRIC_DATABASE')}")
print()

try:
    conn = _get_fabric_connection()
    print("✓ Connected to Fabric!\n")

    cursor = conn.cursor()
    cursor.execute("""
        SELECT TABLE_NAME
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_TYPE = 'BASE TABLE'
        ORDER BY TABLE_NAME
    """)
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Tables found ({len(tables)}):")
    for t in tables:
        print(f"  {t}")
    conn.close()

except Exception as e:
    print(f"✗ Connection failed:\n  {e}")
    print()
    print("Common fixes:")
    print("  1. Run: az login")
    print("  2. Check ODBC driver: odbcinst -q -d")
    print("  3. Verify FABRIC_DATABASE matches your Lakehouse name exactly")
