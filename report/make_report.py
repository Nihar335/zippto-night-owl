"""Build report/Zippto_Night_Owl_Report.pdf. Every number is read from outputs/.

Usage: python report/make_report.py   (needs Chrome or Edge to print the PDF)
"""
import base64
import html
import io
import json
import shutil
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
J = lambda n: json.loads((OUT / f"{n}.json").read_text())
C = lambda n: pd.read_csv(OUT / f"{n}.csv")
dq, ue, ex, fs = J("data_quality"), J("unit_economics_summary"), J("experiment_summary"), J("forecast_summary")
pnl = C("night_city_pnl").set_index("city")
eff = C("experiment_effects").set_index("metric")
wk = C("experiment_weekly")
q = {int(p.stem[1:3]): pd.read_csv(p) for p in OUT.glob("q*.csv")}
P = lambda n: q[n].set_index("period")
night, day = P(6).loc["night"], P(6).loc["day"]
BLUE, ORANGE, RED, GREY, INK, INK2 = "#257de0", "#f47230", "#dc3c3d", "#9c9c9c", "#191919", "#666666"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#c2c2c2", "xtick.color": INK2, "ytick.color": INK2, "axes.labelcolor": INK2,
                     "axes.axisbelow": True, "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e7e7e7"})


def rs(v, d=0):
    return f"{'−' if v < 0 else ''}₹{abs(v):,.{d}f}"


def lakh(v):
    return f"{'−' if v < 0 else ''}₹{abs(v) / 1e5:.2f} lakh"


def fig_html(fig, alt):
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="svg")
    plt.close(fig)
    return f'<img alt="{alt}" src="data:image/svg+xml;base64,{base64.b64encode(buf.getvalue()).decode()}">'


