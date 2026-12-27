"""Independent check: recompute the 12 answers in pandas straight from the raw
CSV, sharing no code with the SQL, and compare.

Usage: python analysis/verify.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
D, OUT = ROOT / "DATASET", ROOT / "outputs"
raw = pd.read_csv(D / "orders.csv")
q = lambda n: pd.read_csv(next(OUT.glob(f"q{n:02d}_*.csv")))

ts = pd.to_datetime(raw.created_at, format="mixed", utc=True).dt.tz_localize(None)
raw["ts"] = ts.where(raw.source_system != "legacy_pos", ts + pd.Timedelta(minutes=330))
dedup = raw.drop_duplicates("order_id")
real = dedup[~dedup.is_test]
o = real[real.status == "DELIVERED"].copy()
r = real[real.status == "REFUNDED"]
o["refund"] = o.order_id.map((-r.gmv).groupby(r.order_id.str[:-2]).sum()).fillna(0)
o["city"] = o.store_id.str[1:4].map({"BEN": "Bengaluru", "MUM": "Mumbai", "GUR": "Gurugram", "HYD": "Hyderabad"})
o["night"] = o.ts.dt.hour < 4
rider = pd.read_csv(D / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
o["vm"] = .22 * (o.gmv - o.discount) + o.delivery_fee - o.ts.dt.hour.map(rider) - 7
p = o[o.ts >= "2026-09-28"]
n, day = p[p.night], p[~p.night]
stores = pd.read_csv(D / "stores.csv").query("night_enabled")
cost = 2300 * 56 * stores.groupby("city").size()
city_margin = (n.groupby("city").vm.sum() - cost) / n.groupby("city").size()
per_cust = n.groupby("customer_id").size()
g = pd.read_csv(D / "experiment_assignment.csv").set_index("customer_id").experiment_group
per_user = per_cust.reindex(g.index).fillna(0).groupby(g).mean()
net = (p.gmv - p.refund).groupby(p.city).sum().sort_values(ascending=False)
nd = lambda a, col: q(a).set_index("period")[col]

checks = [
    ("Q1 delivered orders", len(o), q(1).iloc[0, 0]),
    *[(f"Q2 net GMV {c}", v, q(2).set_index("city").net_gmv[c]) for c, v in net.items()],
    ("Q3 night share", 100 * len(n) / len(p), q(3).night_share_pct[0]),
    ("Q4 AOV night", n.gmv.mean(), nd(4, "aov")["night"]), ("Q4 AOV day", day.gmv.mean(), nd(4, "aov")["day"]),
    ("Q5 on-time night", 100 * (n.delivered_minutes <= n.promised_minutes).mean(), nd(5, "on_time_pct")["night"]),
    ("Q5 on-time day", 100 * (day.delivered_minutes <= day.promised_minutes).mean(), nd(5, "on_time_pct")["day"]),
    ("Q6 margin night", (n.vm.sum() - cost.sum()) / len(n), nd(6, "margin_per_order")["night"]),
    ("Q6 margin day", day.vm.mean(), nd(6, "margin_per_order")["day"]),
    (f"Q7 worst city {city_margin.idxmin()}", city_margin.min(), q(7).set_index("city").margin_per_order[city_margin.idxmin()]),
    ("Q8 repeat rate", 100 * (per_cust >= 2).mean(), q(8).repeat_rate_pct[0]),
    ("Q9 refund night", 100 * n.refund.sum() / n.gmv.sum(), nd(9, "refund_rate_pct")["night"]),
    ("Q9 refund day", 100 * day.refund.sum() / day.gmv.sum(), nd(9, "refund_rate_pct")["day"]),
    ("Q10 duplicates", raw.duplicated("order_id").sum(), q(10).duplicate_rows_removed[0]),
    ("Q11 UTC rows", (raw.source_system == "legacy_pos").sum(), q(11).iloc[0, 0]),
    ("Q12 free per user", per_user["free_delivery"], q(12).orders_per_user[0]),
    ("Q12 control per user", per_user["control"], q(12).orders_per_user[1]),
    ("Q12 lift", 100 * (per_user["free_delivery"] / per_user["control"] - 1), q(12).lift_vs_control_pct[0]),
]
ok = True
for name, mine, sql in checks:
    good = abs(mine - sql) <= 0.006
    ok &= good
    print(f"{'OK  ' if good else 'FAIL'} {name:<28} pandas={mine:<18.4f} sql={sql}")
assert ok, "SQL and pandas disagree"
print("All answers match.")
