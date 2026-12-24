"""Zippto Night Owl dashboard. Run: streamlit run app.py"""
import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from ask import EXAMPLES, to_sql          # noqa: E402
from economics import BANDS, HOUR_TO_BAND, TRIAL, simulate  # noqa: E402

NIGHT, DAY, FREE, CONTROL = "#257de0", "#f47230", "#00b894", "#f2a600"   # one colour per entity, everywhere
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
GROUP_NAMES = {"free_delivery": "Free delivery", "control": "Control"}

st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")


@st.cache_data
def load():
    o = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
    o["hour_band"] = o.hour_ist.map(HOUR_TO_BAND)
    o["on_time"] = o.delivered_minutes <= o.promised_minutes
    return o


@st.cache_data
def table(name):
    return pd.read_csv(ROOT / "outputs" / f"{name}.csv")


def rupees(x, digits=0):
    return f"{'-' if x < 0 else ''}₹{abs(x):,.{digits}f}"


def big_rupees(x):
    sign, size = "-" if x < 0 else "", abs(x)
    return f"{sign}₹{size / 1e7:,.2f} Cr" if size >= 1e7 else f"{sign}₹{size / 1e5:,.2f} L" if size >= 1e4 else rupees(x)


def style(fig, title, y=None, x=None, height=340):
    fig.update_layout(title=dict(text=title, font=dict(size=16, color=INK)), height=height, margin=dict(l=10, r=10, t=70, b=10),
                      plot_bgcolor="#ffffff", paper_bgcolor="#ffffff", font=dict(color=MUTED, size=13), barcornerradius=4,
                      bargap=0.3, legend=dict(orientation="h", y=1.1, x=0, title=None), hoverlabel=dict(bgcolor="#ffffff"))
    fig.update_yaxes(title=y, gridcolor=GRID, zerolinecolor="#999999")
    fig.update_xaxes(title=x, showgrid=False)
    return fig


def show(fig, key):
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def metrics_by(frame, keys):
    """The six dashboard metrics for any grouping."""
    g = frame.groupby(keys, observed=True)
    out = g.agg(orders=("gmv", "size"), gmv=("gmv", "sum"), aov=("gmv", "mean"), margin_per_order=("cm", "mean"),
                total_margin=("cm", "sum"), on_time_pct=("on_time", "mean"))
    out["on_time_pct"] *= 100
    per_customer = frame.groupby([*([keys] if isinstance(keys, str) else keys), "customer_id"], observed=True).size()
    out["repeat_pct"] = 100 * (per_customer >= 2).groupby(level=list(range(per_customer.index.nlevels - 1))).mean()
    return out.reset_index()


COLUMNS = {
    "city": "City", "store_id": "Store", "order_date": "Date",
    "orders": st.column_config.NumberColumn("Orders", format="localized"),
    "gmv": st.column_config.NumberColumn("GMV (₹)", format="localized", step=1),
    "aov": st.column_config.NumberColumn("AOV (₹)", format="%.0f"),
    "margin_per_order": st.column_config.NumberColumn("Margin / order (₹)", format="%.2f"),
    "total_margin": st.column_config.NumberColumn("Total margin (₹)", format="localized", step=1),
    "on_time_pct": st.column_config.NumberColumn("On-time %", format="%.1f"),
    "repeat_pct": st.column_config.NumberColumn("Repeat %", format="%.1f"),
}

orders = load()
st.title("🌙 Zippto Night Owl")
night_row = table("econ_by_period").set_index("period").loc["Night"]
st.markdown(f"**Night orders lose {rupees(-night_row.cm, 2)} each.** They earn {rupees(night_row.variable_cm, 2)} before store cost, but the night stores cost {rupees(night_row.night_store, 2)} per order. "
            "Bengaluru and Mumbai are close to break-even. Gurugram and Hyderabad have half the orders they need.")

