"""Zippto Night Owl dashboard. Run: streamlit run streamlit_app.py"""
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import ask
import metrics as M

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
BLUE, ORANGE, RED, INK2, GRID = "#257de0", "#f47230", "#dc3c3d", "#666666", "#e7e7e7"
GROUPS = {"free_delivery": "Free delivery", "control": "Control (₹25 fee)"}
GROUP_COLOR = alt.Scale(domain=list(GROUPS.values()), range=[BLUE, ORANGE])

st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")


@st.cache_resource
def db():
    return M.connect()


def run(sql):
    return db().cursor().execute(sql).df()      # a cursor per call is thread-safe


@st.cache_data
def load_csv(name):
    return pd.read_csv(OUT / f"{name}.csv")


@st.cache_data
def load_json(name):
    return json.loads((OUT / f"{name}.json").read_text())


@st.cache_data
def options(col):
    return run(f"SELECT DISTINCT {col} AS v FROM orders ORDER BY 1").v.tolist()


def style(chart, height=260):
    return (chart.properties(height=height)
            .configure_axis(gridColor=GRID, domainColor="#c2c2c2", tickColor="#c2c2c2",
                            labelColor=INK2, titleColor=INK2, titleFontWeight="normal")
            .configure_view(strokeWidth=0)
            .configure_legend(labelColor=INK2, title=None, orient="top"))


def bars(df, x, metric, title, sort=None, select=None):
    """Bars for one metric; bars below zero are red. Optionally clickable."""
    label = M.METRICS[metric][0]
    df = df.assign(shown=[M.fmt(metric, v) for v in df[metric]])
    enc = dict(
        x=alt.X(f"{x}:N", title=title, sort=sort, axis=alt.Axis(labelAngle=0)),
        tooltip=[alt.Tooltip(f"{x}:N", title=title), alt.Tooltip("shown:N", title=label),
                 alt.Tooltip("orders:Q", title="Orders", format=",")])
    y = alt.Y(f"{metric}:Q", title=label)
    mark = alt.Chart(df).mark_bar(width={"band": 0.55 if len(df) <= 8 else 0.75}, cornerRadiusEnd=4 if len(df) <= 8 else 2).encode(
        y=y, color=alt.condition(alt.datum[metric] < 0, alt.value(RED), alt.value(BLUE)), **enc)
    if select:
        pick = alt.selection_point(name="pick", fields=[x])
        mark = mark.add_params(pick).encode(opacity=alt.condition(pick, alt.value(1), alt.value(0.35)))
    if len(df) <= 8:
        up = alt.Chart(df[df[metric] >= 0]).mark_text(dy=-8, color="#191919").encode(y=y, text="shown:N", **enc)
        down = alt.Chart(df[df[metric] < 0]).mark_text(dy=10, color="#191919").encode(y=y, text="shown:N", **enc)
        return style(mark + up + down)
    return style(mark)


st.title("🌙 Zippto Night Owl")
st.markdown("**Night orders lose ₹21.52 each. Free delivery makes it worse, and its lift is gone by the 8th week.** "
            "Day orders earn ₹97.17.")

# ---- filters: one row, apply to the Overview tab ----
f1, f2, f3, f4 = st.columns([1.3, 1.6, 1.2, 1.4])
cities = f1.multiselect("City", options("city"), placeholder="All cities")
bands = f2.multiselect("Hour band (IST)", options("hour_band"), placeholder="All hours")
weeks = f3.slider("Week (launch = week 9)", 1, 16, (9, 16))
group = f4.segmented_control("Experiment group", ["All", *GROUPS.values()], default="All") or "All"

filters = {"week_no": list(range(weeks[0], weeks[1] + 1))}
if cities:
    filters["city"] = cities
if bands:
    filters["hour_band"] = bands
if group != "All":
    filters["experiment_group"] = [k for k, v in GROUPS.items() if v == group]

KPIS = ["orders", "gmv", "aov", "margin_per_order", "repeat_rate_pct", "on_time_pct"]
tabs = st.tabs(["Overview", "Night P&L", "Experiment", "12 answers", "Data quality", "Bonus", "Ask the data"])

