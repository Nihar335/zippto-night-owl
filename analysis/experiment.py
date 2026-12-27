"""Step 3: free delivery vs control. The unit of analysis is always the USER,
because users were randomised (orders from one user are not independent).

Usage: python analysis/experiment.py   (after build.py)
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
con = duckdb.connect()
for t in ("orders_clean", "users"):
    con.execute(f"CREATE VIEW {t} AS SELECT * FROM '{(ROOT / 'data' / t).as_posix()}.parquet'")

# One row per assigned user, zeros included (intention to treat).
u = con.execute("""
SELECT u.customer_id, u.city, u.experiment_group AS g,
       date_diff('day', CAST(u.signup_date AS DATE), DATE '2026-09-28') AS tenure_days,
       count(o.order_id) FILTER (NOT since_launch) AS pre_orders,
       coalesce(sum(gmv) FILTER (NOT since_launch), 0) AS pre_gmv,
       count(o.order_id) FILTER (is_night) AS night_orders,
       coalesce(sum(gmv) FILTER (is_night), 0) AS night_gmv,
       coalesce(sum(variable_margin) FILTER (is_night), 0) AS night_margin,
       count(o.order_id) FILTER (since_launch AND NOT is_night) AS day_orders,
       coalesce(sum(variable_margin) FILTER (since_launch), 0) AS total_margin
