"""Free delivery vs control. Unit of analysis = the assigned user. Run after pipeline.py."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
Z = 1.96


def load():
    orders = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
    users = pd.read_parquet(ROOT / "data" / "users.parquet").set_index("customer_id")
    return orders, users


def user_table(orders, users):
    """One row per assigned user. Users who never ordered stay in, with zeros."""
    post, pre = orders[orders.since_launch], orders[~orders.since_launch]
    night, day = post[post.is_night], post[~post.is_night]
    u = users.copy()
    for name, frame, col, how in [
        ("night_orders", night, "gmv", "size"), ("night_gmv", night, "gmv", "sum"),
        ("night_margin", night, "variable_cm", "sum"), ("day_orders", day, "gmv", "size"),
        ("day_margin", day, "variable_cm", "sum"),
        ("pre_orders", pre, "gmv", "size"), ("pre_gmv", pre, "gmv", "sum"),
    ]:
        u[name] = getattr(frame.groupby("customer_id")[col], how)()
    u[u.columns.drop(["experiment_group", "city"])] = u[u.columns.drop(["experiment_group", "city"])].fillna(0)
    u["converted"] = (u.night_orders > 0).astype(float)
    u["total_margin"] = u.night_margin + u.day_margin
    for w in range(9, 17):
        u[f"w{w}"] = night[night.week_no == w].groupby("customer_id").size()
    return u.fillna({f"w{w}": 0 for w in range(9, 17)})


def mean_diff(t, c):
    """Welch difference in means with a 95% CI. Lift % CI uses the delta method."""
    vt, vc = t.var() / len(t), c.var() / len(c)
    d, se = t.mean() - c.mean(), np.sqrt(vt + vc)
    ratio = t.mean() / c.mean()
    se_ratio = np.sqrt(vt / c.mean() ** 2 + t.mean() ** 2 * vc / c.mean() ** 4)
    return dict(free=t.mean(), control=c.mean(), diff=d, ci_low=d - Z * se, ci_high=d + Z * se,
                lift_pct=100 * (ratio - 1), lift_low=100 * (ratio - 1 - Z * se_ratio),
                lift_high=100 * (ratio - 1 + Z * se_ratio), p_value=2 * stats.norm.sf(abs(d / se)))


def per_order_diff(t, c, num, den="night_orders"):
    """Difference in a per-order ratio (AOV, margin per order), clustered by user (delta method)."""
    def ratio(g):
        r = g[num].sum() / g[den].sum()
        resid = g[num] - r * g[den]
        return r, resid.var() / len(g) / g[den].mean() ** 2
    (rt, vt), (rc, vc) = ratio(t), ratio(c)
    d, se = rt - rc, np.sqrt(vt + vc)
    return dict(free=rt, control=rc, diff=d, ci_low=d - Z * se, ci_high=d + Z * se,
                lift_pct=100 * d / rc, lift_low=100 * (d - Z * se) / rc, lift_high=100 * (d + Z * se) / rc,
                p_value=2 * stats.norm.sf(abs(d / se)))


def holm(p):
    """Holm correction: keeps the chance of ANY false positive across the metrics at 5%."""
    order, m = np.argsort(p), len(p)
    adj = np.maximum.accumulate([min(1, (m - i) * p[k]) for i, k in enumerate(order)])
    out = np.empty(m); out[order] = adj
    return out


def main():
    orders, users = load()
    u = user_table(orders, users)
    T, C = u[u.experiment_group == "free_delivery"], u[u.experiment_group == "control"]

    # 1. Randomisation: 50/50 split, same city mix, same behaviour BEFORE launch.
    srm = stats.chisquare([len(T), len(C)])
    city = stats.chi2_contingency(pd.crosstab(u.experiment_group, u.city))
    checks = [("Users: free delivery / control", f"{len(T):,} / {len(C):,}", srm.pvalue),
              ("City mix", "chi-square across 4 cities", city.pvalue)]
    for col, label in [("pre_orders", "Pre-launch orders per user"), ("pre_gmv", "Pre-launch GMV per user")]:
        r = mean_diff(T[col], C[col])
        checks.append((label, f"{r['free']:.3f} vs {r['control']:.3f}", r["p_value"]))
    pd.DataFrame(checks, columns=["check", "result", "p_value"]).to_csv(OUT / "exp_randomisation.csv", index=False)

    # 2. Effects.
    rows = {
        "Conversion: % users with a night order": mean_diff(T.converted * 100, C.converted * 100),
        "Frequency: night orders per assigned user": mean_diff(T.night_orders, C.night_orders),
        "AOV of night orders (Rs)": per_order_diff(T, C, "night_gmv"),
        "Night margin per order before store cost (Rs)": per_order_diff(T, C, "night_margin"),
        "Night margin per assigned user before store cost (Rs)": mean_diff(T.night_margin, C.night_margin),
        "Day orders per assigned user (spillover)": mean_diff(T.day_orders, C.day_orders),
        "Total margin per assigned user, day + night (Rs)": mean_diff(T.total_margin, C.total_margin),
    }
    eff = pd.DataFrame(rows).T.rename_axis("metric").reset_index()
    eff["p_holm"] = holm(eff.p_value.to_numpy(float))
    eff.to_csv(OUT / "exp_effects.csv", index=False)

    # 3. Novelty: lift by week, plus one test of the trend.
    weekly = pd.DataFrame([{"week_no": w, "week_since_launch": w - 8, **mean_diff(T[f"w{w}"], C[f"w{w}"])}
                           for w in range(9, 17)])
    weekly.to_csv(OUT / "exp_weekly.csv", index=False)
    x = np.arange(8) - 3.5
    slope = u[[f"w{w}" for w in range(9, 17)]].to_numpy(float) @ x / (x @ x)
    trend = mean_diff(pd.Series(slope[u.experiment_group == "free_delivery"]),
                      pd.Series(slope[u.experiment_group == "control"]))
    halves = {f"lift_weeks_{a}_{b}": mean_diff(T[[f"w{w+8}" for w in range(a, b + 1)]].sum(axis=1),
                                               C[[f"w{w+8}" for w in range(a, b + 1)]].sum(axis=1)) for a, b in [(1, 4), (5, 8), (7, 8)]}

    pd.DataFrame([{"city": k, **mean_diff(g.night_orders[g.experiment_group == "free_delivery"], g.night_orders[g.experiment_group == "control"])}
                  for k, g in u.groupby("city")]).to_csv(OUT / "exp_by_city.csv", index=False)

    # 4. Habit: share of ALL assigned users who order at night, by fortnight. Comparing only the users who
    # joined in weeks 1-2 would not be fair: free delivery changed who joined (13.6% vs 11.3%).
    night = orders[orders.is_night & orders.since_launch]
    active = {w: 100.0 * (u[[f"w{w + 8}", f"w{w + 9}"]].sum(axis=1) > 0) for w in (1, 3, 5, 7)}
    habit = []
    for w, a in active.items():
        r = mean_diff(a[T.index], a[C.index])
        habit.append({"weeks": f"{w}-{w + 1}", **{k: r[k] for k in ("free", "control", "diff", "ci_low", "ci_high", "p_value")}})
    pd.DataFrame(habit).to_csv(OUT / "exp_habit.csv", index=False)
    first = night.groupby("customer_id").week_no.min().value_counts().sort_index()
    pd.DataFrame({"week_since_launch": first.index - 8, "first_time_night_users": first.values,
                  "active_night_users": night.groupby("week_no").customer_id.nunique().values}).to_csv(OUT / "night_users_weekly.csv", index=False)

    # 5. What the free fee cost.
    m = rows["Night margin per assigned user before store cost (Rs)"]
    f = rows["Frequency: night orders per assigned user"]
    p = C.converted.mean()
    summary = {
        "early_users_active_weeks_7_8_pct": active[7][active[1] > 0].mean(),
        "trend_diff_orders_per_user_per_week": trend["diff"], "trend_p_value": trend["p_value"],
        **{f"{k}_{s}": v[s] for k, v in halves.items() for s in ("lift_pct", "lift_low", "lift_high", "p_value")},
        "programme_cost_rs": -m["diff"] * len(T), "programme_cost_low": -m["ci_high"] * len(T), "programme_cost_high": -m["ci_low"] * len(T),
        "extra_night_orders": f["diff"] * len(T), "cost_per_extra_order_rs": -m["diff"] / f["diff"],
        # smallest conversion change (percentage points) this test could detect with 80% power
        "conversion_mde_pp": 100 * 2.8 * np.sqrt(p * (1 - p) * (1 / len(T) + 1 / len(C))),
    }
    pd.Series(summary, name="value").rename_axis("metric").reset_index().to_csv(OUT / "exp_summary.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(pd.DataFrame(checks)); print(eff.round(4).to_string()); print(weekly.round(4).to_string()); print(pd.Series(summary))


if __name__ == "__main__":
    main()
