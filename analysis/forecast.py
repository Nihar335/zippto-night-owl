"""Step 4 (bonus): 4-week forecast of night orders.

Only 56 nights exist, so candidates are simple and are picked by backtest.
Usage: python analysis/forecast.py   (after build.py)
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
d = duckdb.sql(f"""SELECT order_date, city, count(*) AS n FROM '{(ROOT / 'data/orders_clean.parquet').as_posix()}'
                   WHERE is_night GROUP BY ALL""").df()
daily = d.pivot(index="order_date", columns="city", values="n").fillna(0).sort_index()
total = daily.sum(axis=1).to_numpy(float)


def mean_k(k):
    return lambda y, h: np.full(h, y[-k:].mean())


def seasonal_naive(y, h):
    return np.array([y[-7 + i % 7] for i in range(h)])


def linear_trend(y, h):
    b, a = np.polyfit(np.arange(len(y)), y, 1)
    return a + b * np.arange(len(y), len(y) + h)


MODELS = {"mean of all nights": lambda y, h: np.full(h, y.mean()), "mean of last 28 nights": mean_k(28),
          "mean of last 14 nights": mean_k(14), "same weekday last week": seasonal_naive,
          "linear trend": linear_trend}

# Rolling-origin backtest: stand at night 28, 35, 42; forecast the next 14.
scores = {m: np.mean([np.abs(total[o:o + 14] - f(total[:o], 14)).mean() for o in (28, 35, 42)])
          for m, f in MODELS.items()}
best = min(scores, key=scores.get)
print(best, {k: round(v, 1) for k, v in scores.items()})
errs = np.concatenate([total[o:o + 14] - MODELS[best](total[:o], 14) for o in (28, 35, 42)])
half = 1.96 * np.sqrt(np.mean(errs ** 2))       # 95% band from real backtest misses

dates = pd.date_range(daily.index[-1] + pd.Timedelta(days=1), periods=28)
f = pd.DataFrame({"date": dates, "forecast": MODELS[best](total, 28)})
f["lo"], f["hi"] = f.forecast - half, f.forecast + half
for c in daily:
    f[c] = MODELS[best](daily[c].to_numpy(float), 28)
f.round(1).to_csv(OUT / "forecast.csv", index=False)
pd.DataFrame({"date": daily.index, "actual": total}).to_csv(OUT / "forecast_history.csv", index=False)
s = {"model": best, "backtest_mae": scores, "wape_pct": float(100 * np.mean(np.abs(errs)) / total[28:].mean()),
     "nightly_forecast": float(f.forecast.mean()), "band": float(half), "four_week_total": float(f.forecast.sum()),
     "per_store_night": float(f.forecast.mean() / 16), "last_4_weeks_total": float(total[-28:].sum())}
(OUT / "forecast_summary.json").write_text(json.dumps(s, indent=2))
print(json.dumps(s, indent=2))