FROM users u LEFT JOIN orders_clean o USING (customer_id)
GROUP BY ALL ORDER BY customer_id""").df()
T, C = u[u.g == "free_delivery"], u[u.g == "control"]


def diff(t, c, name, unit):
    """Difference in user means: Welch t-test, 95% CI, and a delta-method CI for % lift."""
    t, c = np.asarray(t, float), np.asarray(c, float)
    vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    d, se = t.mean() - c.mean(), np.sqrt(vt + vc)
    ratio = t.mean() / c.mean()
    se_r = np.sqrt(vt / c.mean() ** 2 + ratio ** 2 * vc / c.mean() ** 2)
    return dict(metric=name, unit=unit, free_delivery=t.mean(), control=c.mean(), diff=d,
                ci_lo=d - 1.96 * se, ci_hi=d + 1.96 * se, lift_pct=100 * (ratio - 1),
                lift_lo=100 * (ratio - 1.96 * se_r - 1), lift_hi=100 * (ratio + 1.96 * se_r - 1),
                p=2 * stats.norm.sf(abs(d / se)))


def ratio_diff(num, name, unit):
    """Per-order metrics (AOV, margin per order) are sum/sum over users, so use
    the delta method clustered by user instead of a t-test over orders."""
    out = []
    for a in (T, C):
        n, d = a[num].to_numpy(float), a.night_orders.to_numpy(float)
        r = n.sum() / d.sum()
        out.append((r, (n - r * d).var(ddof=1) / len(a) / d.mean() ** 2))
    (rt, vt), (rc, vc) = out
    d, se = rt - rc, np.sqrt(vt + vc)
    q = rt / rc
    se_r = np.sqrt(vt + q ** 2 * vc) / abs(rc)
    return dict(metric=name, unit=unit, free_delivery=rt, control=rc, diff=d, ci_lo=d - 1.96 * se,
                ci_hi=d + 1.96 * se, lift_pct=100 * (q - 1), lift_lo=100 * (q - 1 - 1.96 * se_r),
                lift_hi=100 * (q - 1 + 1.96 * se_r), p=2 * stats.norm.sf(abs(d / se)))


# --- A. Was the randomisation sound? -----------------------------------------
srm_p = stats.chisquare([len(T), len(C)]).pvalue
city_p = stats.chi2_contingency(pd.crosstab(u.g, u.city))[1]
balance = pd.DataFrame([diff(T[c], C[c], c, "pre-launch, per user")
                        for c in ("pre_orders", "pre_gmv", "tenure_days")])
fee = con.execute("""SELECT count(*) FILTER (experiment_group='free_delivery' AND delivery_fee<>0)
    + count(*) FILTER (experiment_group='control' AND delivery_fee<>25) FROM orders_clean WHERE is_night""").fetchone()[0]

# --- B. Effects over the full 8 weeks ----------------------------------------
buyT, buyC = T[T.night_orders > 0], C[C.night_orders > 0]
res = pd.DataFrame([
    diff(T.night_orders > 0, C.night_orders > 0, "Conversion", "share of users with a night order"),
    diff(T.night_orders, C.night_orders, "Frequency", "night orders per assigned user"),
    ratio_diff("night_gmv", "AOV", "Rs per night order"),
    ratio_diff("night_margin", "Margin per order", "Rs per night order, before store cost"),
    diff(T.night_margin, C.night_margin, "Night margin per user", "Rs per assigned user, before store cost"),
    diff(T.day_orders, C.day_orders, "Day orders per user", "day orders since launch"),
    diff(T.total_margin, C.total_margin, "Total margin per user", "Rs, day + night, before store cost"),
    diff(buyT.night_orders, buyC.night_orders, "Orders per night buyer", "descriptive only: buyers are self-selected"),
])
# Holm correction across the seven randomised comparisons (the last row is descriptive).
p = res.p.to_numpy()[:7]
order = np.argsort(p)
adj = np.empty(7)
adj[order] = np.minimum(1, np.maximum.accumulate(p[order] * (7 - np.arange(7))))
res["p_holm"] = np.append(adj, np.nan)

# CUPED: remove noise explained by pre-launch orders. A robustness check.
theta = np.cov(u.night_orders, u.pre_orders)[0, 1] / u.pre_orders.var()
adjd = u.night_orders - theta * (u.pre_orders - u.pre_orders.mean())
cuped = diff(adjd[u.g == "free_delivery"], adjd[u.g == "control"], "cuped", "")
# Account age differs by ~3 days between groups (see balance table), so also
# estimate the effect with age, pre-launch orders and city held fixed (OLS,
# heteroskedasticity-robust standard errors).
X = np.column_stack([np.ones(len(u)), u.g == "free_delivery", u.tenure_days, u.pre_orders,
                     pd.get_dummies(u.city, drop_first=True)]).astype(float)
inv = np.linalg.inv(X.T @ X)
beta = inv @ X.T @ u.night_orders
resid = u.night_orders.to_numpy() - X @ beta
ols_se = np.sqrt((inv @ (X.T * resid ** 2 @ X) @ inv)[1, 1])
ctl_mean = C.night_orders.mean()
# Permutation test: shuffle the labels. No distribution assumptions.
rng = np.random.default_rng(42)
y, lab = u.night_orders.to_numpy(float), (u.g == "free_delivery").to_numpy()
obs = y[lab].mean() - y[~lab].mean()
perm = []
for _ in range(5000):
    s = rng.permutation(lab)
    perm.append(y[s].mean() - y[~s].mean())
perm_p = (1 + np.sum(np.abs(perm) >= abs(obs))) / 5001

# --- C. Novelty: does the lift last? -----------------------------------------
w = con.execute("""SELECT customer_id, week_no, count(*) AS n FROM orders_clean
                   WHERE is_night GROUP BY ALL""").df()
grid = (w.pivot(index="customer_id", columns="week_no", values="n")
        .reindex(u.customer_id).fillna(0).to_numpy())       # users x 8 weeks
rows = []
for k in range(8):
    r = diff(grid[lab, k], grid[~lab, k], f"week {k + 9}", "night orders per user")
    r["week_no"], r["launch_week"] = k + 9, k + 1
    rows.append(r)
weekly = pd.DataFrame(rows)
# Each user's own linear slope over the 8 weeks, compared between groups. This
# respects that a user's weeks are correlated.
x = np.arange(8) - 3.5
slopes = grid @ x / (x @ x)
dt = slopes[lab].mean() - slopes[~lab].mean()
se = np.sqrt(slopes[lab].var(ddof=1) / lab.sum() + slopes[~lab].var(ddof=1) / (~lab).sum())
first2 = diff(grid[lab, :2].sum(1), grid[~lab, :2].sum(1), "weeks 1-2", "")
last2 = diff(grid[lab, 6:].sum(1), grid[~lab, 6:].sum(1), "weeks 7-8", "")
last1 = weekly.iloc[-1]

# --- D. By city (exploratory) ------------------------------------------------
city = pd.DataFrame([dict(diff(T[T.city == c].night_orders, C[C.city == c].night_orders, c, "night orders per user"))
                     for c in sorted(u.city.unique())])

# --- E. Bonus: do night users order more during the day? ---------------------
u["buyer"] = u.night_orders > 0
u["day_change"] = u.day_orders - u.pre_orders            # 8 weeks after minus 8 before
did = diff(u[u.buyer].day_change, u[~u.buyer].day_change, "did", "")
day = res[res.metric == "Day orders per user"].iloc[0]
# Night orders are extra if day orders did not fall when free delivery raised nights.
summary = {
    "users_free": len(T), "users_control": len(C), "srm_p": srm_p, "city_balance_p": city_p,
    "orders_with_wrong_fee": fee,
    "cuped_lift_pct": cuped["lift_pct"], "cuped_ci": [cuped["lift_lo"], cuped["lift_hi"]],
    "permutation_p": perm_p,
    "adjusted_lift_pct": 100 * beta[1] / ctl_mean,
    "adjusted_ci": [100 * (beta[1] - 1.96 * ols_se) / ctl_mean, 100 * (beta[1] + 1.96 * ols_se) / ctl_mean],
    "tenure_night_corr": np.corrcoef(u.tenure_days, u.night_orders)[0, 1],
    "slope_diff_per_week": dt, "slope_ci": [dt - 1.96 * se, dt + 1.96 * se],
    "slope_p": 2 * stats.norm.sf(abs(dt / se)),
    "first2_lift": [first2["lift_pct"], first2["lift_lo"], first2["lift_hi"]],
    "last2_lift": [last2["lift_pct"], last2["lift_lo"], last2["lift_hi"]], "last2_p": last2["p"],
    "final_week_lift": [last1.lift_pct, last1.lift_lo, last1.lift_hi], "final_week_p": last1.p,
    "bonus_day": {
        "buyers_pre": u[u.buyer].pre_orders.mean(), "buyers_post": u[u.buyer].day_orders.mean(),
        "others_pre": u[~u.buyer].pre_orders.mean(), "others_post": u[~u.buyer].day_orders.mean(),
        "did": did["diff"], "did_ci": [did["ci_lo"], did["ci_hi"]], "did_p": did["p"],
        "itt_diff": day["diff"], "itt_ci": [day.ci_lo, day.ci_hi], "itt_p": day.p},
}
for df, name in ((balance, "experiment_balance"), (res, "experiment_effects"),
                 (weekly, "experiment_weekly"), (city, "experiment_city")):
    df.to_csv(OUT / f"{name}.csv", index=False)
    print(f"\n{name}\n{df.round(4).to_string(index=False)}")
(OUT / "experiment_summary.json").write_text(json.dumps(summary, indent=2, default=float))
print(json.dumps(summary, indent=2, default=float))
