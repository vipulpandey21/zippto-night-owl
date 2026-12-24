"""Unit economics tables, break-even, fee scenario, and the bonus analyses. Run after pipeline.py."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
STORE_COST = 2300.0
NIGHTS = 56          # 28 September to 22 November 2026
TRIAL = {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 2, "Hyderabad": 2}   # the memo's recommendation
BANDS = {"Night 00-04": range(0, 4), "Morning 06-12": range(4, 12), "Afternoon 12-17": range(12, 17),
         "Evening 17-22": range(17, 22), "Late 22-24": range(22, 24)}
HOUR_TO_BAND = {h: b for b, hours in BANDS.items() for h in hours}


def waterfall(g):
    """Average rupees per order at each step from GMV to contribution margin."""
    return pd.Series({
        "orders": len(g), "gmv": g.gmv.mean(), "discount": g.discount.mean(),
        "margin_on_goods": (0.22 * (g.gmv - g.discount)).mean(), "delivery_fee": g.delivery_fee.mean(),
        "net_revenue": g.net_revenue.mean(), "rider": g.rider_cost.mean(), "packaging": g.packaging_cost.mean(),
        "variable_cm": g.variable_cm.mean(), "night_store": g.night_store_cost.mean(), "cm": g.cm.mean()})


def economics(post, sn):
    post = post.assign(hour_band=post.hour_ist.map(HOUR_TO_BAND), period=np.where(post.is_night, "Night", "Day"))
    for name, keys in {"by_period": ["period"], "by_city_period": ["city", "period"],
                       "by_band_city": ["hour_band", "city"], "by_hour": ["hour_ist"]}.items():
        pd.DataFrame([{**dict(zip(keys, k)), **waterfall(g)} for k, g in post.groupby(keys)]).to_csv(OUT / f"econ_{name}.csv", index=False)

    # Break-even: orders per store-night needed to pay Rs 2,300, now and if everybody paid the Rs 25 fee.
    # Fee scenario: every user behaves like the control group (measured by the experiment, not assumed).
    night = post[post.is_night]
    users = pd.read_parquet(ROOT / "data" / "users.parquet")
    rows, variance = [], {}
    for city, g in night.groupby("city"):
        s, u = sn[sn.city == city], users[users.city == city]
        ctl = g[g.experiment_group == "control"]
        scale = len(u) / (u.experiment_group == "control").sum()
        fixed = s.store_cost.sum()
        paid_orders, paid_var = len(ctl) * scale, ctl.variable_cm.sum() * scale
        # Sampling error of the scenario: control users stand in for the whole city.
        per_user = ctl.groupby("customer_id").variable_cm.sum().reindex(u.customer_id[u.experiment_group == "control"]).fillna(0)
        variance[city] = len(u) ** 2 * per_user.var() / len(per_user)
        half = 1.96 * np.sqrt(variance[city])
        rows.append({"total_cm_all_paid_low": paid_var - fixed - half, "total_cm_all_paid_high": paid_var - fixed + half,
                     "city": city, "orders_per_store_night": len(g) / len(s), "variable_cm": g.variable_cm.mean(),
                     "breakeven_now": STORE_COST / g.variable_cm.mean(), "total_cm_now": g.variable_cm.sum() - fixed,
                     "cm_per_order_now": (g.variable_cm.sum() - fixed) / len(g),
                     "variable_cm_all_paid": ctl.variable_cm.mean(), "breakeven_all_paid": STORE_COST / ctl.variable_cm.mean(),
                     "orders_per_store_night_all_paid": paid_orders / len(s), "total_cm_all_paid": paid_var - fixed,
                     "cm_per_order_all_paid": (paid_var - fixed) / paid_orders,
                     "total_cm_paid_half_stores_100pct_kept": paid_var - fixed / 2,
                     "orders_to_keep_with_half_stores_pct": 100 * (fixed / 2) / paid_var})
    be = pd.DataFrame(rows).set_index("city")
    be.reset_index().to_csv(OUT / "econ_breakeven.csv", index=False)
    big, small = ["Bengaluru", "Mumbai"], ["Gurugram", "Hyderabad"]
    margin = lambda names: 1.96 * np.sqrt(sum(variance[n] for n in names))
    keep = be.total_cm_all_paid[big].sum()
    full = keep + be.total_cm_paid_half_stores_100pct_kept[small].sum()
    pd.DataFrame([("Today", be.total_cm_now.sum(), 0),
                  ("Everyone pays ₹25, all 16 stores stay open", be.total_cm_all_paid.sum(), margin(big + small)),
                  ("Everyone pays ₹25, nights only in Bengaluru and Mumbai", keep, margin(big)),
                  ("Recommended, if each city's 2 remaining stores keep all its orders", full, margin(big + small))],
                 columns=["scenario", "total", "plus_minus"]).to_csv(OUT / "econ_scenarios.csv", index=False)

    # What refunds do to each plan. The brief's margin leaves them out, so this is a risk check, not the headline.
    paid = night[night.experiment_group == "control"]
    scale = users.groupby("city").experiment_group.apply(lambda v: len(v) / (v == "control").sum())
    plans = {"all_16_stores": dict.fromkeys(TRIAL, 4), "bengaluru_mumbai_only": dict.fromkeys(big, 4), "recommended": TRIAL}
    refund_rows = []
    for label, share in (("Refunds left out, as in the brief", 0), ("A refund costs us the 22% margin", 0.22), ("A refund costs us the full amount", 1)):
        per_city = (paid.variable_cm - share * paid.refund_gmv).groupby(paid.city).sum() * scale
        refund_rows.append({"assumption": label, "today": (night.cm - share * night.refund_gmv).sum(),
                            **{p: sum(per_city[c] - n * NIGHTS * STORE_COST for c, n in s.items()) for p, s in plans.items()}})
    pd.DataFrame(refund_rows).to_csv(OUT / "econ_refund_scenarios.csv", index=False)

    # NIGHT15 discounts. The brief's margin charges 22% of a discount. If Zippto funds it alone, the other 78% is a cost too.
    discount_rows = []
    for label, extra in (("Discounts cost us 22%, as in the brief", 0), ("We pay the full discount", 0.78), ("NIGHT15 stopped, no orders lost", -0.22)):
        per_city = (paid.variable_cm - extra * paid.discount).groupby(paid.city).sum() * scale
        discount_rows.append({"assumption": label, "today": (night.cm - extra * night.discount).sum(),
                              **{p: sum(per_city[c] - n * NIGHTS * STORE_COST for c, n in s.items()) for p, s in plans.items()}})
    pd.DataFrame(discount_rows).to_csv(OUT / "econ_discount_scenarios.csv", index=False)
    promo(night)

    # Does the recommendation depend on the launch weeks? Rebuild it from each half, scaled to 8 weeks.
    half_rows = []
    for label, lo, hi in (("Weeks 1-4 only", 9, 12), ("Weeks 5-8 only", 13, 16)):
        x = night[night.week_no.between(lo, hi) & (night.experiment_group == "control")]
        g = users.groupby("city").experiment_group
        paid = 2 * x.groupby("city").variable_cm.sum() * g.size() / g.apply(lambda v: (v == "control").sum())
        half_rows.append({"data_used": label, "recommended_total": paid.sum() - sum(TRIAL.values()) * NIGHTS * STORE_COST})
    pd.DataFrame(half_rows).to_csv(OUT / "econ_recommendation_by_half.csv", index=False)

    # How the recommendation holds up if closing stores loses orders.
    pd.DataFrame([{"kept_pct": k, "total": simulate(be.reset_index(), TRIAL, kept_pct=k).margin.sum()} for k in (100, 90, 80, 70)]).to_csv(OUT / "econ_sensitivity.csv", index=False)

    # Is Hyderabad really worse than Gurugram? Resample store-nights 4,000 times.
    rng, draws = np.random.default_rng(0), {}
    for city in small:
        g = night[night.city == city].groupby(["store_id", "order_date"]).variable_cm.agg(["sum", "size"]).to_numpy()
        pick = g[rng.integers(0, len(g), (4000, len(g)))].sum(axis=1)
        draws[city] = (pick[:, 0] - STORE_COST * len(g)) / pick[:, 1]
    gap = draws["Hyderabad"] - draws["Gurugram"]
    pd.DataFrame([{"gap": np.median(gap), "low": np.percentile(gap, 2.5), "high": np.percentile(gap, 97.5),
                   "chance_hyderabad_worse_pct": 100 * (gap < 0).mean()}]).to_csv(OUT / "econ_q7_gap.csv", index=False)
    return pd.DataFrame(rows)


def promo(night):
    """Does NIGHT15 bring bigger orders or users who return more? The code was not random, so this is a comparison, not proof."""
    first = night.sort_values("ts_ist").groupby("customer_id").agg(code=("promo_code", lambda v: pd.notna(v.iloc[0])), orders=("gmv", "size"), week=("week_no", "first"))
    first = first[first.week <= 12]              # at least 4 weeks left to come back
    rows = []
    for label, used in (("NIGHT15", True), ("No code", False)):
        g, f = night[night.promo_code.notna() == used], first[first.code == used]
        rows.append({"group": label, "orders": len(g), "share_pct": 100 * len(g) / len(night), "aov": g.gmv.mean(), "discount": g.discount.mean(),
                     "margin_before_store": g.variable_cm.mean(), "margin_before_store_full_discount": (g.variable_cm - 0.78 * g.discount).mean(),
                     "first_orders_weeks_1_4": len(f), "ordered_again_pct": 100 * (f.orders >= 2).mean()})
    a, b = rows
    gap = a["ordered_again_pct"] - b["ordered_again_pct"]
    half = 1.96 * np.sqrt(sum(r["ordered_again_pct"] * (100 - r["ordered_again_pct"]) / r["first_orders_weeks_1_4"] for r in rows))
    # Share of NIGHT15 orders we could lose before stopping the code costs money, with everyone paying the Rs 25 fee.
    x = night[night.promo_code.notna() & (night.experiment_group == "control")]
    without = (x.variable_cm + 0.22 * x.discount).mean()
    a.update(again_gap=gap, again_low=gap - half, again_high=gap + half, can_lose_pct=100 * 0.22 * x.discount.mean() / without,
             can_lose_pct_full_discount=100 * x.discount.mean() / without)
    pd.DataFrame(rows).to_csv(OUT / "econ_promo.csv", index=False)


def simulate(be, stores, fee=25, orders_lost_pct=0, kept_pct=100, rider_cost=58):
    """Night margin for 8 weeks under chosen assumptions. be = econ_breakeven.csv, stores = {city: night stores open}.

    Starts from the control group, who paid Rs 25. kept_pct applies only to cities that close some stores.
    """
    rows = []
    for r in be.itertuples():
        n = stores[r.city]
        kept = 0 if n == 0 else kept_pct / 100 if n < 4 else 1
        orders = r.orders_per_store_night_all_paid * 4 * NIGHTS * (1 - orders_lost_pct / 100) * kept
        per_order = r.variable_cm_all_paid + (fee - 25) + (58 - rider_cost)
        rows.append({"city": r.city, "stores": n, "orders": orders, "orders_per_store_night": orders / (n * NIGHTS) if n else 0,
                     "margin": orders * per_order - n * NIGHTS * STORE_COST, "margin_today": r.total_cm_now})
    return pd.DataFrame(rows)


def day_spillover(orders):
    """Bonus 1. Do night users order more in the day? Before/after change vs non-night users."""
    pre = orders[~orders.since_launch].groupby("customer_id").size()
    day = orders[orders.since_launch & ~orders.is_night].groupby("customer_id").size()
    night = orders[orders.since_launch & orders.is_night].groupby("customer_id").size()
    u = pd.read_parquet(ROOT / "data" / "users.parquet").set_index("customer_id")
    u = u.assign(pre=pre, day=day, night=night)[["pre", "day", "night"]].fillna(0)
    u["change"] = u.day - u.pre
    rows = []
    for label, m in {"No night order": u.night == 0, "1+ night orders": u.night > 0, "2+ night orders": u.night >= 2}.items():
        rows.append({"group": label, "users": m.sum(), "day_orders_before": u.pre[m].mean(),
                     "day_orders_after": u.day[m].mean(), "change": u.change[m].mean()})
    a, b = u.change[u.night > 0], u.change[u.night == 0]
    d, se = a.mean() - b.mean(), np.sqrt(a.var() / len(a) + b.var() / len(b))
    rows.append({"group": "Difference in change (night users minus others)", "change": d,
                 "ci_low": d - 1.96 * se, "ci_high": d + 1.96 * se, "p_value": 2 * stats.norm.sf(abs(d / se))})
    pd.DataFrame(rows).to_csv(OUT / "bonus_day_spillover.csv", index=False)
    return pd.DataFrame(rows)


def forecast(orders):
    """Bonus 2. 4-week night demand forecast. Pick the method by backtest, then project."""
    night = orders[orders.is_night & orders.since_launch]
    daily = night.groupby("order_date").size()
    daily.index = pd.to_datetime(daily.index)
    y = daily.asfreq("D").fillna(0)
    t = np.arange(len(y))

    def linear(h, n):
        b = np.polyfit(t[:h], y[:h], 1)
        return np.polyval(b, np.arange(h, h + n))

    def damped(h, n):                      # launch bump that decays towards a floor
        from scipy.optimize import curve_fit
        f = lambda x, floor, bump, k: floor + bump * np.exp(-x / k)
        par, _ = curve_fit(f, t[:h], y[:h], p0=[y[:h].mean(), 80, 14], bounds=([0, 0, 3], [2000, 500, 60]))
        return f(np.arange(h, h + n), *par)

    methods = {"Average of last 14 days": lambda h, n: np.repeat(y[h - 14:h].mean(), n),
               "Average of last 28 days": lambda h, n: np.repeat(y[h - 28:h].mean(), n),
               "Straight-line trend": linear, "Decaying launch bump": damped}
    back = [{"method": m, "train_days": h, "mape_pct": 100 * np.mean(np.abs(f(h, 14) - y[h:h + 14]) / y[h:h + 14]),
             "bias_pct": 100 * (f(h, 14).sum() / y[h:h + 14].sum() - 1)} for h in (28, 35, 42) for m, f in methods.items()]
    back = pd.DataFrame(back)
    back.to_csv(OUT / "bonus_forecast_backtest.csv", index=False)
    score = back.groupby("method").mape_pct.mean().sort_values()
    best = score.index[0]
    # Same horizon as the real forecast: learn from the first 28 nights, predict the last 28.
    pd.DataFrame([{"method": m, "error_pct": 100 * (f(28, 28).sum() / y[28:].sum() - 1)} for m, f in methods.items()]).to_csv(OUT / "bonus_forecast_28day_check.csv", index=False)
    pred = methods[best](len(y), 28)
    # Interval for a weekly total: error of 7-day totals seen in the backtest.
    err = [f7 / y[h + k:h + k + 7].sum() - 1 for h in (28, 35, 42) for k in (0, 7)
           for f7 in [methods[best](h, 14)[k:k + 7].sum()]]
    band = 1.96 * max(np.sqrt(np.mean(np.square(err))), 1 / np.sqrt(pred[:7].sum()))
    out = pd.DataFrame({"week_start": pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=4, freq="7D").date,
                        "forecast_orders": pred.reshape(4, 7).sum(axis=1)})
    out["low"], out["high"] = out.forecast_orders * (1 - band), out.forecast_orders * (1 + band)
    out["method"] = best
    share = night[night.week_no >= 13].city.value_counts(normalize=True)
    for city, s in share.items():
        out[city] = out.forecast_orders * s
    out.to_csv(OUT / "bonus_forecast.csv", index=False)
    return score, out


def sensitivity(post):
    """How the night margin moves if refunds are charged to margin (the brief's formula leaves them out)."""
    n = post[post.is_night]
    pd.DataFrame([("As defined in the brief", n.cm.mean()),
                  ("Refund costs us the 22% margin", (n.cm - 0.22 * n.refund_gmv).mean()),
                  ("Refund costs us the full amount", (n.cm - n.refund_gmv).mean())],
                 columns=["assumption", "night_cm_per_order"]).to_csv(OUT / "econ_refund_sensitivity.csv", index=False)
    # Night promises 15 minutes, day promises 10: compare both against the same clock.
    pd.DataFrame([{"period": k, "avg_minutes": g.delivered_minutes.mean(), "promise": g.promised_minutes.mean(),
                   "within_10_min_pct": 100 * (g.delivered_minutes <= 10).mean(),
                   "within_15_min_pct": 100 * (g.delivered_minutes <= 15).mean()}
                  for k, g in post.groupby(np.where(post.is_night, "Night", "Day"))]).to_csv(OUT / "ops_delivery_speed.csv", index=False)


def main():
    orders = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
    sn = pd.read_parquet(ROOT / "data" / "store_nights.parquet")
    post = orders[orders.since_launch]
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(economics(post, sn).round(2).T); sensitivity(post)
    print(day_spillover(orders).round(4)); print(*forecast(orders), sep="\n")
    for f in ("econ_by_period", "econ_refund_sensitivity", "ops_delivery_speed"): print(pd.read_csv(OUT / f"{f}.csv").round(2).to_string())


if __name__ == "__main__":
    main()