# ---------------------------------------------------------------- filters (apply to Overview and Drill-down)
f1, f2, f3, f4 = st.columns([2, 2, 2, 2])
cities = f1.multiselect("City", sorted(orders.city.unique()), placeholder="All cities")
bands = f2.multiselect("Hour band (IST)", list(BANDS), placeholder="All hours")
weeks = f3.slider("Week (night delivery launched in week 9)", 1, 16, (9, 16))
groups = f4.multiselect("Experiment group", list(GROUP_NAMES), format_func=GROUP_NAMES.get, placeholder="Both groups")

d = orders[orders.week_no.between(*weeks)]
if cities: d = d[d.city.isin(cities)]
if bands: d = d[d.hour_band.isin(bands)]
if groups: d = d[d.experiment_group.isin(groups)]

tabs = st.tabs(["Overview", "Drill-down", "Night economics", "Experiment", "12 answers", "Data quality", "Bonus", "Ask the data", "Decision simulator"])

# ---------------------------------------------------------------- overview
with tabs[0]:
    if d.empty:
        st.info("No orders match these filters. Night orders start in week 9.")
    else:
        k = st.columns(6)
        k[0].metric("Orders", f"{len(d):,}")
        k[1].metric("GMV", big_rupees(d.gmv.sum()))
        k[2].metric("AOV", rupees(d.gmv.mean()))
        k[3].metric("Margin / order", rupees(d.cm.mean(), 2), help="22% of (GMV - discount) + delivery fee - rider - packaging - night store cost")
        k[4].metric("Repeat rate", f"{100 * (d.groupby('customer_id').size() >= 2).mean():.1f}%", help="Customers in this selection with 2 or more orders in it")
        k[5].metric("On-time", f"{100 * d.on_time.mean():.1f}%", help="Delivered within the promised minutes: 10 by day, 15 at night")

        a, b = st.columns(2)
        with a:
            w = d.groupby(["week_no", "is_night"]).size().unstack(fill_value=0)
            fig = go.Figure()
            for flag, name, colour in [(False, "Day", DAY), (True, "Night", NIGHT)]:
                if flag in w:
                    fig.add_bar(x=w.index, y=w[flag], name=name, marker=dict(color=colour, line=dict(color="#fff", width=1)),
                                hovertemplate=f"Week %{{x}}<br>{name}: %{{y:,}} orders<extra></extra>")
            fig.update_layout(barmode="stack"); fig.update_xaxes(dtick=1)
            show(style(fig, "Orders per week", "Orders", "Week"), "weekly")
        with b:
            h = d.groupby(["hour_ist", "is_night"]).cm.mean().reset_index()
            fig = go.Figure()
            for flag, name, colour in [(False, "Day", DAY), (True, "Night", NIGHT)]:
                s = h[h.is_night == flag]
                if len(s):
                    fig.add_bar(x=s.hour_ist, y=s.cm, name=name, marker_color=colour,
                                hovertemplate="%{x}:00 IST<br>₹%{y:.2f} per order<extra></extra>")
            fig.update_xaxes(dtick=2)
            show(style(fig, "Margin per order by hour", "₹ per order", "Hour of day (IST)"), "hourly")
        a, b = st.columns(2)
        c = d.groupby(["city", "is_night"]).agg(cm=("cm", "mean"), aov=("gmv", "mean")).reset_index()
        for col, field, title, axis, dec in [(a, "cm", "Margin per order by city", "₹ per order", 2), (b, "aov", "Average order value by city", "₹", 0)]:
            fig = go.Figure()
            for flag, name, colour in [(False, "Day", DAY), (True, "Night", NIGHT)]:
                s = c[c.is_night == flag]
                if len(s):
                    fig.add_bar(x=s.city, y=s[field], name=name, marker_color=colour, text=s[field].map(lambda v: rupees(v, dec)),
                                textposition="outside", cliponaxis=False, hovertemplate=f"%{{x}} · {name}<br>%{{text}}<extra></extra>")
            with col:
                show(style(fig, title, axis), f"city_{field}")

