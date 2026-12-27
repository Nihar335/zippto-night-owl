"""'Ask the data': turns a plain-English question into SQL with keyword rules.

Deliberately not an LLM: it cannot invent a number, needs no API key on a public
link, and always shows its SQL. If it does not recognise a metric it says so.
"""
import re

import metrics as M

METRIC_WORDS = [  # first match wins, so specific phrases come first
    ("repeat_rate_pct", r"repeat|retention|come back|came back|loyal"),
    ("refund_rate_pct", r"refund"),
    ("on_time_pct", r"on[- ]?time|\blate deliver|punctual|delivered late"),
    ("total_margin", r"total (contribution )?(margin|profit|loss)|(lose|losing|lost|make|making|made) .*\btotal|burn"),
    ("margin_per_order", r"margin|profit|\bloss|losing|lose|money|unit economics"),
    ("aov", r"\baov\b|average order|order value|basket"),
    ("net_gmv", r"net gmv|net sales|net revenue"),
    ("gmv", r"\bgmv\b|sales|revenue"),
    ("customers", r"customers?|users?|buyers?|people"),
    ("orders", r"orders?|demand|volume|how many"),
]
GROUP_WORDS = [
    ("hour_band", r"hour[- ]?band|time of day|part of (the )?day"),
    ("hour_ist", r"(by|per|each|which|what|every) (\w+ )?hour|hourly"),
    ("week_no", r"(by|per|each|which|what|every) (\w+ )?week\b|weekly|over time|trend"),
    ("store_id", r"(by|per|each|which|what|every) (\w+ )?store"),
    ("experiment_group", r"(by|per|each|which) (\w+ )?group|free delivery (vs|versus|and)|experiment|control (vs|versus|and)"),
    ("city", r"(by|per|each|which|what|every|across|rank) (\w+ )?(city|cities)|cities"),
    ("promo_code", r"promo|coupon"),
    ("period", r"(night|day)s? (vs\.?|versus|and|or|compared (to|with)) (the )?(night|day)"),
]
CITIES = {"Bengaluru": r"bengaluru|bangalore|\bblr\b", "Mumbai": r"mumbai|bombay",
          "Gurugram": r"gurugram|gurgaon", "Hyderabad": r"hyderabad|\bhyd\b"}
LAUNCH_WEEKS = list(range(9, 17))


def parse(text):
    """Return (metric, "col" or "col, col" or None, filters) or None if no metric is recognised."""
    t = text.lower()
    metric = next((m for m, rx in METRIC_WORDS if re.search(rx, t)), None)
    if metric is None:
        return None
    groups = [g for g, rx in GROUP_WORDS if re.search(rx, t)][:2]     # at most two dimensions
    filters = {}

    cities = [c for c, rx in CITIES.items() if re.search(rx, t)]
    if cities:
        filters["city"] = cities
        if len(cities) > 1 and not groups:
            groups = ["city"]

    if "period" not in groups:
        if re.search(r"\bnights?\b|midnight", t):
            filters["period"] = ["Night"]
        elif re.search(r"\bday ?time\b|\bday orders?\b|\bduring the day\b", t):
            filters["period"] = ["Day"]

    if "experiment_group" not in groups:
        if re.search(r"free[- ]delivery", t):
            filters["experiment_group"] = ["free_delivery"]
        elif re.search(r"\bcontrol\b", t):
            filters["experiment_group"] = ["control"]

    span = re.search(r"weeks? (\d+)(?:\s*(?:-|to|and)\s*(\d+))?", t)
    if span:
        a, b = int(span[1]), int(span[2] or span[1])
        filters["week_no"] = list(range(min(a, b), max(a, b) + 1))[:16]
    elif re.search(r"before launch|pre[- ]?launch", t):
        filters["week_no"] = list(range(1, 9))
    elif not re.search(r"all (16 )?weeks|all time|overall|16 weeks|since august", t):
        filters["week_no"] = LAUNCH_WEEKS          # default: since launch
    return metric, ", ".join(groups) or None, filters


def describe(metric, group, filters):
    names = {"period": "day/night", "week_no": "week", "hour_ist": "hour", "store_id": "store",
             "experiment_group": "experiment group", "hour_band": "hour band", "promo_code": "promo code"}
    bits = [M.METRICS[metric][0]]
    if group:
        bits.append("by " + " and ".join(names.get(g, g) for g in group.split(", ")))
    for col, vals in filters.items():
        if col == "week_no":
            bits.append("since launch (weeks 9–16)" if vals == LAUNCH_WEEKS else
                        f"weeks {vals[0]}–{vals[-1]}" if len(vals) > 1 else f"week {vals[0]}")
        else:
            bits.append(", ".join(str(v).replace("_", " ") for v in vals))
    return " · ".join(bits)


def answer(con, text):
    """Return dict(title, sql, df, metric, group) or None."""
    parsed = parse(text)
    if parsed is None:
        return None
    metric, group, filters = parsed
    sql = M.query([metric], group, filters)
    df = con.execute(sql).df()
    if re.search(r"which|best|worst|most|least|rank|highest|lowest|top", text.lower()) and group not in (None, "week_no"):
        worst = re.search(r"worst|lowest|least|negative|losing|lose|loses", text.lower())
        df = df.sort_values(metric, ascending=bool(worst)).reset_index(drop=True)
    return dict(title=describe(metric, group, filters), sql=sql, df=df, metric=metric, group=group)
