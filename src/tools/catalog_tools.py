"""Data catalog tools — reflects the actual tables in the Fabric SQL Analytics Endpoint."""
from langchain_core.tools import tool

_CATALOG = [
    {
        "table": "olist_orders_dataset",
        "keywords": ["orders", "status", "delivered", "purchase", "approved", "estimated", "delivery date"],
        "description": "One row per order. Columns: order_id, customer_id, order_status, order_purchase_timestamp, order_delivered_customer_date, order_estimated_delivery_date. 99k rows.",
        "layer": "Source",
    },
    {
        "table": "olist_order_items_dataset",
        "keywords": ["items", "price", "freight", "revenue", "sales", "seller", "product", "sku"],
        "description": "One row per item in each order. Columns: order_id, order_item_id, product_id, seller_id, price, freight_value. 112k rows. JOIN with olist_orders_dataset on order_id.",
        "layer": "Source",
    },
    {
        "table": "olist_customers_dataset",
        "keywords": ["customer", "state", "city", "region", "geography", "location", "brazil", "uf"],
        "description": "One row per customer. Columns: customer_id, customer_unique_id, customer_state, customer_city. 99k rows. JOIN with olist_orders_dataset on customer_id to get state.",
        "layer": "Source",
    },
    {
        "table": "olist_order_payments_dataset",
        "keywords": ["payment", "credit card", "boleto", "voucher", "installment", "method", "value"],
        "description": "Payment records per order. Columns: order_id, payment_type, payment_installments, payment_value. 103k rows.",
        "layer": "Source",
    },
    {
        "table": "olist_order_reviews_dataset",
        "keywords": ["review", "rating", "score", "satisfaction", "feedback", "comment", "stars"],
        "description": "Customer reviews. Columns: order_id, review_score (1-5), review_comment_message. 104k rows.",
        "layer": "Source",
    },
    {
        "table": "olist_products_dataset",
        "keywords": ["product", "category", "weight", "dimension", "description"],
        "description": "Product attributes. Columns: product_id, product_category_name, product_weight_g, product_length_cm. 32k rows.",
        "layer": "Source",
    },
    {
        "table": "olist_sellers_dataset",
        "keywords": ["seller", "vendor", "merchant", "state", "city"],
        "description": "Seller records. Columns: seller_id, seller_state, seller_city. 3k rows.",
        "layer": "Source",
    },
    {
        "table": "product_category_name_translation",
        "keywords": ["category", "english", "translation", "portuguese", "name"],
        "description": "Maps Portuguese product_category_name to product_category_name_english. 71 rows.",
        "layer": "Source",
    },
    {
        "table": "olist_geolocation_dataset",
        "keywords": ["geolocation", "lat", "lng", "latitude", "longitude", "zip", "map"],
        "description": "Zip code geolocation data. Columns: geolocation_zip_code_prefix, geolocation_lat, geolocation_lng, geolocation_state. 1M rows.",
        "layer": "Source",
    },
]

# Common JOIN patterns the agent should know
_JOIN_HINTS = """
Key JOIN patterns for the Olist dataset:
- Revenue by state:   olist_orders_dataset o JOIN olist_order_items_dataset oi ON o.order_id = oi.order_id JOIN olist_customers_dataset c ON o.customer_id = c.customer_id
- Revenue by category: ... JOIN olist_products_dataset p ON oi.product_id = p.product_id JOIN product_category_name_translation t ON p.product_category_name = t.product_category_name
- Filter delivered orders: WHERE o.order_status = 'delivered'
- Revenue formula: SUM(oi.price + oi.freight_value) AS total_revenue
- Use TOP N instead of LIMIT N (Fabric uses T-SQL syntax)
"""


@tool
def search_data_catalog(search_term: str) -> str:
    """
    Search the data catalog using a keyword to find relevant tables.
    Returns matching tables with descriptions and join hints.

    Example: search_data_catalog("revenue by state")
    """
    term = search_term.lower()
    matches = []

    for entry in _CATALOG:
        score = sum(1 for kw in entry["keywords"] if kw in term or term in kw)
        if any(word in entry["description"].lower() for word in term.split()):
            score += 2
        if score > 0:
            matches.append((score, entry))

    matches.sort(key=lambda x: x[0], reverse=True)

    if not matches:
        tables = ", ".join(e["table"] for e in _CATALOG)
        return f"No tables matched '{search_term}'. Available tables: {tables}"

    result = f"Tables matching '{search_term}':\n"
    for _, entry in matches[:4]:
        result += f"\n• {entry['table']} [{entry['layer']}]\n"
        result += f"  {entry['description']}\n"

    result += f"\n{_JOIN_HINTS}"
    return result