# ---------------------------------------------------------------- drill-down
with tabs[1]:
    st.caption("Click a row to go one level deeper: city → store → date → orders. The filters above apply.")

    def pick(frame, key):
        event = st.dataframe(frame, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key=key, column_config=COLUMNS)
        rows = event.selection.rows
        return frame.iloc[rows[0], 0] if rows and rows[0] < len(frame) else None

    if d.empty:
        st.info("No orders match these filters.")
    else:
        st.subheader("Cities")
        city = pick(metrics_by(d, "city"), "drill_city")
        if city:
            st.subheader(f"{city}: stores")
            in_city = d[d.city == city]
            store = pick(metrics_by(in_city, "store_id"), f"drill_store_{city}")
            if store:
                st.subheader(f"{store}: dates")
                in_store = in_city[in_city.store_id == store]
                date = pick(metrics_by(in_store, "order_date"), f"drill_date_{store}")
                if date is not None:
                    st.subheader(f"{store} on {date}: orders")
                    st.dataframe(in_store[in_store.order_date == date][["order_id", "ts_ist", "experiment_group", "gmv", "discount", "delivery_fee",
                                 "rider_cost", "packaging_cost", "night_store_cost", "cm", "promised_minutes", "delivered_minutes", "refund_gmv"]],
                                 hide_index=True, width="stretch")

