"""Second opinion: recompute the 12 answers from the raw CSVs in plain pandas, sharing no code
with the SQL pipeline, and require both to agree. Run: pytest -q"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


@pytest.fixture(scope="module")
def pdf():
    o = pd.read_csv(RAW / "orders.csv")
    dup, utc = int(o.order_id.duplicated().sum()), int(o.created_at.str.endswith("Z").sum())
    o = o.drop_duplicates("order_id")
    o = o[~o.is_test].copy()
    is_utc = o.created_at.str.endswith("Z")
    ts = pd.to_datetime(o.created_at.str.replace("Z", "").str.replace("T", " "))
    o["ts"] = ts.where(~is_utc, ts + pd.Timedelta(hours=5, minutes=30))
    # City taken from the STORE master, not from the messy text column.
    o["city"] = o.store_id.map(pd.read_csv(RAW / "stores.csv").set_index("store_id").city)
    d = o[o.status == "DELIVERED"].copy()
    ref = o[o.status == "REFUNDED"]
    d["refund"] = d.order_id.map(pd.Series(-ref.gmv.values, index=ref.order_id.str[:-2])).fillna(0)
    d["night"] = d.ts.dt.hour < 4
    return dup, utc, d, d[d.ts >= "2026-09-28"].copy()


@pytest.fixture(scope="module")
def ans():
    a = pd.read_csv(ROOT / "outputs" / "answers.csv")
    return lambda q: a[a.question == q].set_index("item").value


def close(a, b, tol=0.006):
    assert abs(a - b) <= tol, (a, b)


def test_counts(pdf, ans):
    dup, utc, d, _ = pdf
    assert (len(d), dup, utc) == (ans(1).iloc[0], ans(10).iloc[0], ans(11).iloc[0])


def test_city_gmv(pdf, ans):
    p = pdf[3]
    mine = (p.groupby("city").gmv.sum() - p.groupby("city").refund.sum()).sort_values(ascending=False)
    assert list(mine.index) == list(ans(2).index)
    assert np.allclose(mine.values, ans(2).values, atol=0.01)


def test_day_night(pdf, ans):
    p = pdf[3]
    n, d = p[p.night], p[~p.night]
    close(100 * p.night.mean(), ans(3).iloc[0])
    close(n.gmv.mean(), ans(4)["Night AOV"]); close(d.gmv.mean(), ans(4)["Day AOV"])
    ot = lambda x: 100 * (x.delivered_minutes <= x.promised_minutes).mean()
    close(ot(n), ans(5)["Night on-time %"]); close(ot(d), ans(5)["Day on-time %"])
    close(100 * (n.groupby("customer_id").size() >= 2).mean(), ans(8).iloc[0])
    close(100 * n.refund.sum() / n.gmv.sum(), ans(9)["Night refund rate %"])
    close(100 * d.refund.sum() / d.gmv.sum(), ans(9)["Day refund rate %"])


def test_margin(pdf, ans):
    p = pdf[3]
    rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
    p["v"] = 0.22 * (p.gmv - p.discount) + p.delivery_fee - p.ts.dt.hour.map(rider) - 7
    n = p[p.night]
    close((n.v.sum() - 16 * 56 * 2300) / len(n), ans(6)["Night CM per order"])   # 16 stores x 56 nights
    close(p[~p.night].v.mean(), ans(6)["Day CM per order"])
    by_city = (n.groupby("city").v.sum() - 4 * 56 * 2300) / n.groupby("city").size()
    for city, v in by_city.items():
        close(v, ans(7)[city])
    assert by_city.idxmin() == ans(7).index[0]


def test_other_readings_quoted_in_the_report(pdf, ans):
    """Q9 and Q2 by the refund's own time, the 17 duplicated test orders, and why there are 56 nights and not 57."""
    raw = pd.read_csv(RAW / "orders.csv")
    assert raw[raw.order_id.duplicated()].is_test.sum() == 17
    r = raw[~raw.is_test & (raw.status == "REFUNDED")].drop_duplicates("order_id")
    ts = pd.to_datetime(r.created_at.str.replace("Z", "").str.replace("T", " ")) + pd.to_timedelta(330 * r.created_at.str.endswith("Z"), unit="min")
    r, p = r.assign(night=ts.dt.hour < 4, city=r.store_id.map(pd.read_csv(RAW / "stores.csv").set_index("store_id").city))[ts >= "2026-09-28"], pdf[3]
    rate = -100 * r.groupby("night").gmv.sum() / p.groupby("night").gmv.sum()
    close(rate[True], 3.71); close(rate[False], 1.66)
    assert (p.groupby("city").gmv.sum() + r.groupby("city").gmv.sum() - ans(2)).abs().max() < 4000
    assert (ts >= "2026-11-23").sum() == 36 and p.ts.max() < pd.Timestamp("2026-11-23") and p[p.night].ts.dt.date.nunique() == 56


