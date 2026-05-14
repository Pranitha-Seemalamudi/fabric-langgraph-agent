"""
SQL tools — connects to Microsoft Fabric SQL Endpoint via Azure AD token auth.
Falls back to built-in mock data if FABRIC_SQL_ENDPOINT is not set.
"""
import os
import json
import struct
from datetime import date, timedelta
from langchain_core.tools import tool

# Homebrew unixODBC installs to a non-default path; set before pyodbc loads
os.environ.setdefault("ODBCSYSINI", "/opt/homebrew/etc")

# ── Fabric connection (Azure AD token-based) ──────────────────────────────────

# Module-level credential — created once, reused for all queries in the session
_credential = None


def _get_credential():
    """Return a single shared credential, prompting for device code at most once."""
    global _credential
    if _credential is not None:
        return _credential

    from azure.identity import (
        AzureCliCredential,
        DeviceCodeCredential,
        TokenCachePersistenceOptions,
    )

    # 1. Try Azure CLI first (silent if `az login` was run)
    try:
        cred = AzureCliCredential()
        cred.get_token("https://database.windows.net/.default")
        _credential = cred
        return _credential
    except Exception:
        pass

    # 2. Device code with persistent token cache — prompts once, silent after
    _credential = DeviceCodeCredential(
        cache_persistence_options=TokenCachePersistenceOptions(
            allow_unencrypted_storage=True
        )
    )
    return _credential


def _get_fabric_connection():
    """Connect to Fabric SQL Endpoint using the shared credential."""
    import pyodbc

    endpoint = os.getenv("FABRIC_SQL_ENDPOINT")
    database = os.getenv("FABRIC_DATABASE", "")
    scope = "https://database.windows.net/.default"

    try:
        token = _get_credential().get_token(scope)
    except Exception as e:
        raise ConnectionError(
            f"Authentication failed: {e}\n"
            "Follow the device code instructions printed above."
        )

    token_bytes = token.token.encode("UTF-16-LE")
    token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)

    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={endpoint},1433;"
        f"DATABASE={database};"
        "Encrypt=yes;"
        "TrustServerCertificate=no;"
        "Connection Timeout=30;"
    )
    return pyodbc.connect(conn_str, attrs_before={1256: token_struct})


def _run_fabric_sql(query: str) -> list[dict]:
    conn = _get_fabric_connection()
    cursor = conn.cursor()
    cursor.execute(query)
    cols = [col[0] for col in cursor.description]
    rows = [dict(zip(cols, row)) for row in cursor.fetchall()]
    conn.close()
    return rows[:100]


def _fabric_available() -> bool:
    """Check if Fabric connection actually works (not just env var set)."""
    if not os.getenv("FABRIC_SQL_ENDPOINT"):
        return False
    try:
        _get_fabric_connection()
        return True
    except Exception:
        return False


# Cache the result so we only attempt auth once per session
_fabric_status: bool | None = None


def _using_fabric() -> bool:
    global _fabric_status
    if not os.getenv("FABRIC_SQL_ENDPOINT"):
        return False
    if _fabric_status is None:
        _fabric_status = _fabric_available()
    return _fabric_status


# ── Mock data (used when FABRIC_SQL_ENDPOINT is not set) ─────────────────────

def _build_mock_data() -> dict:
    regions = ["North", "South", "East", "West"]
    categories = ["Electronics", "Clothing", "Food", "Books"]
    products = [
        {"product_id": i, "name": f"Product {i}", "category": categories[i % 4], "price": round(10 + i * 7.5, 2)}
        for i in range(1, 21)
    ]
    orders = []
    base = date(2025, 1, 1)
    for i in range(1, 501):
        p = products[i % 20]
        orders.append({
            "order_id": i,
            "order_date": str(base + timedelta(days=i % 365)),
            "region": regions[i % 4],
            "product_id": p["product_id"],
            "product_name": p["name"],
            "category": p["category"],
            "price": p["price"],
            "quantity": (i % 5) + 1,
            "revenue": round(p["price"] * ((i % 5) + 1), 2),
            "status": "Completed" if i % 7 != 0 else "Cancelled",
        })
    return {"gold_orders": orders, "gold_products": products}


_MOCK_DB = _build_mock_data()