# ---------------------------------------------------------------- night economics
with tabs[2]:
    st.caption("All orders since launch (28 September 2026). The filters above do not apply here.")
    p = table("econ_by_period").set_index("period")
    a, b = st.columns(2)
    with a:
        n = p.loc["Night"]
        fig = go.Figure(go.Waterfall(
            x=["Margin on goods", "Delivery fee", "Rider", "Packaging", "Before store cost", "Night store", "Margin"],
            measure=["relative"] * 4 + ["total", "relative", "total"],
            y=[n.margin_on_goods, n.delivery_fee, -n.rider, -n.packaging, 0, -n.night_store, 0],
            text=[rupees(v, 2) for v in (n.margin_on_goods, n.delivery_fee, -n.rider, -n.packaging, n.variable_cm, -n.night_store, n.cm)],
            textposition="outside", cliponaxis=False, connector=dict(line=dict(color=GRID)),
            increasing=dict(marker_color=NIGHT), decreasing=dict(marker_color="#a9b4c2"), totals=dict(marker_color="#1d4f8c")))
        fig.update_yaxes(range=[-45, 135])
        show(style(fig, "Where the money goes on one night order", "₹ per order", height=400), "waterfall")
    be = table("econ_breakeven")
    with b:
        fig = go.Figure(go.Bar(x=be.city, y=be.orders_per_store_night, name="Actual", marker_color=NIGHT, text=be.orders_per_store_night.round(1),
                               textposition="inside", insidetextanchor="middle", textfont=dict(color="#ffffff", size=15),
                               hovertemplate="%{x}<br>%{y:.1f} orders per store per night<extra></extra>"))
        now, paid = 2300 / p.loc["Night"].variable_cm, 2300 / be.variable_cm_all_paid.mean()
        for level, name, dash, colour in [(now, f"Break-even today: {now:.0f}", "dash", INK), (paid, f"Break-even if everyone pays ₹25: {paid:.0f}", "dot", MUTED)]:
            fig.add_scatter(x=be.city, y=[level] * len(be), name=name, mode="lines", line=dict(color=colour, dash=dash, width=2), hovertemplate=name + "<extra></extra>")
        fig.update_yaxes(range=[0, 55])
        show(style(fig, "Orders per store per night against break-even", "Orders", height=400), "breakeven")
    st.subheader("What if every user paid the ₹25 night fee?")
    st.caption("Uses what the control group, who already pay it, actually did. Totals cover the 8 weeks since launch.")
    st.dataframe(be[["city", "total_cm_now", "cm_per_order_now", "total_cm_all_paid", "cm_per_order_all_paid", "orders_per_store_night_all_paid", "orders_to_keep_with_half_stores_pct"]],
                 hide_index=True, width="stretch", column_config={
        "city": "City", "total_cm_now": st.column_config.NumberColumn("Total margin now (₹)", format="localized", step=1),
        "cm_per_order_now": st.column_config.NumberColumn("Per order now (₹)", format="%.2f"),
        "total_cm_all_paid": st.column_config.NumberColumn("Total margin, all paid (₹)", format="localized", step=1),
        "cm_per_order_all_paid": st.column_config.NumberColumn("Per order, all paid (₹)", format="%.2f"),
        "orders_per_store_night_all_paid": st.column_config.NumberColumn("Orders / store-night, all paid", format="%.1f"),
        "orders_to_keep_with_half_stores_pct": st.column_config.NumberColumn("% of orders to keep if half the stores close", format="%.0f%%")})
    sc = table("econ_scenarios")
    st.dataframe(pd.DataFrame({"Scenario, per 8 weeks": sc.scenario, "Night margin": sc.total.map(big_rupees),
                               "95% range": [f"{big_rupees(t - m)} to {big_rupees(t + m)}" if m else "actual" for t, m in zip(sc.total, sc.plus_minus)]}), hide_index=True, width="stretch")
    st.subheader("What refunds do to each plan")
    st.caption("The brief's margin leaves refunds out. If each refund cost the full order value, no night plan would make money.")
    rf = table("econ_refund_scenarios").set_index("assumption").map(big_rupees).reset_index()
    st.dataframe(rf.rename(columns={"assumption": "If...", "today": "Today", "all_16_stores": "All 16 stores, all pay", "bengaluru_mumbai_only": "Bengaluru and Mumbai only", "recommended": "Recommended"}), hide_index=True, width="stretch")
    st.subheader("What the NIGHT15 discount does to each plan")
    pr = table("econ_promo").set_index("group")
    code, none = pr.loc["NIGHT15"], pr.loc["No code"]
    st.caption(f"{code.share_pct:.0f}% of night orders use this code. The brief's margin counts 22% of each discount. If Zippto pays all of it, the recommended plan loses money.")
    ds = table("econ_discount_scenarios").set_index("assumption").map(big_rupees).reset_index()
    st.dataframe(ds.rename(columns={"assumption": "If...", "today": "Today", "all_16_stores": "All 16 stores, all pay", "bengaluru_mumbai_only": "Bengaluru and Mumbai only", "recommended": "Recommended"}), hide_index=True, width="stretch")
    st.markdown(f"NIGHT15 orders are not bigger ({rupees(code.aov)} against {rupees(none.aov)}), and users whose first night order used it do not come back more ({code.ordered_again_pct:.1f}% against {none.ordered_again_pct:.1f}%). "
                "The code was not given at random, so test it before stopping it for everyone.")
    st.subheader("Margin per order by hour band and city (₹)")
    bc = table("econ_by_band_city").pivot(index="hour_band", columns="city", values="cm").reindex(list(BANDS)).rename_axis("Hour band")
    st.dataframe(bc.style.format("{:.2f}"), width="stretch")