# ================= Overview =================
with tabs[0]:
    k = run(M.query(KPIS, None, filters)).iloc[0]
    if not k.orders:
        st.warning("No orders match these filters. Night delivery only exists from week 9.")
    else:
        for col, m in zip(st.columns(len(KPIS)), KPIS):
            shown = f"₹{k[m] / 1e7:.2f} Cr" if m == "gmv" and k[m] >= 1e7 else M.fmt(m, k[m])
            col.metric(M.METRICS[m][0], shown, border=True)
        st.caption("All numbers follow the filters above. Repeat rate = customers with 2+ orders in the selection. "
                   "Margin includes night store cost.")

        pd_split = run(M.query(KPIS, "period", filters))
        if group != "All" and "Night" in pd_split.period.tolist():
            st.info("**Reading night margin for one group:** both groups' orders share each store's nightly ₹2,300, so this is "
                    "not what nights would earn if everyone were in this group. For that, see \"If everyone paid ₹25 fee\" "
                    "in the Night P&L tab.")
        view = pd_split.rename(columns={"period": "Period", **{m: M.METRICS[m][0] for m in KPIS}})
        for m in KPIS:
            view[M.METRICS[m][0]] = [M.fmt(m, v) for v in pd_split[m]]
        st.dataframe(view, hide_index=True, width="stretch")

        metric = st.selectbox("Metric to chart", KPIS, index=3, format_func=lambda m: M.METRICS[m][0])
        cols = list(dict.fromkeys([metric, "orders"]))
        a, b = st.columns(2)
        with a:
            st.markdown("**By hour band**")
            d = run(M.query(cols, "hour_band", filters))
            st.altair_chart(bars(d, "hour_band", metric, "Hour band (IST)"), width="stretch")
        with b:
            st.markdown("**By week**")
            d = run(M.query(cols, "week_no", filters))
            st.altair_chart(bars(d, "week_no", metric, "Week"), width="stretch")

        st.markdown("#### Drill down: city → store → hour")
        a, b, c = st.columns(3)
        with a:
            st.markdown("**1. Click a city**")
            d = run(M.query(cols, "city", filters))
            ev = st.altair_chart(bars(d, "city", metric, "City", select=True), width="stretch",
                                 on_select="rerun", key="drill_city")
            picked = [p["city"] for p in ev.selection.get("pick", []) if "city" in p]
        sub = {**filters, **({"city": picked} if picked else {})}
        with b:
            st.markdown(f"**2. Click a store** ({', '.join(picked) or 'all cities'})")
            d = run(M.query(cols, "store_id", sub))
            ev = st.altair_chart(bars(d, "store_id", metric, "Store", select=True), width="stretch",
                                 on_select="rerun", key="drill_store")
            store = [p["store_id"] for p in ev.selection.get("pick", []) if "store_id" in p]
        if store:
            sub["store_id"] = store
        with c:
            st.markdown(f"**3. Hours** ({', '.join(store) or ', '.join(picked) or 'all stores'})")
            d = run(M.query(cols, "hour_ist", sub))
            st.altair_chart(bars(d, "hour_ist", metric, "Hour (IST)"), width="stretch")
        with st.expander("Table and download for this drill-down"):
            t = run(M.query(KPIS, "store_id", sub)).round(2)
            st.dataframe(t, hide_index=True, width="stretch")
            st.download_button("Download CSV", t.to_csv(index=False), "zippto_drilldown.csv")