def _run_mock_sql(query: str) -> list[dict]:
    import re
    q = query.strip().upper()

    if "GOLD_ORDERS" in q:
        rows = [r for r in _MOCK_DB["gold_orders"] if r["status"] == "Completed"]

        if "GROUP BY REGION" in q:
            agg: dict = {}
            for r in rows:
                k = r["region"]
                agg.setdefault(k, {"region": k, "total_revenue": 0.0, "total_orders": 0})
                agg[k]["total_revenue"] = round(agg[k]["total_revenue"] + r["revenue"], 2)
                agg[k]["total_orders"] += 1
            return sorted(agg.values(), key=lambda x: x["total_revenue"], reverse=True)

        if "GROUP BY CATEGORY" in q:
            agg = {}
            for r in rows:
                k = r["category"]
                agg.setdefault(k, {"category": k, "total_revenue": 0.0, "total_orders": 0})
                agg[k]["total_revenue"] = round(agg[k]["total_revenue"] + r["revenue"], 2)
                agg[k]["total_orders"] += 1
            return sorted(agg.values(), key=lambda x: x["total_revenue"], reverse=True)

        if "GROUP BY PRODUCT" in q or "PRODUCT_NAME" in q:
            agg = {}
            for r in rows:
                k = r["product_name"]
                agg.setdefault(k, {"product_name": k, "category": r["category"], "total_revenue": 0.0})
                agg[k]["total_revenue"] = round(agg[k]["total_revenue"] + r["revenue"], 2)
            result = sorted(agg.values(), key=lambda x: x["total_revenue"], reverse=True)
            m = re.search(r"LIMIT\s+(\d+)", q)
            return result[: int(m.group(1))] if m else result

        m = re.search(r"LIMIT\s+(\d+)", q)
        return rows[: int(m.group(1)) if m else 10]

    if "GOLD_PRODUCTS" in q:
        return _MOCK_DB["gold_products"]

    return [{"message": "No matching table found in mock database"}]


# ── Tool definitions ──────────────────────────────────────────────────────────


@tool
def list_available_tables() -> str:
    """List all available tables in the data lakehouse with descriptions."""
    if _using_fabric():
        try:
            rows = _run_fabric_sql("""
                SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_SCHEMA, TABLE_NAME
            """)
            if not rows:
                return "No tables found. Check that FABRIC_DATABASE is set correctly."
            lines = [f"• {r['TABLE_SCHEMA']}.{r['TABLE_NAME']}" for r in rows]
            return f"Tables in your Fabric database ({len(rows)} total):\n" + "\n".join(lines)
        except Exception as e:
            return f"Could not list Fabric tables: {e}"
    else:
        catalog = {
            "gold_orders": "Completed sales orders with region, product, revenue",
            "gold_products": "Product master data with category and price",
            "silver_orders_raw": "Cleaned unaggregated orders (Silver layer)",
            "bronze_raw_ingestion": "Raw ADLS Gen2 landing zone (Bronze layer)",
        }
        return "Available tables (mock):\n" + "\n".join(f"• {t}: {d}" for t, d in catalog.items())


@tool
def get_table_schema(table_name: str) -> str:
    """Get column names and types for a specific table."""
    if _using_fabric():
        try:
            # Support both schema.table and bare table_name
            parts = table_name.split(".")
            if len(parts) == 2:
                schema_filter = f"AND TABLE_SCHEMA = '{parts[0]}'"
                name_filter = parts[1]
            else:
                schema_filter = ""
                name_filter = table_name

            rows = _run_fabric_sql(f"""
                SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = '{name_filter}' {schema_filter}
                ORDER BY ORDINAL_POSITION
            """)
            if not rows:
                return f"Table '{table_name}' not found or has no columns."
            cols = "\n".join(
                f"  {r['COLUMN_NAME']}  {r['DATA_TYPE']}  {'(nullable)' if r['IS_NULLABLE'] == 'YES' else ''}"
                for r in rows
            )
            return f"Schema for {table_name}:\n{cols}"
        except Exception as e:
            return f"Could not fetch schema: {e}"
    else:
        mock_schemas = {
            "gold_orders": {"order_id": "INT", "order_date": "DATE", "region": "VARCHAR",
                            "product_name": "VARCHAR", "category": "VARCHAR",
                            "price": "DECIMAL", "quantity": "INT", "revenue": "DECIMAL", "status": "VARCHAR"},
            "gold_products": {"product_id": "INT", "name": "VARCHAR", "category": "VARCHAR", "price": "DECIMAL"},
        }
        schema = mock_schemas.get(table_name.lower())
        if not schema:
            return f"Table '{table_name}' not found in mock database."
        return f"Schema for {table_name}:\n" + "\n".join(f"  {c}  {t}" for c, t in schema.items())


@tool
def execute_sql(query: str) -> str:
    """
    Execute a SQL query against the Microsoft Fabric Lakehouse or mock data.
    Returns results as JSON (max 100 rows).

    Example queries:
      SELECT region, SUM(revenue) AS total_revenue FROM gold_orders GROUP BY region
      SELECT TOP 5 product_name, SUM(revenue) AS revenue FROM gold_orders GROUP BY product_name ORDER BY revenue DESC
    """
    if _using_fabric():
        try:
            rows = _run_fabric_sql(query)
            return json.dumps(rows, default=str)
        except Exception as e:
            return f"Fabric SQL error: {e}\n\nTip: Use get_table_schema to check column names before retrying."
    else:
        try:
            rows = _run_mock_sql(query)
            return json.dumps(rows, default=str)
        except Exception as e:
            return f"Mock SQL error: {e}"


@tool
def get_sample_data(table_name: str, limit: int = 5) -> str:
    """Preview the first N rows of a table to understand its contents."""
    if _using_fabric():
        query = f"SELECT TOP {limit} * FROM {table_name}"
    else:
        query = f"SELECT * FROM {table_name} LIMIT {limit}"
    return execute_sql.invoke({"query": query})