# ---------------------------------------------------------------- experiment
with tabs[3]:
    st.caption("Every assigned user counts, including those who never ordered. The filters above do not apply here.")
    s = table("exp_summary").set_index("metric").value
    wk = table("exp_weekly")
    k = st.columns(4)
    freq = table("exp_effects").set_index("metric").loc["Frequency: night orders per assigned user"]
    k[0].metric("Lift over 8 weeks", f"{freq.lift_pct:+.1f}%", help=f"95% CI: {freq.lift_low:+.1f}% to {freq.lift_high:+.1f}%")
    k[1].metric("Lift in week 1", f"{wk.lift_pct.iloc[0]:+.1f}%")
    k[2].metric("Lift in week 8", f"{wk.lift_pct.iloc[-1]:+.1f}%".replace("-0.0", "0.0"), help=f"95% CI: {wk.lift_low.iloc[-1]:+.1f}% to {wk.lift_high.iloc[-1]:+.1f}%")
    k[3].metric("Cost per extra order", rupees(s["cost_per_extra_order_rs"]), help="Margin given up by the free-delivery group, divided by the extra orders it placed")
    a, b = st.columns(2)
    with a:
        fig = go.Figure(go.Scatter(x=wk.week_since_launch, y=wk.lift_pct, mode="lines+markers", line=dict(color=FREE, width=2), marker=dict(size=9),
                                   error_y=dict(type="data", symmetric=False, array=wk.lift_high - wk.lift_pct, arrayminus=wk.lift_pct - wk.lift_low, color="#8fd9c8", width=4),
                                   hovertemplate="Week %{x}<br>Lift %{y:.1f}%<extra></extra>"))
        fig.add_hline(y=0, line=dict(color=INK, width=1))
        fig.update_xaxes(dtick=1)
        show(style(fig, "The lift faded to zero: a novelty effect", "Lift in night orders per user, %", "Weeks since launch (bars show 95% CI)", 400), "novelty")
    with b:
        fig = go.Figure()
        for col, name, colour in [("free", "Free delivery", FREE), ("control", "Control", CONTROL)]:
            fig.add_scatter(x=wk.week_since_launch, y=wk[col], name=name, mode="lines+markers", line=dict(color=colour, width=2), marker=dict(size=8),
                            hovertemplate=f"{name}, week %{{x}}<br>%{{y:.4f}} night orders per user<extra></extra>")
        fig.update_yaxes(range=[0, 0.12]); fig.update_xaxes(dtick=1)
        show(style(fig, "Night orders per assigned user", "Orders per user", "Weeks since launch", 400), "arms")
    st.subheader("Effect on each metric")
    e = table("exp_effects")
    view = pd.DataFrame({"Metric": e.metric, "Free delivery": e.free.round(3), "Control": e.control.round(3), "Difference": e["diff"].round(3),
                         "95% CI": [f"{l:.3f} to {h:.3f}" for l, h in zip(e.ci_low, e.ci_high)], "Lift %": e.lift_pct.round(1),
                         "p-value": e.p_value.map(lambda v: "<0.0001" if v < 1e-4 else f"{v:.3f}"),
                         "p, corrected for 7 tests": e.p_holm.map(lambda v: "<0.0001" if v < 1e-4 else f"{v:.3f}")})
    st.dataframe(view, hide_index=True, width="stretch")
    st.markdown("**Reading it:** there is no clear sign that free delivery brought in new night users (conversion barely moved). The same users ordered more often, mostly in the first weeks.")
    st.subheader("Lift by city")
    bc = table("exp_by_city")
    st.dataframe(pd.DataFrame({"City": bc.city, "Lift %": bc.lift_pct.round(1), "95% CI": [f"{l:.1f} to {h:.1f}" for l, h in zip(bc.lift_low, bc.lift_high)]}), hide_index=True, width="stretch")
    st.markdown("The ranges overlap, so there is no good evidence that free delivery works better in one city than another.")
    st.subheader("Did free delivery build a habit?")
    st.caption("% of all assigned users who ordered at night in each fortnight. Counting everyone keeps the two groups comparable.")
    rt = table("exp_habit")
    st.dataframe(pd.DataFrame({"Weeks since launch": rt.weeks, "Free delivery %": rt.free.round(1), "Control %": rt.control.round(1),
                               "Difference (95% CI)": [f"{x:+.1f} ({l:+.1f} to {h:+.1f})" for x, l, h in zip(rt["diff"], rt.ci_low, rt.ci_high)]}), hide_index=True, width="stretch")
    st.markdown("Free delivery had more people ordering at night in the first six weeks. By weeks 7-8 there is no clear difference left.")
    st.subheader("Was the split fair?")
    r = table("exp_randomisation")
    st.dataframe(r.rename(columns={"check": "Check", "result": "Free delivery vs control", "p_value": "p-value"}).round(3), hide_index=True, width="stretch")
    st.caption("All p-values are well above 0.05, so there is no sign of a broken split.")