# ================= Night P&L =================
with tabs[1]:
    st.caption("Since launch, all users. The filters above do not apply here.")
    st.subheader("Where the ₹21.52 loss per night order comes from")
    q6 = load_csv("q06_contribution_margin").set_index("period")
    a, b = st.columns([1.2, 1])
    with a:
        n = q6.loc["night"]
        steps = [("Net revenue", n.net_revenue), ("Rider", -n.rider), ("Packaging", -n.packaging),
                 ("Store cost", -n.store)]
        rows, level = [], 0.0
        for name, v in steps:
            rows.append((name, level, level + v, f"{'-' if v < 0 else ''}₹{abs(v):.2f}", "add" if v > 0 else "cost"))
            level += v
        rows.append(("Margin", 0, level, f"-₹{abs(level):.2f}", "result"))
        wf = pd.DataFrame(rows, columns=["step", "start", "end", "label", "kind"])
        wf["top"] = wf[["start", "end"]].max(axis=1)
        base = alt.Chart(wf).encode(x=alt.X("step:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)))
        st.altair_chart(style(
            base.mark_bar(size=48, cornerRadius=2).encode(
                y=alt.Y("start:Q", title="₹ per night order"), y2="end:Q",
                color=alt.Color("kind:N", legend=None, scale=alt.Scale(domain=["add", "cost", "result"],
                                                                       range=[BLUE, "#9c9c9c", RED])),
                tooltip=["step", "label"])
            + base.mark_text(dy=-8, color="#191919").encode(y="top:Q", text="label"), 320), width="stretch")
    with b:
        st.dataframe(q6.T.rename(columns={"night": "Night", "day": "Day"}).rename(index={
            "orders": "Orders", "net_revenue": "Net revenue ₹", "rider": "Rider ₹", "packaging": "Packaging ₹",
            "store": "Night store ₹", "margin_per_order": "Margin per order ₹"}), width="stretch")
        s = load_json("unit_economics_summary")
        st.markdown(f"Before store cost, a night order **earns ₹48.71**. The fixed ₹2,300 per store-night sinks it: stores "
                    f"average **{s['orders_per_store_night']:.1f}** orders a night and need "
                    f"**{s['break_even_orders_per_store_night']:.1f}** to break even.")
    st.subheader("City by city")
    pnl = load_csv("night_city_pnl")
    rupees = ["total_margin", "fee_total_margin", "fee_lo", "fee_hi"]
    pnl[rupees] = pnl[rupees].round(0).astype(int)
    st.dataframe(pnl[["city", "orders", "orders_per_store_night", "break_even_orders", "total_margin",
                      "fee_total_margin", "fee_lo", "fee_hi"]].rename(columns={
        "city": "City", "orders": "Night orders", "orders_per_store_night": "Orders per store-night",
        "break_even_orders": "Break-even", "total_margin": "8-week margin ₹",
        "fee_total_margin": "If everyone paid ₹25 fee ₹", "fee_lo": "95% low ₹", "fee_hi": "95% high ₹"}),
        hide_index=True, width="stretch",
        column_config={c: st.column_config.NumberColumn(format="localized") for c in
                       ["Night orders", "8-week margin ₹", "If everyone paid ₹25 fee ₹", "95% low ₹", "95% high ₹"]})
    st.caption("The fee scenario scales up the control group, which did pay the fee. With it, Bengaluru makes money, "
               "Mumbai is about break-even, and Gurugram and Hyderabad still lose.")
    st.subheader("Margin per order by hour band and city")
    ue = load_csv("unit_economics")
    heat = alt.Chart(ue).encode(x=alt.X("hour_band:N", title=None, axis=alt.Axis(labelAngle=0)),
                                y=alt.Y("city:N", title=None))
    st.altair_chart(style(
        heat.mark_rect(stroke="#f9f9f9", strokeWidth=2).encode(
            color=alt.Color("margin_per_order:Q", legend=None, scale=alt.Scale(
                domain=[-100, 0, 100], range=[RED, "#efefef", "#6aabf1"])),
            tooltip=["city", "hour_band", "orders", "net_revenue", "rider", "packaging", "store", "margin_per_order"])
        + heat.mark_text(color="#191919").encode(text=alt.Text("margin_per_order:Q", format=".1f")), 220),
        width="stretch")
    with st.expander("Full margin build-up table"):
        st.dataframe(ue, hide_index=True, width="stretch")

# ================= Experiment =================
with tabs[2]:
    e = load_json("experiment_summary")
    st.caption("All 42,000 assigned users, whether or not they ordered. The filters above do not apply here.")
    st.subheader("Free delivery lifted night orders 14.9% overall, but the lift faded to zero")
    wk = load_csv("experiment_weekly")
    a, b = st.columns(2)
    with a:
        st.markdown("**Weekly lift over control, with 95% interval**")
        x = alt.X("week_no:O", title="Week", axis=alt.Axis(labelAngle=0))
        tip = [alt.Tooltip("week_no", title="Week"), alt.Tooltip("lift_pct", title="Lift %", format=".1f"),
               alt.Tooltip("lift_lo", title="95% low", format=".1f"), alt.Tooltip("lift_hi", title="95% high", format=".1f")]
        base = alt.Chart(wk).encode(x=x, tooltip=tip)
        st.altair_chart(style(
            alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#9c9c9c").encode(y="y:Q")
            + base.mark_rule(color=BLUE, strokeWidth=2).encode(y=alt.Y("lift_lo:Q", title="Lift %"), y2="lift_hi:Q")
            + base.mark_circle(color=BLUE, size=90, opacity=1).encode(y="lift_pct:Q"), 300), width="stretch")
    with b:
        st.markdown("**Night orders per assigned user, by week**")
        long = wk.melt("week_no", ["free_delivery", "control"], "group", "value").replace({"group": GROUPS})
        st.altair_chart(style(alt.Chart(long).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60)).encode(
            x=x, y=alt.Y("value:Q", title="Orders per user", scale=alt.Scale(zero=False)),
            color=alt.Color("group:N", scale=GROUP_COLOR),
            tooltip=["group", "week_no", alt.Tooltip("value", format=".4f")]), 300), width="stretch")
    st.markdown(f"Weeks 1–2 after launch: **+{e['first2_lift'][0]:.0f}%**. Final week: **{abs(e['final_week_lift'][0]):.0f}%** "
                f"(95% interval {e['final_week_lift'][1]:.1f}% to {e['final_week_lift'][2]:+.1f}%). Delivery was still free "
                "that week, so the offer ending can't explain the drop. It looks like novelty wearing off.")
    st.subheader("Effect on each outcome")
    r = load_csv("experiment_effects")
    r["result"] = ["Descriptive only" if pd.isna(p) else "Clear effect" if p < .05 else "No clear effect" for p in r.p_holm]
    r["p_holm"] = ["–" if pd.isna(p) else "<0.001" if p < .001 else f"{p:.3f}" for p in r.p_holm]
    st.dataframe(r[["metric", "unit", "free_delivery", "control", "diff", "ci_lo", "ci_hi", "lift_pct", "p_holm", "result"]]
                 .round(4).rename(columns={
        "metric": "Metric", "unit": "Unit", "free_delivery": "Free delivery", "control": "Control", "diff": "Difference",
        "ci_lo": "95% low", "ci_hi": "95% high", "lift_pct": "Lift %", "p_holm": "p (Holm-adjusted)", "result": "Result"}),
        hide_index=True, width="stretch")
    st.subheader("Can we trust the split?")
    st.markdown(f"""
- **Group sizes:** {e['users_free']:,} vs {e['users_control']:,}, p = {e['srm_p']:.2f}. Consistent with a fair 50/50 split.
- **City mix:** p = {e['city_balance_p']:.2f}. **Pre-launch orders:** 3.41 vs 3.41 per user, p = 0.83.
- **Delivery:** {e['orders_with_wrong_fee']} night orders were charged the wrong fee for their group.
- **One small imbalance:** accounts in the free group are 3 days newer on average (254 vs 257 days, p = 0.009). Account age is
  almost unrelated to night orders, and adjusting for it gives the same lift ({e['adjusted_lift_pct']:.1f}%).""")

