"""Run: python -m pytest -q   (after the analysis scripts)"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask
import metrics as M
from streamlit.testing.v1 import AppTest

LAUNCH = {"week_no": list(range(9, 17))}


@pytest.fixture(scope="module")
def con():
    return M.connect()


def q(name):
    return pd.read_csv(next((ROOT / "outputs").glob(f"{name}_*.csv")))


def test_dashboard_metrics_match_answer_table(con):
    d = con.execute(M.query(["orders", "aov", "margin_per_order", "on_time_pct", "refund_rate_pct", "repeat_rate_pct"],
                            "period", LAUNCH)).df().set_index("period")
    for p in ("Night", "Day"):
        k = p.lower()
        assert d.margin_per_order[p] == pytest.approx(q("q06").set_index("period").margin_per_order[k], abs=.006)
        assert d.aov[p] == pytest.approx(q("q04").set_index("period").aov[k], abs=.006)
        assert d.on_time_pct[p] == pytest.approx(q("q05").set_index("period").on_time_pct[k], abs=.006)
        assert d.refund_rate_pct[p] == pytest.approx(q("q09").set_index("period").refund_rate_pct[k], abs=.006)
    assert d.repeat_rate_pct["Night"] == pytest.approx(q("q08").repeat_rate_pct[0], abs=.006)


def test_allocated_store_cost_equals_the_full_bill(con):
    assert con.execute("SELECT sum(store_cost) FROM orders").fetchone()[0] == pytest.approx(16 * 56 * 2300)
    c = con.execute(M.query(["margin_per_order"], "city", {**LAUNCH, "period": ["Night"]})).df().set_index("city")
    for r in q("q07").itertuples():
        assert c.margin_per_order[r.city] == pytest.approx(r.margin_per_order, abs=.006)


@pytest.mark.parametrize("text,metric,group,filters", [
    ("Which city loses the most money per night order?", "margin_per_order", "city", {"period": ["Night"]}),
    ("Night orders by week for free delivery vs control", "orders", "week_no, experiment_group", {"period": ["Night"]}),
    ("AOV night vs day", "aov", "period", {}),
    ("On-time % by hour in Mumbai", "on_time_pct", "hour_ist", {"city": ["Mumbai"]}),
    ("Night repeat rate by city", "repeat_rate_pct", "city", {"period": ["Night"]}),
    ("repeat rate night vs day by city", "repeat_rate_pct", "city, period", {}),
    ("how many orders in bangalore in week 12", "orders", None, {"city": ["Bengaluru"], "week_no": [12]}),
    ("refund rate night vs day in Hyderabad", "refund_rate_pct", "period", {"city": ["Hyderabad"]}),
])
def test_ask_parses(con, text, metric, group, filters):
    m, g, f = ask.parse(text)
    assert (m, g) == (metric, group)
    for k, v in filters.items():
        assert f[k] == v
    assert len(ask.answer(con, text)["df"])


def test_ask_refuses_unknown():
    assert ask.parse("what is the weather in Paris") is None


def test_app_runs_and_filters_work():
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120).run()
    assert not at.exception
    assert at.metric[0].value == "173,726"
    at.multiselect[0].set_value(["Hyderabad"])
    at.multiselect[1].set_value(["00-04 Night"]).run()
    assert not at.exception
    assert at.metric[0].value == "5,061" and at.metric[3].value == "-₹52.14"
    assert not at.info or "Reading night margin" not in at.info[0].value
    at.segmented_control[0].set_value("Control (₹25 fee)").run()
    assert not at.exception and "Reading night margin" in at.info[0].value
    at.slider[0].set_value((1, 8)).run()          # no nights before launch
    assert not at.exception and at.warning