# ---------------------------------------------------------------- answers
with tabs[4]:
    ans = table("answers")
    questions = {1: "Delivered orders after cleaning", 2: "Net GMV by city since launch", 3: "Night share of orders", 4: "Average order value", 5: "On-time %",
                 6: "Contribution margin per order", 7: "Night margin per order by city, worst first", 8: "Night repeat rate", 9: "Refund rate",
                 10: "Duplicate rows removed", 11: "Raw rows in UTC", 12: "Experiment: night orders per assigned user"}
    for q, title in questions.items():
        rows = ans[ans.question == q]
        with st.container(border=True):
            left, right = st.columns([1, 1])
            left.markdown(f"**Q{q}. {title}**")
            for _, r in rows.iterrows():
                left.markdown(f"{r['item']}: **{r['value']:,.0f}**" if q in (1, 10, 11) else f"{r['item']}: **{r['value']:,.4f}**" if q == 12 and "Lift" not in r["item"] else f"{r['item']}: **{r['value']:,.2f}**")
            with right.expander("Query"):
                st.code((ROOT / rows.query_file.iloc[0]).read_text(encoding="utf-8"), language="sql")

# ---------------------------------------------------------------- data quality
with tabs[5]:
    dq = table("data_quality")
    st.dataframe(dq.rename(columns={"issue": "Issue", "rows_affected": "Rows affected", "fix": "Fix", "rows_before": "Rows before", "rows_after": "Rows after"}), hide_index=True, width="stretch")
    st.subheader("Proof that the time zone fix is right")
    st.dataframe(table("timezone_proof").rename(columns={"check": "Impossible results", "without_fix": "Without the fix", "with_fix": "With the fix"}), hide_index=True, width="stretch")
    st.markdown("340,249 raw rows become **316,981** clean delivered orders. City issues are counted on raw rows, before duplicates and test orders are removed.")

# ---------------------------------------------------------------- bonus
with tabs[6]:
    a, b = st.columns(2)
    with a:
        st.subheader("Do night users order more in the day?")
        sp = table("bonus_day_spillover")
        st.dataframe(sp.iloc[:3, :5].rename(columns={"group": "Users", "users": "Count", "day_orders_before": "Day orders, 8 weeks before", "day_orders_after": "Day orders, 8 weeks after", "change": "Change"}).round(3), hide_index=True, width="stretch")
        x = sp.iloc[3]
        st.markdown(f"**No.** Their day orders changed by {x.change:.3f} per user compared with everyone else (95% CI {x.ci_low:.3f} to {x.ci_high:.3f}). "
                    "The experiment agrees: free night delivery did not move day orders either (p = 0.28).")
    with b:
        fc = table("bonus_forecast")
        actual = orders[orders.is_night & orders.since_launch].groupby("week_no").size()
        fig = go.Figure()
        fig.add_scatter(x=list(range(1, 9)), y=actual.values, name="Actual", mode="lines+markers", line=dict(color=NIGHT, width=2), marker=dict(size=8), hovertemplate="Week %{x}<br>%{y:,} orders<extra></extra>")
        fig.add_scatter(x=list(range(9, 13)), y=fc.forecast_orders, name="Forecast", mode="lines+markers", line=dict(color=NIGHT, width=2, dash="dot"), marker=dict(size=8, symbol="circle-open"),
                        error_y=dict(type="data", array=fc.high - fc.forecast_orders, color="#9cc3f0", width=4), hovertemplate="Week %{x}<br>%{y:,.0f} orders<extra></extra>")
        fig.update_yaxes(range=[0, 4500]); fig.update_xaxes(dtick=1)
        show(style(fig, "Night demand, next 4 weeks", "Night orders per week", "Weeks since launch", 380), "forecast")
        bt = table("bonus_forecast_backtest").groupby("method").mape_pct.mean().sort_values()
        st.markdown(f"Method: {fc.method.iloc[0].lower()}. It had the lowest error of four methods in backtests ({bt.iloc[0]:.1f}% a day on average). It assumes stores and fees stay as they are.")