# ================= 12 answers =================
with tabs[3]:
    st.caption("Fixed definitions from the brief. The filters above do not apply here.")
    for path in sorted((ROOT / "sql/questions").glob("q*.sql")):
        sql = path.read_text(encoding="utf-8")
        st.markdown(f"**{sql.splitlines()[0].removeprefix('-- ')}**")
        st.dataframe(load_csv(path.stem), hide_index=True, width="stretch")
        with st.expander("Query"):
            st.code(sql, language="sql")

# ================= Data quality =================
with tabs[4]:
    q = load_json("data_quality")
    st.subheader("What was wrong with the raw file, and the fix")
    st.dataframe(pd.DataFrame([
        ("Duplicate orders", q["duplicate_rows"], "One row kept per order_id. Only "
         f"{q['exact_duplicate_rows']:,} are exact copies; the rest differ in city spelling or were logged in both UTC and IST."),
        ("City spellings", q["city_misspelled_rows"], "13 spellings mapped to 4 cities; every row agrees with its store's city."),
        ("UTC timestamps", q["utc_rows"], "legacy_pos rows end in Z. Added 5h30m to reach IST."),
        ("Refund rows", q["refund_rows"], "Moved to their own table, matched to the order through the '-R' id suffix. "
         "They take day/night from the original order."),
        ("Test orders", q["test_rows"], "All from C_TEST_QA. Removed."),
        ("Cancelled orders", q["cancelled_rows"], "Not delivered. Removed."),
    ], columns=["Issue", "Raw rows affected", "Fix"]), hide_index=True, width="stretch")
    st.subheader("Row count, step by step")
    st.dataframe(pd.DataFrame([
        ("Raw rows", q["raw_rows"], None), ("Remove duplicates", q["rows_after_dedupe"], -q["duplicate_rows"]),
        ("Remove test orders", q["rows_after_dedupe"] - q["test_after_dedupe"], -q["test_after_dedupe"]),
        ("Set refunds aside", q["clean_orders"] + q["cancelled_after_dedupe"], -q["refunds_after_dedupe"]),
        ("Remove cancelled = clean orders", q["clean_orders"], -q["cancelled_after_dedupe"]),
    ], columns=["Step", "Rows left", "Change"]), hide_index=True, width="stretch")
    st.info(f"Why the time zone matters: ignoring UTC would count {q['night_orders_if_utc_ignored']:,} night orders instead of "
            f"{q['night_orders_correct']:,}. Dating refunds by their own timestamp, 6 hours after the order, would move all "
            f"{q['night_refunds']:,} night refunds into the day.")

