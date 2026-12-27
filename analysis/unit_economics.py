"""Step 2: contribution margin by hour band and city, break-even and scenarios.

Usage: python analysis/unit_economics.py   (after build.py)
"""
import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
STORE_COST = 2300.0
NIGHTS = 56

con = duckdb.connect()
for t in ("orders_clean", "store_nights", "users"):
    con.execute(f"CREATE VIEW {t} AS SELECT * FROM '{(ROOT / 'data' / t).as_posix()}.parquet'")

# Margin build-up, since launch, for every city x hour band (plus an all-city total).
BUILDUP = """
WITH o AS (
  SELECT coalesce(city, 'All') AS city, hour_band, count(*) AS orders,
         sum(gmv) AS gmv, sum(discount) AS discount, sum(delivery_fee) AS fee,
         sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider,
         sum(packaging_cost) AS packaging, sum(variable_margin) AS vm
  FROM orders_clean WHERE since_launch
  GROUP BY GROUPING SETS ((city, hour_band), (hour_band))),
s AS (SELECT coalesce(city, 'All') AS city, sum(store_cost) AS store
      FROM store_nights GROUP BY GROUPING SETS ((city), ()))
SELECT o.city, hour_band, orders, gmv/orders AS gmv, discount/orders AS discount,
       (gmv-discount)*0.22/orders AS goods_margin, fee/orders AS delivery_fee,
       net_revenue/orders AS net_revenue, rider/orders AS rider, packaging/orders AS packaging,
       CASE WHEN hour_band LIKE '00-04%' THEN store/orders ELSE 0 END AS store,
       (vm - CASE WHEN hour_band LIKE '00-04%' THEN store ELSE 0 END)/orders AS margin_per_order
FROM o JOIN s ON o.city = s.city ORDER BY o.city, hour_band"""
b = con.execute(BUILDUP).df().round(2)
b.to_csv(OUT / "unit_economics.csv", index=False)
print(b.to_string(index=False))

# Night P&L per city and orders per store-night against break-even.
pnl = con.execute("""
SELECT o.city, count(*) AS orders, sum(variable_margin) AS vm,
       any_value(s.n) AS store_nights, any_value(s.cost) AS store_cost
FROM orders_clean o JOIN (SELECT city, count(*) AS n, sum(store_cost) AS cost FROM store_nights GROUP BY city) s USING (city)
WHERE is_night GROUP BY o.city ORDER BY o.city""").df()
pnl["total_margin"] = pnl.vm - pnl.store_cost
pnl["orders_per_store_night"] = pnl.orders / pnl.store_nights
pnl["break_even_orders"] = STORE_COST / (pnl.vm / pnl.orders)

# Scenario "charge everyone the Rs 25 fee": scale the CONTROL arm (which paid the
# fee) up to all users in the city. Users are randomised, so control is a fair
# stand-in. Bootstrap over users for the interval.
u = con.execute("""
SELECT u.city, u.experiment_group AS g, count(o.order_id) AS n, coalesce(sum(variable_margin), 0) AS vm
FROM users u LEFT JOIN orders_clean o ON o.customer_id = u.customer_id AND o.is_night
GROUP BY u.customer_id, u.city, u.experiment_group""").df()
rng = np.random.default_rng(7)
rows, boots = [], []
for i, r in pnl.iterrows():
    city = u[u.city == r.city]
    ctl = city[city.g == "control"]
    vm = ctl.vm.to_numpy()
    scale = len(city)
    boot = np.array([rng.choice(vm, len(vm)).mean() for _ in range(4000)]) * scale - r.store_cost
    boots.append(boot)
    rows.append([ctl.n.mean() * scale / r.store_nights, vm.mean() * scale - r.store_cost,
                 *np.percentile(boot, [2.5, 97.5])])
pnl[["fee_orders_per_store_night", "fee_total_margin", "fee_lo", "fee_hi"]] = rows
pnl = pnl.round(2)
pnl.to_csv(OUT / "night_city_pnl.csv", index=False)
print(pnl.to_string(index=False))

one = lambda s: con.execute(s).fetchone()[0]
tot_boot = sum(boots)
n = int(pnl.orders.sum())
s = {
    "night_total_margin": float(pnl.total_margin.sum()),
    "night_weekly_margin": float(pnl.total_margin.sum() / 8),
    "orders_per_store_night": n / (16 * NIGHTS),
    "break_even_orders_per_store_night": STORE_COST / (pnl.vm.sum() / n),
    "fee_all_total_margin": float(pnl.fee_total_margin.sum()),
    "fee_all_ci": [float(x) for x in np.percentile(tot_boot, [2.5, 97.5])],
    "store_nights_without_orders": 16 * NIGHTS - one("SELECT count(DISTINCT (store_id, order_date)) FROM orders_clean WHERE is_night"),
    "night_on_time_within_10_min_pct": 100 * one("SELECT avg((delivered_minutes <= 10)::INT) FROM orders_clean WHERE is_night"),
    "day_on_time_within_10_min_pct": 100 * one("SELECT avg((delivered_minutes <= 10)::INT) FROM orders_clean WHERE since_launch AND NOT is_night"),
    "night_promised_minutes": one("SELECT avg(promised_minutes) FROM orders_clean WHERE is_night"),
    "day_promised_minutes": one("SELECT avg(promised_minutes) FROM orders_clean WHERE since_launch AND NOT is_night"),
    # Sensitivities: stricter than the brief's definition.
    "night_margin_brief_definition": float(pnl.total_margin.sum() / n),
    "night_margin_if_goods_margin_lost_on_refunds": one("SELECT avg(variable_margin - 0.22*refund_gmv) FROM orders_clean WHERE is_night") - 16 * NIGHTS * STORE_COST / n,
    "night_margin_if_refund_is_full_loss": one("SELECT avg(variable_margin - refund_gmv) FROM orders_clean WHERE is_night") - 16 * NIGHTS * STORE_COST / n,
    "night_margin_if_discount_fully_borne": one("SELECT avg(variable_margin - 0.78*discount) FROM orders_clean WHERE is_night") - 16 * NIGHTS * STORE_COST / n,
}
(OUT / "unit_economics_summary.json").write_text(json.dumps(s, indent=2))
print(json.dumps(s, indent=2))