# ---------------------------------------------------------------- ask
with tabs[7]:
    st.caption("Ask in plain English. Your question becomes a SQL query, shown under the answer. It covers data since launch unless you say otherwise.")
    example = st.pills("Try one", EXAMPLES)
    question = st.chat_input("e.g. Which city has the worst night margin?") or example
    if question:
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            parsed = to_sql(question)
            if parsed.get("unknown"):
                st.write(f"I did not understand: **{', '.join(parsed['unknown'])}**. I would rather not guess. I can filter by city, day or night, part of day, week, month, date, weekend and experiment group, one metric at a time.")
            elif "sql" not in parsed:
                st.write("I did not recognise a metric in that. I know: orders, customers, GMV, net GMV, AOV, margin, repeat rate, refund rate, on-time %, delivery minutes, discount and night share.")
            else:
                sql, metric = parsed["sql"], parsed["metric"]
                st.caption(f"Read as: {parsed['read_as']}")
                con = duckdb.connect()
                con.register("orders", orders)
                res = con.execute(sql).df()
                if res.empty or res["Orders counted"].sum() == 0:
                    st.write("No orders match that question. Night orders start on 28 September 2026.")
                elif len(res) == 1:
                    st.metric(metric, f"{res[metric].iloc[0]:,.2f}", help=f"Based on {res['Orders counted'].iloc[0]:,} orders")
                else:
                    st.dataframe(res, hide_index=True, width="stretch")
                st.code(sql, language="sql")

# ---------------------------------------------------------------- simulator
with tabs[8]:
    st.caption("Change the plan and see the night margin for 8 weeks. It starts on the memo's recommendation and uses what users who paid the ₹25 fee actually did.")
    a, b = st.columns(2)
    with a:
        fee = st.slider("Night delivery fee (₹)", 0, 60, 25, 5)
        lost = st.slider("Orders lost because of the fee (%)", 0, 60, 0, 5, help="The experiment measured ₹0 and ₹25 only. For any other fee, this is your assumption.")
        rider = st.slider("Rider cost per night order (₹)", 40, 60, 58, 1)
    with b:
        kept = st.slider("Orders kept in a city that closes some stores (%)", 40, 100, 100, 5, help="100% is the best case. The trial would measure the real figure.")
        cols = st.columns(4)
        stores = {c: col.number_input(c, 0, 4, TRIAL[c], key=f"stores_{c}", help="Night stores open") for c, col in zip(TRIAL, cols)}
        st.caption("Night stores open in each city, out of 4")
    sim = simulate(table("econ_breakeven"), stores, fee, lost, kept, rider)
    k = st.columns(3)
    k[0].metric("Night margin, this plan", big_rupees(sim.margin.sum()))
    k[1].metric("Night margin today", big_rupees(sim.margin_today.sum()))
    k[2].metric("Improvement", big_rupees(sim.margin.sum() - sim.margin_today.sum()))
    fig = go.Figure()
    for col, name, colour in [("margin_today", "Today", "#a9b4c2"), ("margin", "This plan", NIGHT)]:
        fig.add_bar(x=sim.city, y=sim[col], name=name, marker_color=colour, text=sim[col].map(big_rupees), textposition="outside", cliponaxis=False,
                    hovertemplate=f"%{{x}} · {name}<br>%{{text}}<extra></extra>")
    show(style(fig, "Night margin by city, 8 weeks", "₹", height=380), "simulator")
    st.dataframe(sim[["city", "stores", "orders", "orders_per_store_night"]].rename(columns={"city": "City", "stores": "Night stores", "orders": "Orders", "orders_per_store_night": "Orders per store per night"}).round(1), hide_index=True, width="stretch")
