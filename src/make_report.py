"""Builds report/Zippto_Night_Owl_Report.pdf from the files in outputs/. Run after the other scripts."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
OUT, REP = ROOT / "outputs", ROOT / "report"
FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for name, file in [("Body", "DejaVuSans.ttf"), ("Bold", "DejaVuSans-Bold.ttf"), ("Mono", "DejaVuSansMono.ttf")]:
    pdfmetrics.registerFont(TTFont(name, FONTS / file))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold")

INK, MUTED, BLUE, GREEN, GREY = "#191919", "#666666", "#257de0", "#00b894", "#a9b4c2"
P = ParagraphStyle("p", fontName="Body", fontSize=8.8, leading=13, textColor=INK, spaceAfter=5)
H1 = ParagraphStyle("h1", parent=P, fontName="Bold", fontSize=16, leading=20, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=P, fontName="Bold", fontSize=11, leading=15, spaceBefore=7, spaceAfter=4)
SMALL = ParagraphStyle("s", parent=P, fontSize=7.6, leading=10.5, textColor=MUTED)
CELL = ParagraphStyle("c", parent=P, fontSize=7.6, leading=10, spaceAfter=0)
CODE = ParagraphStyle("code", fontName="Mono", fontSize=6.6, leading=8.6, textColor=INK, backColor="#f5f6f8", borderPadding=5, spaceBefore=3, spaceAfter=9)

read = lambda n: pd.read_csv(OUT / f"{n}.csv")
rs = lambda x, d=2: f"{'-' if x < 0 else ''}₹{abs(x):,.{d}f}"
lakh = lambda x: f"{'-' if x < 0 else ''}₹{abs(x) / 1e5:.2f} lakh"


def grid(rows, widths):
    t = Table([[Paragraph(str(c), CELL) for c in r] for r in rows], colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f5")), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#dddddd")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def axes(w, h):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})
    fig, ax = plt.subplots(figsize=(w, h))
    ax.spines[["top", "right", "left"]].set_visible(False); ax.spines["bottom"].set_color("#cccccc")
    ax.grid(axis="y", color="#e9e9e9", lw=0.7); ax.set_axisbelow(True); ax.tick_params(length=0)
    return fig, ax


def save(fig, name, width):
    fig.tight_layout(); fig.savefig(REP / name, dpi=200); w, h = fig.get_size_inches(); plt.close(fig)
    return Image(str(REP / name), width=width * mm, height=width * mm * h / w)


def main():
    REP.mkdir(exist_ok=True)
    ans, be, eff, wk = read("answers"), read("econ_breakeven"), read("exp_effects").set_index("metric"), read("exp_weekly")
    s = read("exp_summary").set_index("metric").value
    night, day = (read("econ_by_period").set_index("period").loc[k] for k in ("Night", "Day"))
    c = be.set_index("city")
    now = be.total_cm_now.sum()
    sc, gap = read("econ_scenarios"), read("econ_q7_gap").iloc[0]
    ret, users, tz = read("exp_habit").set_index("weeks"), read("night_users_weekly"), read("timezone_proof")
    sens2, bycity = read("econ_sensitivity").set_index("kept_pct").total, read("exp_by_city")
    repeat, byhalf = ans[ans.question == 8].value.iloc[0], read("econ_recommendation_by_half").recommended_total
    freq = eff.loc["Frequency: night orders per assigned user"]
    conv = eff.loc["Conversion: % users with a night order"]
    sens, rf = read("econ_refund_sensitivity").night_cm_per_order, read("econ_refund_scenarios")
    ds, promo = read("econ_discount_scenarios"), read("econ_promo").set_index("group")
    code, none = promo.loc["NIGHT15"], promo.loc["No code"]
    sp = read("bonus_day_spillover").iloc[3]
    m_free, m_ctl = eff.loc["Night margin per order before store cost (Rs)", ["free", "control"]]
    story = []
    add = lambda *x: story.extend(x)

    # ------------------------------------------------------------------ page 1: memo
    add(Paragraph("CFO memo: should Zippto keep delivering at night?", H1),
        Paragraph("Vipul Pandey · December 2026 · Covers 28 September to 22 November 2026, the first 8 weeks", SMALL),
        Paragraph("The decision", H2),
        Paragraph("<b>Keep nights in Bengaluru and Mumbai. Charge every user the ₹25 night fee from now on. In Gurugram and Hyderabad, go from 4 night stores "
                  "to 2 each for a 4-week trial, and stop nights there if a store averages fewer than 38 orders a night.</b>", P),
        Paragraph(f"You are right that nights lose money today: {lakh(-now)} in 8 weeks. But the loss comes from too few orders per store and from the free fee, and both can be fixed.", P),
        Paragraph("Evidence", H2),
        Paragraph(f"<b>1. Each night order loses {rs(-night.cm)}. Each day order makes {rs(day.cm)}.</b> A night order earns {rs(night.variable_cm)} after rider and packaging, "
                  f"but the night stores cost {rs(night.night_store)} per order. A store needs 47 orders a night to pay for itself and gets 33.", P),
        Paragraph(f"<b>2. The loss sits in two cities.</b> Gurugram and Hyderabad get about 23 orders per store per night and make up {100 * c.total_cm_now[['Gurugram', 'Hyderabad']].sum() / now:.0f}% of the loss. "
                  f"Bengaluru gets {c.orders_per_store_night['Bengaluru']:.0f} and is almost at break-even ({rs(c.cm_per_order_now['Bengaluru'])} per order).", P),
        Paragraph(f"<b>3. Free delivery bought a short spike, not a habit.</b> It raised night orders per user by {freq.lift_pct:.1f}% (95% CI {freq.lift_low:.0f}% to {freq.lift_high:.0f}%), "
                  f"but the lift fell from {wk.lift_pct.iloc[0]:.0f}% in week 1 to zero in week 8. It brought in no clear increase in new night users. It cost {lakh(s['programme_cost_rs'])}, or {rs(s['cost_per_extra_order_rs'], 0)} for each extra order.", P),
        Paragraph("What the decision is worth", H2),
        grid([["Scenario, per 8 weeks", "Night margin", "95% range"]] +
             [[r.scenario, lakh(r.total), f"{lakh(r.total - r.plus_minus)} to {lakh(r.total + r.plus_minus)}" if r.plus_minus else "actual"] for r in sc.itertuples()], [102, 26, 42]),
        Spacer(1, 4),
        Paragraph("These assume that free-delivery users would order like the control group, who already pay ₹25. The last row is the best case. If Gurugram and Hyderabad keep only 90% of their orders, "
                  f"the total is {lakh(sens2[90])}. At 80% it is {lakh(sens2[80])}, which is worse than closing nights there.", SMALL),
        Paragraph("Risks", H2),
        Paragraph(f"<b>Closing stores may lose orders.</b> The trial pays only if Gurugram keeps {c.orders_to_keep_with_half_stores_pct['Gurugram']:.0f}% and Hyderabad {c.orders_to_keep_with_half_stores_pct['Hyderabad']:.0f}% of night orders. Check this every week.<br/>"
                  f"<b>Users losing a free fee may react worse than users who never had it.</b> Charging them still pays unless they cut night orders by more than {100 * (1 - m_free / m_ctl):.0f}%.<br/>"
                  f"<b>Refunds could change the decision.</b> The margin formula leaves them out. If a refund costs us only our 22% margin, the plan still earns {lakh(rf.recommended[1])}. If it costs the full order value, "
                  f"the plan loses {lakh(-rf.recommended[2])} and no night plan makes money. Finance should confirm which is true before you approve.<br/>"
                  f"<b>So could the NIGHT15 discount.</b> {code.share_pct:.0f}% of night orders use this code, and the formula counts only 22% of each discount. If we pay all of it, the plan loses {lakh(-ds.recommended[1])}. "
                  "The code does not come with bigger orders or more returning users, so switch it off for a random half of users during the trial.<br/>"
                  "<b>Some night orders may be moved, not new.</b> Day orders held steady after launch, which suggests they are new. But every user got nights at once, so the data cannot prove it.", P),
        Paragraph("What Growth gets right, and what it does not", H2),
        Paragraph(f"Night users do come back: {repeat:.0f}% order at night again, and {s['early_users_active_weeks_7_8_pct']:.0f}% of those who started in weeks 1 and 2 still order at night in weeks 7 and 8. "
                  f"But free delivery left no clear habit: in weeks 7 and 8, {ret.free['7-8']:.1f}% of all its users ordered at night, against {ret.control['7-8']:.1f}% of control. New night users have also dried up, from {users.first_time_night_users.iloc[0]:,} in week 1 to {users.first_time_night_users.iloc[-1]} in week 8, "
                  "so the weak cities are unlikely to grow into break-even without a change.", P),
        PageBreak())

    # ------------------------------------------------------------------ 12 answers
    f = lambda q, i=0, d=2: f"{ans[ans.question == q].value.iloc[i]:,.{d}f}"
    cities = lambda q, pre="₹": "<br/>".join(f"{i + 1}. {r['item']}: {rs(r.value)}" for i, (_, r) in enumerate(ans[ans.question == q].iterrows()))
    rows = [["#", "Question", "Answer"],
            [1, "Delivered orders after cleaning, 16 weeks", f"<b>{f(1, d=0)}</b>"],
            [2, "Net GMV by city since launch", cities(2)],
            [3, "Night share of orders since launch", f"<b>{f(3)}%</b>"],
            [4, "Average order value", f"Night <b>₹{f(4, 0)}</b> · Day <b>₹{f(4, 1)}</b>"],
            [5, "On-time %", f"Night <b>{f(5, 0)}%</b> · Day <b>{f(5, 1)}%</b>"],
            [6, "Contribution margin per order", f"Night <b>{rs(night.cm)}</b> · Day <b>{rs(day.cm)}</b>"],
            [7, "City with the most negative night margin", "<b>Hyderabad</b><br/>" + cities(7)],
            [8, "Night repeat rate (2 or more night orders)", f"<b>{f(8)}%</b>"],
            [9, "Refund rate (% of GMV)", f"Night <b>{f(9, 0)}%</b> · Day <b>{f(9, 1)}%</b>"],
            [10, "Duplicate order rows removed", f"<b>{f(10, d=0)}</b>"],
            [11, "Raw rows with UTC timestamps", f"<b>{f(11, d=0)}</b>"],
            [12, "Night orders per assigned user", f"Free delivery <b>{f(12, 0, 4)}</b> · Control <b>{f(12, 1, 4)}</b> · Lift <b>+{f(12, 2)}%</b>"]]
    add(Paragraph("The 12 questions", H1), grid(rows, [8, 72, 90]), Spacer(1, 6),
        Paragraph("How I read the questions that can be read two ways", H2),
        Paragraph("<b>Q2 and Q9:</b> a refund belongs to the order it refunds. Refunds are booked 6 hours later, so using the refund's own time would give night 3.71% and day 1.66% for Q9, because refunds of evening orders are booked after midnight. Q2 would change by less than ₹4,000 per city.<br/>"
                  "<b>Q5:</b> night orders promise 15 minutes and day orders 10. Night is slower (12.5 minutes on average against 9.1), so its higher on-time % comes from the looser promise.<br/>"
                  f"<b>Q7:</b> Hyderabad is worst, but Gurugram is only ₹1.49 behind. That gap could be chance (95% range {rs(gap.low)} to {rs(gap.high)}), so treat both cities as the same problem.<br/>"
                  "<b>Q10:</b> 3,702 counts every extra copy in the raw file. It is 3,685 if test orders are removed first, because 17 test orders were duplicated.", P),
        Paragraph("Every query is printed at the end of this report and stored in sql/questions/.", SMALL), PageBreak())

    # ------------------------------------------------------------------ data quality
    dq = read("data_quality")
    add(Paragraph("Data quality", H1),
        grid([["Issue", "Rows affected", "Fix", "Rows before", "Rows after"]] + [[r.issue.strip(), f"{r.rows_affected:,}", r.fix, f"{r.rows_before:,}", f"{r.rows_after:,}"] for r in dq.itertuples()], [58, 24, 50, 19, 19]),
        Spacer(1, 6),
        Paragraph("City and UTC counts are on raw rows. The city fix matters most: two spellings, 'bengaluru ' and 'hyderabad ', end in an invisible space, so a simple name map drops 20,665 rows without an error.", P),
        Paragraph("The time zone fix decides what counts as night: 15,619 delivered orders switch between day and night once UTC rows are moved to IST. "
                  f"<b>Proof it is right:</b> {tz.without_fix[2]:,} orders were saved by both systems. Their two times are exactly 5h30m apart without the fix and identical with it. Also, stores are shut from 04:00 to 06:00, yet {tz.without_fix[0]:,} orders fall in those hours without the fix, and none with it. "
                  f"Night orders before nights even launched go from {tz.without_fix[1]:,} to none.", P),
        Paragraph("Checks that found nothing wrong: order city against the store, rider and customer city; missing delivery times; refunds larger than the order; refunds without an order; orders before the customer signed up.", P))

    # ------------------------------------------------------------------ unit economics
    fig, ax = axes(6.6, 2.5)
    steps = [("Margin\non goods", night.margin_on_goods), ("Delivery\nfee", night.delivery_fee), ("Rider", -night.rider), ("Packaging", -night.packaging), ("Night\nstore", -night.night_store)]
    total = 0
    for i, (_, v) in enumerate(steps):
        ax.bar(i, abs(v), bottom=min(total, total + v), color=BLUE if v > 0 else GREY, width=0.62)
        ax.text(i, max(total, total + v) + 3, rs(v), ha="center"); total += v
    ax.bar(5, total, color="#1d4f8c", width=0.62); ax.text(5, 3, rs(total), ha="center", fontweight="bold")
    ax.axhline(0, color="#999999", lw=0.8); ax.set_xticks(range(6), [n for n, _ in steps] + ["Margin"]); ax.set_ylim(-32, 135); ax.set_ylabel("₹ per night order")
    add(Paragraph("Unit economics: what one night order earns", H2), save(fig, "chart_waterfall.png", 150),
        Paragraph("Margin = 22% × (GMV - discount) + delivery fee - rider - packaging - night store cost. The store cost is 16 stores × 56 nights × ₹2,300 = ₹20.6 lakh. "
                  "All 896 store-nights had at least one order, so none were left out. The data also shows 23 November, but only because 36 refunds were booked that morning, so it is not a 57th night.", P), PageBreak())
    cp = read("econ_by_city_period")
    add(Paragraph("Margin by city and hour band", H2),
        grid([["City", "Period", "Orders", "Net revenue", "Rider", "Packaging", "Night store", "Margin per order"]] +
             [[r.city, r.period, f"{r.orders:,.0f}", rs(r.net_revenue), rs(r.rider), rs(r.packaging), rs(r.night_store), f"<b>{rs(r.cm)}</b>"] for r in cp.itertuples()], [24, 16, 18, 24, 20, 20, 23, 27]), Spacer(1, 7))
    bc = read("econ_by_band_city").pivot(index="hour_band", columns="city", values="cm")
    order = ["Night 00-04", "Morning 06-12", "Afternoon 12-17", "Evening 17-22", "Late 22-24"]
    add(grid([["Margin per order", *bc.columns]] + [[b, *[rs(v) for v in bc.loc[b]]] for b in order], [42, 32, 32, 32, 32]), Spacer(1, 7),
        Paragraph("<b>Are night orders margin-positive? No.</b> They are positive before store cost in every city, and negative after it in every city. Store density decides the size of the loss.", P),
        Paragraph("Orders needed per store per night", H2),
        grid([["City", "Actual", "Break-even now", "Break-even if all pay ₹25", "Margin per order now", "Margin per order if all pay"]] +
             [[r.city, f"{r.orders_per_store_night:.1f}", f"{r.breakeven_now:.1f}", f"{r.breakeven_all_paid:.1f}", rs(r.cm_per_order_now), rs(r.cm_per_order_all_paid)] for r in be.itertuples()], [26, 20, 28, 34, 30, 32]), Spacer(1, 5),
        Paragraph(f"<b>Does the recommendation depend on the launch weeks? No.</b> Its best case is {lakh(sc.total[3])} per 8 weeks. Rebuilt from weeks 1 to 4 only it is {lakh(byhalf[0])}, and from weeks 5 to 8 only {lakh(byhalf[1])}.", P),
        Paragraph("What refunds do to each plan (night margin per 8 weeks)", H2),
        grid([["If...", "Today", "All 16 stores, all pay", "Bengaluru and Mumbai only", "Recommended"]] +
             [[r.assumption, lakh(r.today), lakh(r.all_16_stores), lakh(r.bengaluru_mumbai_only), lakh(r.recommended)] for r in rf.itertuples()], [54, 23, 33, 32, 28]), Spacer(1, 4),
        Paragraph(f"Per night order, refunds move today's margin from {rs(sens[0])} to between {rs(sens[1])} and {rs(sens[2])}.", P),
        Paragraph("What the NIGHT15 discount does to each plan (night margin per 8 weeks)", H2),
        grid([["If...", "Today", "All 16 stores, all pay", "Bengaluru and Mumbai only", "Recommended"]] +
             [[r.assumption, lakh(r.today), lakh(r.all_16_stores), lakh(r.bengaluru_mumbai_only), lakh(r.recommended)] for r in ds.itertuples()], [54, 23, 33, 32, 28]), Spacer(1, 4),
        Paragraph(f"NIGHT15 takes 15% off, up to ₹75, on {code.orders:,.0f} night orders ({rs(code.discount)} each on average). These orders are not bigger ({rs(code.aov, 0)} against {rs(none.aov, 0)}). Users whose first night order used it do not come back more "
                  f"({code.ordered_again_pct:.1f}% against {none.ordered_again_pct:.1f}%, difference {code.again_gap:+.1f} points, 95% CI {code.again_low:+.1f} to {code.again_high:+.1f}). "
                  f"With everyone paying ₹25, stopping the code pays off unless it loses more than {code.can_lose_pct:.0f}% of these orders. The code was not given at random, so this needs a test.", P), PageBreak())

    # ------------------------------------------------------------------ experiment
    fig, ax = axes(6.6, 2.6)
    ax.errorbar(wk.week_since_launch, wk.lift_pct, yerr=[wk.lift_pct - wk.lift_low, wk.lift_high - wk.lift_pct], color=GREEN, ecolor="#8fd9c8", lw=2, marker="o", ms=6, capsize=3)
    for i in (0, 7):
        ax.annotate(f"{wk.lift_pct[i]:.0f}%".replace("-0%", "0%"), (wk.week_since_launch[i], wk.lift_pct[i]), xytext=(9, 3), textcoords="offset points", fontweight="bold")
    ax.axhline(0, color="#999999", lw=0.8); ax.set_xlabel("Weeks since launch (bars show 95% CI)"); ax.set_ylabel("Lift in night orders per user, %"); ax.set_xlim(0.6, 8.6)
    rnd = read("exp_randomisation")
    pv = lambda v: "&lt;0.0001" if v < 1e-4 else "&lt;0.001" if v < 1e-3 else f"{v:.3f}"
    add(Paragraph("Experiment: free delivery against control", H1),
        Paragraph("Result: more orders from the same users, fading to nothing by week 8.", P),
        Paragraph("Was the split fair? Yes", H2),
        grid([["Check", "Free delivery vs control", "p-value"]] + [[r.check, r.result, pv(r.p_value)] for r in rnd.itertuples()], [75, 65, 30]),
        Paragraph("Effects", H2),
        grid([["Metric", "Free", "Control", "Difference (95% CI)", "p", "p corr."]] +
             [[m, f"{r.free:.3f}", f"{r.control:.3f}", f"{r['diff']:.3f} ({r.ci_low:.3f} to {r.ci_high:.3f})", pv(r.p_value), pv(r.p_holm)] for m, r in eff.iterrows()], [52, 17, 17, 46, 18, 20]),
        Spacer(1, 4),
        Paragraph("Each assigned user is one observation, including the 79% who never ordered at night. Per-order metrics use the delta method, because orders from one user are not independent. 'p corr.' is Holm's correction for testing 7 metrics.", SMALL),
        Paragraph("Novelty: the lift disappears", H2), save(fig, "chart_novelty.png", 145),
        Paragraph(f"The downward trend is statistically clear (p &lt; 0.0001). The lift was {s['lift_weeks_1_4_lift_pct']:.0f}% in weeks 1 to 4 and {s['lift_weeks_5_8_lift_pct']:.0f}% in weeks 5 to 8. The 14.9% average therefore overstates what to expect next.", P),
        Paragraph("<b>By city:</b> " + ", ".join(f"{r.city} {r.lift_pct:.0f}% ({r.lift_low:.0f}% to {r.lift_high:.0f}%)" for r in bycity.itertuples()) + ". The ranges overlap, so there is no reason to keep the free fee in one city.", P),
        PageBreak(),
        Paragraph("Habit: no lasting effect of free delivery found", H2),
        Paragraph("Share of all assigned users who ordered at night in each fortnight:", P),
        grid([["Weeks", "Free delivery", "Control", "Difference (95% CI)", "p-value"]] + [[w, f"{r.free:.1f}%", f"{r.control:.1f}%", f"{r['diff']:+.1f} ({r.ci_low:+.1f} to {r.ci_high:+.1f})", pv(r.p_value)] for w, r in ret.iterrows()], [25, 32, 32, 55, 26]),
        Paragraph("I count every assigned user, not only those who started in weeks 1 and 2. Free delivery changed who started, so comparing only starters would not be a fair test. A small lasting effect is still possible, up to about 0.8 points.", SMALL),
        Paragraph("Could the experiment result be wrong?", H2),
        Paragraph(f"<b>Conversion:</b> the test could reliably detect a change of about {s['conversion_mde_pp']:.1f} percentage points. A smaller gain in new users could be hidden: the CI runs from {conv.ci_low:.1f} to +{conv.ci_high:.1f} points.<br/>"
                  "<b>Shared stores and riders:</b> extra free-delivery orders could slow down control orders. Average delivery time was the same in both groups (12.5 minutes), so I see no sign of it.<br/>"
                  "<b>Week 8 is one week:</b> its CI is -7% to +7%. A small lasting lift is possible. Weeks 7 and 8 together give 3.7% (CI -2% to +10%).<br/>"
                  "<b>What it does not test:</b> whether nights should exist. Everyone got night delivery. Only the fee was random.<br/>"
                  "<b>Total margin:</b> free delivery lowered total margin per user by ₹7.47 (p = 0.020), but this does not survive the correction for 7 tests (p = 0.081). The night margin loss does.", P))

    # ------------------------------------------------------------------ bonus
    fc, bt = read("bonus_forecast"), read("bonus_forecast_backtest").groupby("method").mape_pct.mean().sort_values()
    add(Paragraph("Bonus", H1),
        Paragraph("Do night users order more in the day? No", H2),
        Paragraph(f"Compared with other users, night users' day orders changed by {sp.change:.3f} per user after launch (95% CI {sp.ci_low:.3f} to {sp.ci_high:.3f}). Free night delivery did not move day orders either (p = 0.28). The night habit has not spread to the day.", P),
        Paragraph("Night demand for the next 4 weeks", H2),
        grid([["Week starting", "Forecast orders", "95% range", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]] +
             [[r.week_start, f"{r.forecast_orders:,.0f}", f"{r.low:,.0f} to {r.high:,.0f}", f"{r.Bengaluru:,.0f}", f"{r.Mumbai:,.0f}", f"{r.Gurugram:,.0f}", f"{r.Hyderabad:,.0f}"] for r in fc.itertuples()], [27, 27, 34, 20, 20, 21, 21]),
        Spacer(1, 4),
        Paragraph(f"I tested four methods on held-out fortnights. {fc.method[0]} had the lowest daily error ({bt.iloc[0]:.1f}%, against {bt.iloc[-1]:.1f}% for the worst). The forecast is flat because the launch bump is over. Trained on the first 28 nights only, it predicted the last 28 within {abs(read('bonus_forecast_28day_check').error_pct[0]):.0f}%. It assumes the same stores and fees, so it does not include the changes in the memo.", P),
        Paragraph("Decision simulator", H2),
        Paragraph("The dashboard lets the CFO change the fee, rider cost, stores open and orders lost, and see the 8-week margin. It starts on the recommendation in the memo.", P),
        Paragraph("Ask the data", H2),
        Paragraph("The dashboard has a box that turns a plain-English question into a visible SQL query. It uses fixed rules, not a language model. It shows how it read the question, and refuses if any word is not understood.", P))

    # ------------------------------------------------------------------ AI
    add(PageBreak(), Paragraph("AI judgment", H1),
        Paragraph("<b>Where AI helped.</b> I used Claude Code to write most of the SQL, statistics code, dashboard and report script, and to suggest checks.", P),
        Paragraph("<b>Where it was wrong.</b> The first AI version mapped 8 city spellings and missed Bombay, BLR, Hyd and the two names with a hidden trailing space. Those orders lost their city without any error. "
                  "It reported Hyderabad's net GMV as ₹1.18 crore (correct: ₹1.68 crore) and its night margin as -₹93.57 (correct: -₹52.14). It also reported a 14.9% lift without noticing that the lift had faded to zero. "
                  "Its own 'validation' script compared the answers with the same hard-coded answers and printed a score of 100/100.", P),
        Paragraph("<b>How it was caught.</b> I asked Claude Code to audit the first version from scratch instead of trusting it. The memo's cost lines did not add up: 16 stores × 56 nights × ₹2,300 is ₹70 per order, not the ₹18 it showed. "
                  "Comparing each order's city with its store's city then exposed the missing rows. That check also caught the trailing spaces, which the audit's own first city map had missed.", P),
        Paragraph("<b>A second mistake, found in review.</b> The first 'Ask the data' box ignored words it did not know, so 'GMV in October' returned the total for all months. It now understands months and dates, and refuses any word it does not know. Tests cover this.", P),
        Paragraph("<b>Where I overruled AI.</b> I had a different AI agent review the first version. It said the correct night margin was -₹84. The data says otherwise: that would need only 15,529 night orders, and there are 29,343. "
                  "Its city fix still lost 20,665 rows with trailing spaces, and its date fix would have treated 238,025 IST orders as UTC. I kept -₹21.52.", P),
        Paragraph("<b>A blind check.</b> I gave another AI (Kimi) only the raw files, without my answers. It matched me on 8 questions. On Q6 and Q7 it counted 57 nights, but 23 November has refunds and no orders. On Q9 it used the refund's own time and swapped the night and day labels. "
                  "I kept my answers, but the comparison showed that my note on Q9 was wrong, and I corrected it.", P),
        Paragraph("<b>A mistake in the method.</b> The first habit table, written with Claude Code, compared only users who started in weeks 1 and 2. A second review by Claude Code and DeepSeek questioned it, and the data showed the problem: free delivery had changed who started (13.6% against 11.3%). The table now compares all assigned users. The conclusion did not change.", P),
        Paragraph("<b>A gap found late.</b> The AI reviews on 22 December led to many checks, but none measured who pays for the NIGHT15 discount. Claude Code measured it on 24 December, when I asked for one more check against the brief. It is now a risk in the memo, because it can turn the plan from a gain into a loss.", P),
        Paragraph("<b>How the final numbers are checked.</b> tests/test_answers.py recalculates all 12 answers from the raw files in pandas. It shares no code with the SQL and takes the city from the store list instead of the messy column. Both versions agree. The experiment intervals were also checked by resampling users 1,000 times, and matched.", P), PageBreak())

    # ------------------------------------------------------------------ appendix
    add(Paragraph("Appendix: queries", H1),
        Paragraph("The questions run on tables built by sql/01_clean.sql and sql/02_margin.sql, which are in the repository.", P))
    for i in range(1, 13):
        add(Preformatted((ROOT / "sql" / "questions" / f"q{i:02d}.sql").read_text(encoding="utf-8").strip(), CODE))

    def footer(canvas, doc):
        canvas.setFont("Body", 7); canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(20 * mm, 10 * mm, "Zippto Night Owl"); canvas.drawRightString(190 * mm, 10 * mm, f"{doc.page}")
    SimpleDocTemplate(str(REP / "Zippto_Night_Owl_Report.pdf"), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=16 * mm, bottomMargin=17 * mm,
                      title="Zippto Night Owl: report and CFO memo", author="Vipul Pandey").build(story, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    main()