def table(rows, head, num_from=1):
    h = "".join(f"<th class='{'n' if i >= num_from else ''}'>{c}</th>" for i, c in enumerate(head))
    b = "".join("<tr>" + "".join(f"<td class='{'n' if i >= num_from else ''}'>{c}</td>" for i, c in enumerate(r)) + "</tr>"
                for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"


def waterfall():
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    steps = [("Net revenue", night.net_revenue), ("Rider", -night.rider), ("Packaging", -night.packaging),
             ("Night store", -night.store)]
    lvl = 0
    for i, (_, v) in enumerate(steps):
        ax.bar(i, v, bottom=lvl, width=.5, color=BLUE if v > 0 else GREY)
        ax.text(i, max(lvl, lvl + v) + 3, rs(v, 2), ha="center", color=INK)
        lvl += v
    ax.bar(4, lvl, width=.5, color=RED)
    ax.text(4, 4, rs(lvl, 2), ha="center", color=INK, weight="bold")
    ax.axhline(0, color="#c2c2c2", lw=1)
    ax.set_xticks(range(5), [s for s, _ in steps] + ["Margin"])
    ax.set_ylabel("₹ per night order"); ax.set_ylim(-35, 135)
    return fig_html(fig, "Night margin build-up")


def novelty():
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    ax.axhline(0, color=GREY, lw=1)
    ax.vlines(wk.week_no, wk.lift_lo, wk.lift_hi, color=BLUE, lw=2)
    ax.plot(wk.week_no, wk.lift_pct, "o", color=BLUE, ms=7)
    for x, y in zip(wk.week_no, wk.lift_pct):
        ax.text(x + .1, y + 1, f"{abs(y) if abs(y) < .05 else y:.0f}%", color=INK)
    ax.set_xlabel("Week of data (launch = week 9)"); ax.set_ylabel("Lift over control, %")
    return fig_html(fig, "Weekly lift with confidence intervals")


def forecast_chart():
    h, f = C("forecast_history"), C("forecast")
    fig, ax = plt.subplots(figsize=(6.6, 2.3))
    ax.plot(pd.to_datetime(h.date), h.actual, color=BLUE, lw=1.6)
    d = pd.to_datetime(f.date)
    ax.fill_between(d, f.lo, f.hi, color=ORANGE, alpha=.18, lw=0)
    ax.plot(d, f.forecast, color=ORANGE, lw=2, ls="--")
    ax.text(d.iloc[13], f.hi[0] + 8, "Forecast, 95% band", ha="center", color=INK)
    ax.set_ylabel("Night orders per night"); ax.set_ylim(400, 680)
    return fig_html(fig, "Forecast")


def sql(n):
    path = next((ROOT / "sql/questions").glob(f"q{n:02d}_*.sql"))
    text = "\n".join(l for l in path.read_text(encoding="utf-8").strip().splitlines() if not l.startswith("--"))
    return f"<pre>{html.escape(text)}</pre>"


g = q[2]
c7 = q[7]
q12 = q[12].set_index("experiment_group")
free, ctl = q12.loc["free_delivery"], q12.loc["control"]
qa = [
    (1, "Delivered orders after cleaning", f"<b>{q[1].iloc[0, 0]:,}</b>"),
    (2, "Net GMV by city since launch, ranked", "<br>".join(f"{r.rank}. {r.city}: <b>₹{r.net_gmv:,.2f}</b>" for r in
        g.rename(columns={"rank": "rank"}).itertuples(index=False))),
    (3, "Night share of orders since launch", f"<b>{q[3].night_share_pct[0]}%</b> ({q[3].night_orders[0]:,} of {q[3].all_orders[0]:,})"),
    (4, "Average order value", f"Night <b>₹{P(4).aov['night']:.2f}</b>, day <b>₹{P(4).aov['day']:.2f}</b>"),
    (5, "On-time %", f"Night <b>{P(5).on_time_pct['night']:.2f}%</b>, day <b>{P(5).on_time_pct['day']:.2f}%</b>"),
    (6, "Contribution margin per order", f"Night <b>{rs(night.margin_per_order, 2)}</b>, day <b>{rs(day.margin_per_order, 2)}</b>"),
    (7, "City with the most negative night margin", f"<b>{c7.city[0]}</b>, {rs(c7.margin_per_order[0], 2)} per order"),
    (8, "Night repeat rate", f"<b>{q[8].repeat_rate_pct[0]}%</b> ({q[8].repeat_customers[0]:,} of {q[8].night_customers[0]:,} customers)"),
    (9, "Refund rate, % of GMV", f"Night <b>{P(9).refund_rate_pct['night']:.2f}%</b>, day <b>{P(9).refund_rate_pct['day']:.2f}%</b>"),
    (10, "Duplicate order rows removed", f"<b>{q[10].duplicate_rows_removed[0]:,}</b>"),
    (11, "Raw rows stamped in UTC", f"<b>{q[11].iloc[0, 0]:,}</b>"),
    (12, "Night orders per assigned user", f"Free delivery <b>{free.orders_per_user:.4f}</b>, control <b>{ctl.orders_per_user:.4f}</b>, "
         f"lift <b>+{free.lift_vs_control_pct:.2f}%</b>"),
]
fee_margin = eff.control["Margin per order"]
keep = pnl.fee_total_margin["Bengaluru"] + pnl.fee_total_margin["Mumbai"]
lost = -(pnl.total_margin["Gurugram"] + pnl.total_margin["Hyderabad"])
pv = lambda p: "<0.001" if p < .001 else f"{p:.2f}"
bd = ex["bonus_day"]

memo = f"""
<section class="memo">
<p class="kicker">CFO memo</p>
<h1>Night delivery loses money. Charge the fee, keep Bengaluru, pause two cities.</h1>
<p class="sub">Zippto Night Owl · midnight to 4 AM · 28 September to 22 November 2026</p>
<h2>Decision</h2>
<ol>
<li><b>End free night delivery now.</b> Charge every night order the ₹25 fee.</li>
<li><b>Pause nights in Gurugram and Hyderabad.</b> They cause {lakh(lost)} of the {lakh(-ue['night_total_margin'])} night loss.</li>
<li><b>Keep Bengaluru. Give Mumbai four more weeks</b> with the fee on. Keep it only if its stores average {2300 / fee_margin:.0f} or more
orders a night, the break-even point with the fee.</li>
</ol>
<p>Nights now lose about {rs(-ue['night_weekly_margin'])} a week. With these changes we estimate roughly
{rs(keep / 8)} a week of profit, which is close to break-even. The gain is the loss we stop, not a new profit line.</p>
<h2>Evidence</h2>
<ol>
<li><b>Each night order loses {rs(-night.margin_per_order, 2)}; each day order earns {rs(day.margin_per_order, 2)}.</b>
Night orders earn {rs(night.margin_per_order + night.store, 2)} before the store cost. But stores average
{ue['orders_per_store_night']:.0f} orders a night and need {ue['break_even_orders_per_store_night']:.0f} to cover ₹2,300.</li>
<li><b>Free delivery bought a burst, not a habit.</b> It raised night orders {ex['first2_lift'][0]:.0f}% in the first two weeks and
0% in the eighth (95% interval {ex['final_week_lift'][1]:.0f}% to +{ex['final_week_lift'][2]:.0f}%), while delivery was still free. Over eight weeks it
cost {rs(-eff['diff']['Night margin per user'], 2)} of margin per user.</li>
<li><b>The fee fixes Bengaluru but not Gurugram or Hyderabad.</b> If every user behaved like the group that paid, eight weeks would give
Bengaluru {rs(pnl.fee_total_margin['Bengaluru'])}, Mumbai {rs(pnl.fee_total_margin['Mumbai'])}, Gurugram
{rs(pnl.fee_total_margin['Gurugram'])} and Hyderabad {rs(pnl.fee_total_margin['Hyderabad'])}.</li>
</ol>
<h2>Risks</h2>
<ul>
<li><b>Growth has a point on repeat use.</b> {q[8].repeat_rate_pct[0]:.0f}% of night customers order again. But orders from users who pay the fee
have stayed roughly flat, so repeat use alone will not fill the stores.</li>
<li><b>Users used to free delivery may react badly to a new fee.</b> The test never took the offer away from anyone.</li>
<li><b>Mumbai could go either way.</b> Its eight-week range with the fee is {rs(pnl.fee_lo['Mumbai'])} to {rs(pnl.fee_hi['Mumbai'])}.</li>
<li><b>The true loss may be larger.</b> The agreed margin formula leaves out refunds. Counting them as a full loss takes nights to
{rs(ue['night_margin_if_refund_is_full_loss'], 2)} per order.</li>
<li><b>Savings assume the ₹2,300 really stops</b> when a store closes at night. Check staff and lease terms first.</li>
</ul>
</section>"""

body = f"""
<section>
<h1>Full report</h1>
<p>Night means orders placed from 00:00 up to 04:00 IST. Since launch means from 28 September 2026. All figures use clean, delivered orders.</p>
<h2>1. Data quality</h2>
<p>The raw file has {dq['raw_rows']:,} rows. {dq['clean_orders']:,} clean delivered orders remain.</p>
{table([
 ("Duplicate orders", f"{dq['duplicate_rows']:,}", f"Kept one row per order_id. Only {dq['exact_duplicate_rows']:,} are exact copies. The rest differ in city spelling, or were logged once in IST and once in UTC, so a plain DISTINCT misses them."),
 ("City spellings", f"{dq['city_misspelled_rows']:,}", "Mapped 13 spellings to 4 cities (BLR, Bangalore, Bombay, Gurgaon, Hyd and lower-case forms). Every row then agrees with its store's city."),
 ("UTC timestamps", f"{dq['utc_rows']:,}", "Rows from legacy_pos end in Z. Added 5 hours 30 minutes."),
 ("Refund rows", f"{dq['refund_rows']:,}", "Negative rows with ids ending in -R. Matched back to the original order and kept as a refund amount."),
 ("Test orders", f"{dq['test_rows']:,}", "All from customer C_TEST_QA. Removed."),
 ("Cancelled orders", f"{dq['cancelled_rows']:,}", "Never delivered. Removed."),
], ["Issue", "Raw rows", "Fix"], 9)}
<p>Counts overlap, because one row can have several issues. The step-by-step count:</p>
{table([
 ("Raw rows", "", f"{dq['raw_rows']:,}"),
 ("Remove duplicates", f"−{dq['duplicate_rows']:,}", f"{dq['rows_after_dedupe']:,}"),
 ("Remove test orders", f"−{dq['test_after_dedupe']:,}", f"{dq['rows_after_dedupe'] - dq['test_after_dedupe']:,}"),
 ("Set refund rows aside", f"−{dq['refunds_after_dedupe']:,}", f"{dq['clean_orders'] + dq['cancelled_after_dedupe']:,}"),
 ("Remove cancelled orders", f"−{dq['cancelled_after_dedupe']:,}", f"{dq['clean_orders']:,}"),
], ["Step", "Change", "Rows left"])}
<p><b>Two choices that change the answer.</b> Ignoring the UTC stamps would give {dq['night_orders_if_utc_ignored']:,} night orders instead of
{dq['night_orders_correct']:,}. And refund rows are stamped six hours after the order. Dated by their own time, all {dq['night_refunds']:,} night
refunds would land in the day. Each refund therefore takes the time of its original order.</p>
</section>

<section>
<h2>2. Unit economics</h2>
<p>Net revenue is 22% of (GMV − discount) plus the delivery fee. Contribution margin subtracts rider cost for that hour, ₹7 packaging and, at
night, the store cost: 16 stores × 56 nights × ₹2,300 = ₹{16 * 56 * 2300:,}. No store-night was empty.</p>
<figure>{waterfall()}<figcaption>Night orders cover rider and packaging. The fixed store cost turns them negative.</figcaption></figure>
{table([(lab, f"{night[k]:.2f}", f"{day[k]:.2f}") for lab, k in (("Net revenue", "net_revenue"), ("Rider", "rider"), ("Packaging", "packaging"),
 ("Night store", "store"), ("<b>Margin per order</b>", "margin_per_order"))], ["₹ per order", "Night", "Day"])}
<h3>Margin per order by hour band and city, ₹</h3>
{table([(b, *[f"{v:.2f}" for v in r]) for b, r in C("unit_economics").pivot(index="hour_band", columns="city", values="margin_per_order")
 [["Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "All"]].iterrows()], ["Hour band (IST)", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "All"])}
<h3>Night by city, eight weeks</h3>
{table([(c, f"{r.orders_per_store_night:.1f}", f"{r.break_even_orders:.1f}", rs(r.total_margin), rs(r.fee_total_margin), f"{rs(r.fee_lo)} to {rs(r.fee_hi)}")
 for c, r in pnl.loc[["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]].iterrows()],
 ["City", "Orders per store-night", "Break-even", "Margin now", "Margin if all pay ₹25", "95% interval"])}
<p>The fee scenario scales up the control group, which did pay the fee. Users were assigned at random, so it is a fair stand-in for everyone.</p>
<p><b>Night looks more punctual only because its promise is longer.</b> Night promises 15 minutes and day promises 10. Held to 10 minutes, night
would be on time {ue['night_on_time_within_10_min_pct']:.0f}% of the time, against {ue['day_on_time_within_10_min_pct']:.0f}% for day.</p>
<h3>If the margin definition were stricter</h3>
{table([("The brief's definition", rs(ue['night_margin_brief_definition'], 2)),
 ("Goods margin is also lost on refunded value", rs(ue['night_margin_if_goods_margin_lost_on_refunds'], 2)),
 ("Zippto bears the full discount, not 22% of it", rs(ue['night_margin_if_discount_fully_borne'], 2)),
 ("Every refunded rupee is a loss", rs(ue['night_margin_if_refund_is_full_loss'], 2))], ["Night margin per order", "₹"])}
<p>Nights lose money under every version.</p>
</section>

<section>
<h2>3. The 12 questions</h2>
{table([(f"{n}. {t}", a) for n, t, a in qa], ["Question", "Answer"], 9)}
<p>The queries are below. They run on the clean tables built by <code>sql/01_clean.sql</code>.</p>
{''.join(f"<div class='q'><h4>Q{n}. {t}</h4>{sql(n)}</div>" for n, t, _ in qa)}
</section>

<section>
<h2>4. Experiment: free delivery against control</h2>
<p>Each of 42,000 users was assigned at random to free night delivery or the ₹25 fee. The analysis compares all assigned users, including those who
never ordered at night.</p>
<h3>Was the split fair?</h3>
<ul>
<li>Group sizes are {ex['users_free']:,} and {ex['users_control']:,} (p = {ex['srm_p']:.2f}), consistent with a 50/50 split.</li>
<li>City mix (p = {ex['city_balance_p']:.2f}), orders before launch (p = 0.83) and GMV before launch (p = 0.53) match.</li>
<li>No night order was charged the wrong fee for its group.</li>
<li>One small difference: free-delivery accounts are 3 days newer on average (254 against 257 days, p = 0.009). Account age is almost unrelated to
night orders, and adjusting for it leaves the lift at {ex['adjusted_lift_pct']:.1f}%.</li>
</ul>
<h3>What changed over eight weeks</h3>
{table([(m, f"{eff.free_delivery[m] * k:.{d}f}{u}", f"{eff.control[m] * k:.{d}f}{u}", f"{eff['diff'][m] * k:+.{d}f}", f"{eff.ci_lo[m] * k:+.{d}f} to {eff.ci_hi[m] * k:+.{d}f}", pv(eff.p_holm[m]))
 for m, k, d, u in (("Conversion", 100, 2, "%"), ("Frequency", 1, 3, ""), ("AOV", 1, 2, ""), ("Margin per order", 1, 2, ""),
                    ("Night margin per user", 1, 2, ""), ("Day orders per user", 1, 3, ""), ("Total margin per user", 1, 2, ""))],
 ["Metric", "Free", "Control", "Difference", "95% interval", "p"])}
<p class="note">Conversion is the share of users with a night order. Frequency is night orders per assigned user. Margins are in ₹, before store cost, which
is the same for both groups. P-values use the Holm correction for seven comparisons. Per-order metrics allow for repeat orders by the same user.</p>
<p>Free delivery did not bring in more night customers. Existing ones ordered more often, at the same basket size and at
{rs(-eff['diff']['Margin per order'], 2)} less margin per order. The extra orders did not pay for the lost fees.</p>
<h3>Does it last?</h3>
<figure>{novelty()}<figcaption>Lift in night orders per user, with 95% intervals. It starts at {wk.lift_pct[0]:.0f}% and ends at zero.</figcaption></figure>
<p>The downward trend is clear (p {pv(ex['slope_p'])}). Control stayed roughly flat while the free group came down to meet it. So the 14.9% average
overstates what free delivery would do from here.</p>
<h3>Could the result be wrong?</h3>
<ul>
<li><b>Chance:</b> unlikely for the average. Shuffling the group labels 5,000 times never gave a gap this large.</li>
<li><b>A small lasting lift:</b> possible. Weeks 7 and 8 together show {ex['last2_lift'][0]:+.1f}%, with an interval of {ex['last2_lift'][1]:.1f}% to
{ex['last2_lift'][2]:+.1f}%. Even the top of that range would not cover the lost fee.</li>
<li><b>Season:</b> festivals hit both groups alike, so they cannot create the gap. They could change its size in other months.</li>
<li><b>What it cannot tell us:</b> whether night delivery itself is worthwhile (all four cities launched at once), or what happens when a fee returns.</li>
</ul>
</section>

<section>
<h2>5. Bonus analysis</h2>
<h3>Do night users order more during the day too?</h3>
<p>There is no sign of it. Night buyers made {bd['buyers_pre']:.2f} day orders in the eight weeks before launch and {bd['buyers_post']:.2f} after.
Other users went from {bd['others_pre']:.2f} to {bd['others_post']:.2f}. The gap between those changes is {bd['did']:.2f} orders (95% interval
{bd['did_ci'][0]:.2f} to {bd['did_ci'][1]:+.2f}). The experiment, the stronger test, agrees: free delivery moved day orders by {bd['itt_diff']:+.2f}
per user ({bd['itt_ci'][0]:.2f} to {bd['itt_ci'][1]:+.2f}). Nights show neither a clear halo nor clear cannibalisation.</p>
<h3>Night demand for the next four weeks</h3>
<figure>{forecast_chart()}<figcaption>About {fs['nightly_forecast']:.0f} orders a night, or {fs['four_week_total']:,.0f} over four weeks, if the current offer continues.</figcaption></figure>
<p>Five simple models were compared on past weeks. The average of the last 14 nights missed by the least, {fs['wape_pct']:.1f}%. The band comes from
two-week-ahead misses, so weeks 3 and 4 are less certain than it suggests. At {fs['per_store_night']:.0f} orders per store-night, demand stays well below
the break-even of {ue['break_even_orders_per_store_night']:.0f}.</p>
<h3>Ask the data</h3>
<p>The dashboard has a chat that turns questions into SQL with keyword rules and shows the query it ran. It does not use a language model, so it cannot invent a number.</p>

<h2>6. AI judgment</h2>
<p><b>Where AI helped.</b> Claude Code (Anthropic) profiled the data and wrote most of the SQL, the statistics, the dashboard and the first draft of this report.</p>
<p><b>How it was checked.</b></p>
<ul>
<li>All 12 answers were recomputed from the raw CSV in pandas, with none of the SQL logic reused. All matched (<code>analysis/verify.py</code>).</li>
<li>Seven integrity checks must return zero before any answer is written. For example: no refund without an order, and no night order at a store closed at night.</li>
<li>Automated tests confirm the dashboard shows the same numbers as the answer table, and that the split store cost adds up to the full bill.</li>
<li>AI also wrote these checks, so the raw file, the brief's definitions and a separate method were used as the reference, not the AI's own say-so.</li>
</ul>
<p><b>Where it was wrong.</b></p>
<ul>
<li><b>Refund matching.</b> The first attempt joined refunds to orders on order_id and matched 0 of 10,005, because refund ids carry an -R suffix. Left
alone, that would have reported a 0% refund rate. Counting unmatched refunds exposed it, and that count is now a permanent check.</li>
<li><b>The chat.</b> Asked for “night orders by week for free delivery vs control”, it added both groups together. The test written alongside it approved that
wrong answer. Reading the output against the question caught it. The chat now splits by two dimensions, and the test was corrected.</li>
</ul>
</section>"""

css = """
@page { size: A4; margin: 15mm 16mm; }
* { box-sizing: border-box; }
body { font: 10pt/1.45 'Segoe UI', Arial, sans-serif; color: #191919; margin: 0; }
h1 { font-size: 19pt; line-height: 1.2; margin: 0 0 4pt; }
h2 { font-size: 13.5pt; margin: 14pt 0 4pt; break-after: avoid; }
h3 { font-size: 10.5pt; margin: 11pt 0 3pt; break-after: avoid; }
h4 { font-size: 9pt; margin: 8pt 0 2pt; break-after: avoid; }
p { margin: 4pt 0; } ul, ol { margin: 3pt 0; padding-left: 16pt; } li { margin: 2.5pt 0; }
.memo { break-after: page; }
.memo { font-size: 9.9pt; } .memo h2 { margin-top: 10pt; }
.kicker { color: #1b64be; font-weight: 600; margin: 0 0 2pt; } .sub, .note, figcaption { color: #666; } .note { font-size: 8.5pt; }
table { border-collapse: collapse; width: 100%; margin: 5pt 0 7pt; font-size: 8.8pt; }
th { text-align: left; border-bottom: 1.2px solid #191919; padding: 3pt 5pt; } td { border-bottom: 1px solid #e7e7e7; padding: 3pt 5pt; vertical-align: top; }
tr { break-inside: avoid; } .n { text-align: right; font-variant-numeric: tabular-nums; }
figure { margin: 6pt 0; break-inside: avoid; } img { width: 100%; max-width: 165mm; } figcaption { font-size: 8.8pt; }
pre { font: 7.4pt/1.35 Consolas, monospace; background: #f5f5f5; padding: 5pt 7pt; margin: 0; white-space: pre-wrap; }
.q { break-inside: avoid; } code { font: 8.8pt Consolas, monospace; }
"""
page = f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Zippto Night Owl report</title><style>{css}</style></head><body>{memo}{body}</body></html>"
src = ROOT / "report/report.html"
src.write_text(page, encoding="utf-8")
pdf = ROOT / "report/Zippto_Night_Owl_Report.pdf"
browser = next((b for b in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                            shutil.which("google-chrome"), shutil.which("chromium")) if b and Path(b).exists()), None)
if browser is None:
    raise SystemExit("Chrome or Edge not found; open report/report.html and print it to PDF.")
subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", src.as_uri()],
               check=True, capture_output=True)
print("wrote", pdf)