# ================= Bonus =================
with tabs[5]:
    bd = e["bonus_day"]
    st.subheader("Do night users order more during the day too? No sign of it")
    st.dataframe(pd.DataFrame({
        "Users": ["Bought at night", "Never bought at night"],
        "Day orders, 8 weeks before": [bd["buyers_pre"], bd["others_pre"]],
        "Day orders, 8 weeks after": [bd["buyers_post"], bd["others_post"]]}).round(2), hide_index=True, width="stretch")
    st.markdown(f"Night buyers' day orders changed by {bd['did']:.2f} relative to other users (95% interval "
                f"{bd['did_ci'][0]:.2f} to {bd['did_ci'][1]:+.2f}). The experiment agrees: free delivery changed day orders by "
                f"{bd['itt_diff']:+.2f} per user ({bd['itt_ci'][0]:.2f} to {bd['itt_ci'][1]:+.2f}). Both intervals include zero, "
                "so nights show neither a day-time boost nor clear cannibalisation.")
    fs = load_json("forecast_summary")
    st.subheader(f"Next 4 weeks: about {fs['nightly_forecast']:.0f} night orders a night")
    h, fc = load_csv("forecast_history"), load_csv("forecast")
    left = alt.Chart(h).mark_line(color=BLUE, strokeWidth=2).encode(
        x=alt.X("date:T", title=None), y=alt.Y("actual:Q", title="Night orders", scale=alt.Scale(domain=[400, 680])),
        tooltip=["date:T", "actual"])
    band = alt.Chart(fc).mark_area(color=ORANGE, opacity=.18).encode(x="date:T", y="lo:Q", y2="hi:Q")
    mid = alt.Chart(fc).mark_line(color=ORANGE, strokeWidth=2, strokeDash=[5, 3]).encode(
        x="date:T", y="forecast:Q", tooltip=["date:T", "forecast", "lo", "hi"])
    st.altair_chart(style(left + band + mid, 300), width="stretch")
    st.caption(f"Blue: actual. Orange: forecast with a 95% band from backtest errors. Model: {fs['model']}, the best of five in a "
               f"rolling backtest (average miss {fs['wape_pct']:.1f}%). It assumes the current offer continues. At "
               f"{fs['per_store_night']:.0f} orders per store-night, that stays below break-even.")

# ================= Ask =================
with tabs[6]:
    st.subheader("Ask the data")
    st.caption("Keyword rules turn your question into SQL and run it on the clean orders. No AI model is involved, so it can't make "
               "up a number. Defaults to the period since launch.")
    examples = ["Which city loses the most money per night order?", "Night orders by week for free delivery vs control",
                "AOV night vs day", "On-time % by hour in Mumbai", "Night repeat rate by city"]
    pick = st.pills("Try one", examples)
    typed = st.chat_input("e.g. refund rate night vs day in Hyderabad")
    question = typed or pick
    if question:
        st.chat_message("user").write(question)
        with st.chat_message("assistant"):
            res = ask.answer(db().cursor(), question)
            if res is None:
                st.write("I don't recognise a metric in that. I can answer on orders, GMV, AOV, margin, repeat rate, on-time %, "
                         "refund rate and customers, split by city, store, hour, week, day/night, promo or experiment group.")
            elif res["df"].empty:
                st.write("No orders match that question. Night delivery only exists from week 9.")
            else:
                df, m, g = res["df"], res["metric"], res["group"]
                st.markdown(f"**{res['title']}**")
                if g is None:
                    st.metric(M.METRICS[m][0], M.fmt(m, df[m][0]))
                else:
                    st.dataframe(df.assign(**{m: [M.fmt(m, v) for v in df[m]]}).rename(columns={m: M.METRICS[m][0]}),
                                 hide_index=True, width="stretch")
                with st.expander("SQL used"):
                    st.code(res["sql"], language="sql")