def test_experiment(pdf, ans):
    p = pdf[3]
    e = pd.read_csv(RAW / "experiment_assignment.csv").set_index("customer_id").experiment_group
    r = p[p.night].customer_id.map(e).value_counts() / e.value_counts()
    close(r["free_delivery"], ans(12).iloc[0], 6e-5); close(r["control"], ans(12).iloc[1], 6e-5)
    close(100 * (r["free_delivery"] / r["control"] - 1), ans(12)["Lift %"])


def test_ask_matches_answers(ans):
    """The 'Ask the data' box must give the same numbers as the answer table."""
    import sys
    import duckdb
    sys.path.insert(0, str(ROOT / "src"))
    from ask import to_sql
    con = duckdb.connect()
    con.execute(f"CREATE VIEW orders AS SELECT * FROM '{(ROOT / 'data' / 'orders_clean.parquet').as_posix()}'")
    run = lambda q: con.execute(to_sql(q)["sql"]).df()
    worst = run("Which city has the worst night margin?")
    assert worst.City[0] == "Hyderabad"; close(worst.iloc[0, 1], ans(7).iloc[0])
    close(run("night repeat rate").iloc[0, 0], ans(8).iloc[0])
    close(run("what is the night refund rate").iloc[0, 0], ans(9)["Night refund rate %"])
    assert run("how many orders in all 16 weeks").iloc[0, 0] == ans(1).iloc[0]
    close(run("day AOV").iloc[0, 0], ans(4)["Day AOV"])
    close(run("total orders between week 9 and 16" .replace("between week", "in weeks")).iloc[0, 0], 173726)
    o = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
    october = o[pd.to_datetime(o.ts_ist).dt.month == 10]
    assert run("GMV in October").iloc[0, 1] == len(october); close(run("GMV in October").iloc[0, 0], october.gmv.sum())
    assert run("Top 3 stores by night GMV").shape[0] == 3
    assert run("which city has the worst night refund rate").iloc[0, 1] == run("night refund rate by city").iloc[:, 1].max()


@pytest.mark.parametrize("question", ["what is the weather", "orders in Delhi", "cancelled orders", "orders between 6 and 9 pm",
                                      "GMV excluding Mumbai", "drop table orders", "orders in December", "margin and aov by city"])
def test_ask_refuses_what_it_does_not_understand(question):
    """A wrong answer is worse than no answer."""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from ask import to_sql
    assert "sql" not in to_sql(question)


def test_dashboard_runs():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    app.multiselect[0].select("Hyderabad"); app.multiselect[1].select("Night 00-04"); app.run()
    assert not app.exception
    assert [m.value for m in app.metric][3] == "-₹52.14"      # matches Q7
    app.slider[0].set_range(1, 8).run()                       # nights before launch: empty, must not crash
    assert not app.exception


def test_experiment_intervals_by_resampling():
    """Redraw users 1,000 times. The intervals must match the formulas used in src/experiment.py."""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from experiment import load, user_table
    u = user_table(*load())
    cols = ["converted", "night_orders", "night_margin", "w16"]
    rng = np.random.default_rng(1)

    def draws(group):
        x = u.loc[u.experiment_group == group, cols].to_numpy(float)
        return np.stack([rng.multinomial(len(x), np.full(len(x), 1 / len(x))) @ x / len(x) for _ in range(1000)])
    t, c = draws("free_delivery"), draws("control")
    e = pd.read_csv(ROOT / "outputs" / "exp_effects.csv").set_index("metric")
    wk8 = pd.read_csv(ROOT / "outputs" / "exp_weekly.csv").iloc[-1]
    ci = lambda x: np.percentile(x, [2.5, 97.5])
    f = e.loc["Frequency: night orders per assigned user"]
    assert np.allclose(ci(100 * (t[:, 1] / c[:, 1] - 1)), [f.lift_low, f.lift_high], atol=1.0)
    m = e.loc["Night margin per order before store cost (Rs)"]
    assert np.allclose(ci(t[:, 2] / t[:, 1] - c[:, 2] / c[:, 1]), [m.ci_low, m.ci_high], atol=0.4)
    v = e.loc["Conversion: % users with a night order"]
    assert np.allclose(ci(100 * (t[:, 0] - c[:, 0])), [v.ci_low, v.ci_high], atol=0.15)
    assert np.allclose(ci(100 * (t[:, 3] / c[:, 3] - 1)), [wk8.lift_low, wk8.lift_high], atol=1.5)


