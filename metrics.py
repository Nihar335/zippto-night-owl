"""One definition of every metric, shared by the dashboard and the chat.

Night store cost: each store-night costs Rs 2,300, split evenly over that
store-night's orders. Every store-night had at least one order (build.py's data
shows 0 empty ones), so the shares add up to the full bill, and margins stay
right under any filter: city, week, hour or experiment group.
"""
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent / "data"

METRICS = {  # key: (label, SQL, format)
    "orders": ("Orders", "count(*)", "{:,.0f}"),
    "gmv": ("GMV", "sum(gmv)", "₹{:,.0f}"),
    "net_gmv": ("Net GMV", "sum(gmv - refund_gmv)", "₹{:,.0f}"),
    "aov": ("AOV", "avg(gmv)", "₹{:,.2f}"),
    "margin_per_order": ("Margin per order", "avg(margin)", "₹{:,.2f}"),
    "total_margin": ("Total margin", "sum(margin)", "₹{:,.0f}"),
    "on_time_pct": ("On-time %", "100 * avg(on_time::INT)", "{:.1f}%"),
    "refund_rate_pct": ("Refund rate %", "100 * sum(refund_gmv) / sum(gmv)", "{:.2f}%"),
    "customers": ("Customers", "count(DISTINCT customer_id)", "{:,.0f}"),
    # needs a per-customer step first, handled in query()
    "repeat_rate_pct": ("Repeat rate %", None, "{:.1f}%"),
}


def connect():
    con = duckdb.connect()
    con.execute(f"CREATE TABLE store_nights AS SELECT * FROM '{(DATA / 'store_nights.parquet').as_posix()}'")
    con.execute(f"""CREATE TABLE orders AS
        SELECT o.*, CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
               CASE WHEN is_night
                    THEN 2300.0 / count(*) OVER (PARTITION BY store_id, order_date, is_night)
                    ELSE 0 END AS store_cost,
               variable_margin - CASE WHEN is_night
                    THEN 2300.0 / count(*) OVER (PARTITION BY store_id, order_date, is_night)
                    ELSE 0 END AS margin
        FROM '{(DATA / 'orders_clean.parquet').as_posix()}' o""")
    return con


def where(filters):
    """filters: {column: [allowed values]} -> SQL. Values only ever come from
    fixed lists or integers, and quotes are escaped anyway."""
    parts = []
    for col, values in filters.items():
        items = ", ".join(str(v) if isinstance(v, (int, bool)) else "'" + str(v).replace("'", "''") + "'"
                          for v in values)
        parts.append(f"{col} IN ({items})" if items else "false")
    return " AND ".join(parts) or "true"


def query(metrics, group_by=None, filters=None):
    """Build the SQL for some metrics, optionally split by one column."""
    w = where(filters or {})
    g = f"{group_by}, " if group_by else ""
    tail = f"\nGROUP BY {group_by}\nORDER BY {group_by}" if group_by else ""
    if "repeat_rate_pct" in metrics:      # share of customers with 2+ orders
        plain = [m for m in metrics if m != "repeat_rate_pct"]
        rep = (f"SELECT {g}100.0 * count(*) FILTER (n >= 2) / count(*) AS repeat_rate_pct\n"
               f"FROM (SELECT {g}customer_id, count(*) AS n FROM orders\n      WHERE {w}\n"
               f"      GROUP BY {g}customer_id)")
        if not plain:
            return rep + tail
        base = query(plain, group_by, filters)
        join = f"JOIN r USING ({group_by}) ORDER BY {group_by}" if group_by else "CROSS JOIN r"
        rep_sql = rep + (f"\nGROUP BY {group_by}" if group_by else "")
        return f"WITH b AS ({base}),\nr AS ({rep_sql})\nSELECT * FROM b {join}"
    cols = ",\n       ".join(f"{METRICS[m][1]} AS {m}" for m in metrics)
    return f"SELECT {g}{cols}\nFROM orders\nWHERE {w}{tail}"


def fmt(metric, value):
    if value is None or value != value:
        return "–"
    text = METRICS[metric][2].format(abs(value))
    return ("-" if value < 0 else "") + text