def test_simulator_matches_the_memo():
    """Default settings must give the memo's figure, and closing the weak cities must give the two-city figure."""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from economics import TRIAL, simulate
    be = pd.read_csv(ROOT / "outputs" / "econ_breakeven.csv")
    sc = pd.read_csv(ROOT / "outputs" / "econ_scenarios.csv").total
    total = lambda stores: simulate(be, stores).margin.sum()
    close(total(TRIAL), sc[3], 1); close(total(dict.fromkeys(TRIAL, 4)), sc[1], 1)
    close(total({**TRIAL, "Gurugram": 0, "Hyderabad": 0}), sc[2], 1)


def test_refund_risk_and_time_zone_proof(pdf):
    """Two claims in the memo and the data quality page, recalculated from the raw files."""
    n = pdf[3][pdf[3].night].copy()
    e = pd.read_csv(RAW / "experiment_assignment.csv").merge(pd.read_csv(RAW / "customers.csv")[["customer_id", "city"]], on="customer_id")
    n["v"] = 0.22 * (n.gmv - n.discount) + n.delivery_fee - 58 - 7 - n.refund
    c = n[n.customer_id.map(e.set_index("customer_id").experiment_group) == "control"]
    scale = e.groupby("city").experiment_group.apply(lambda g: len(g) / (g == "control").sum())
    rf = pd.read_csv(ROOT / "outputs" / "econ_refund_scenarios.csv")
    close((c.groupby("city").v.sum() * scale).sum() - 12 * 56 * 2300, rf.recommended[2], 1)
    close(rf.recommended[0], pd.read_csv(ROOT / "outputs" / "econ_scenarios.csv").total[3], 1)
    raw = pd.read_csv(RAW / "orders.csv", usecols=["order_id", "created_at"])
    utc = raw.created_at.str.endswith("Z")
    raw["t"] = pd.to_datetime(raw.created_at.str.replace("Z", "").str.replace("T", " "))
    both = raw[utc].groupby("order_id").t.first().to_frame("u").join(raw[~utc].groupby("order_id").t.first(), how="inner")
    assert len(both) == 1547 and ((both.t - both.u) == pd.Timedelta(minutes=330)).all()


def test_night15_discount_risk(pdf):
    """The discount table in the memo and report, recalculated from the raw files."""
    n = pdf[3][pdf[3].night].copy()
    e = pd.read_csv(RAW / "experiment_assignment.csv").merge(pd.read_csv(RAW / "customers.csv")[["customer_id", "city"]], on="customer_id")
    c = n[n.customer_id.map(e.set_index("customer_id").experiment_group) == "control"]
    scale = e.groupby("city").experiment_group.apply(lambda g: len(g) / (g == "control").sum())
    table = pd.read_csv(ROOT / "outputs" / "econ_discount_scenarios.csv")
    for i, share in enumerate((0.22, 1, 0)):           # share of each discount that Zippto pays
        v = lambda x: 0.22 * x.gmv - share * x.discount + x.delivery_fee - 58 - 7
        close((v(c).groupby(c.city).sum() * scale).sum() - 12 * 56 * 2300, table.recommended[i], 1)
        close(v(n).sum() - 16 * 56 * 2300, table.today[i], 1)
    p = pd.read_csv(ROOT / "outputs" / "econ_promo.csv").set_index("group")
    coded = n[n.promo_code == "NIGHT15"]
    assert p.orders["NIGHT15"] == len(coded) and p.orders.sum() == len(n)
    assert n[n.promo_code != "NIGHT15"].discount.eq(0).all()      # every night discount comes from this code
    close(p.aov["NIGHT15"], coded.gmv.mean()); close(p.discount["NIGHT15"], coded.discount.mean())


def test_every_row_has_a_city_and_totals_add_up():
    o = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
    assert o.city.notna().all() and o.city.nunique() == 4 and o.order_id.is_unique
    assert (o.city == o.store_id.map(pd.read_csv(RAW / "stores.csv").set_index("store_id").city)).all()
    assert (o.refund_gmv >= 0).all() and (o.refund_gmv <= o.gmv + 0.01).all()   # stored as positive amounts
    night = o[o.is_night]
    assert night.since_launch.all() and not o.hour_ist.isin([4, 5]).any()
    close(night.night_store_cost.sum(), 16 * 56 * 2300, 0.01)          # every rupee of store cost is charged once
    close((o.net_revenue - o.rider_cost - o.packaging_cost - o.night_store_cost - o.cm).abs().max(), 0, 1e-6)
