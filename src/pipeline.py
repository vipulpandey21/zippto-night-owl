"""Raw CSVs -> clean tables -> answers to the 12 questions. Run: python src/pipeline.py"""
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
ORDERS_SHA256 = "edc4f4fe34450a0651fdc2e34a60a2aca5d440c7de36e5461391f58b191b643a"


def get_data():
    """Download the official dataset once and check it is the file this work was built on."""
    if not (RAW / "orders.csv").exists():
        RAW.mkdir(parents=True, exist_ok=True)
        archive, _ = urllib.request.urlretrieve(URL)
        zipfile.ZipFile(archive).extractall(RAW)
    digest = hashlib.sha256((RAW / "orders.csv").read_bytes()).hexdigest()
    assert digest == ORDERS_SHA256, "orders.csv differs from dataset v1.1"


def build(con):
    """Load the raw files and run the two SQL steps."""
    con.execute(f"CREATE TABLE orders_raw AS SELECT * FROM read_csv('{RAW.as_posix()}/orders.csv', all_varchar=true)")
    for table, file in {"customers": "customers", "stores": "stores", "riders": "riders",
                        "experiment": "experiment_assignment", "rider_costs": "cost_rider_by_hour"}.items():
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv('{RAW.as_posix()}/{file}.csv')")
    sheet = json.loads((RAW / "cost_sheet.json").read_text())
    con.execute("CREATE TABLE costs AS SELECT ?::DOUBLE gross_margin, ?::DOUBLE packaging_cost, ?::DOUBLE night_store_cost",
                [sheet["gross_margin_on_goods"], sheet["packaging_cost_per_order"],
                 sheet["night_store_cost_per_store_per_night_inr"]])
    for step in ("01_clean.sql", "02_margin.sql"):
        con.execute((ROOT / "sql" / step).read_text(encoding="utf-8"))


def answers(con):
    """Run the 12 question files and stack them into one answer table."""
    frames = []
    for i in range(1, 13):
        sql = (ROOT / "sql" / "questions" / f"q{i:02d}.sql").read_text(encoding="utf-8")
        frames.append(con.execute(sql).df().assign(question=i, query_file=f"sql/questions/q{i:02d}.sql"))
    return pd.concat(frames)[["question", "item", "value", "query_file"]]


def write_answer_page(table):
    """The answer table for people: each question, its answer and the query that produced it."""
    page = ["# The 12 answers, each with its query", "", "Written by `src/pipeline.py`. The queries run on tables built by "
            "[01_clean.sql](../sql/01_clean.sql) and [02_margin.sql](../sql/02_margin.sql).", ""]
    for q, rows in table.groupby("question"):
        title, *body = (ROOT / rows.query_file.iloc[0]).read_text(encoding="utf-8").strip().split("\n")
        page += [f"## {title.removeprefix('-- ')}", "", "| Item | Value |", "|---|---:|"]
        page += [f"| {r.item} | {f'{r.value:,.4f}'.rstrip('0').rstrip('.')} |" for r in rows.itertuples()]
        page += ["", "```sql", *body, "```", ""]
    (OUT / "ANSWERS.md").write_text("\n".join(page), encoding="utf-8", newline="\n")


def quality_log(con):
    """One line per data issue: rows affected, fix, and rows before and after."""
    one = lambda sql: con.execute(sql).fetchone()[0]
    raw = one("SELECT count(*) FROM orders_raw")
    dedup = one("SELECT count(*) FROM orders_dedup")
    typed = one("SELECT count(*) FROM orders_typed")
    refunds = one("SELECT count(*) FROM refunds")
    clean = one("SELECT count(*) FROM orders_clean")
    cancelled = one("SELECT count(*) FROM orders_typed WHERE status = 'CANCELLED'")
    bad_city = one("SELECT count(*) FROM orders_raw WHERE city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad')")
    spaces = one("SELECT count(*) FROM orders_raw WHERE city <> trim(city)")
    utc = one("SELECT count(*) FROM orders_raw WHERE source_system = 'legacy_pos'")
    flipped = one("""SELECT count(*) FROM orders_clean WHERE source_system = 'legacy_pos'
                     AND is_night <> (hour(ts_ist - INTERVAL 330 MINUTE) < 4)""")
    # Proof the time zone fix is right: stores are shut 04:00-06:00 and nights did not exist before launch.
    proof = """SELECT count(*) FILTER (hour(t) IN (4, 5)), count(*) FILTER (hour(t) < 4 AND t < TIMESTAMP '2026-09-28') FROM ({})"""
    before = con.execute(proof.format("SELECT ts_ist - CASE WHEN source_system = 'legacy_pos' THEN INTERVAL 330 MINUTE ELSE INTERVAL 0 MINUTE END AS t FROM orders_clean")).fetchone()
    after = con.execute(proof.format("SELECT ts_ist AS t FROM orders_clean")).fetchone()
    # Direct proof: some orders were saved by both systems, once in UTC and once in IST. After the fix the two times must be equal.
    pair = con.execute("""SELECT count(*) FILTER (l <> a), count(*) FILTER (l + INTERVAL 330 MINUTE <> a) FROM (
                              SELECT order_id, max(t) FILTER (source_system = 'legacy_pos') AS l, max(t) FILTER (source_system <> 'legacy_pos') AS a
                              FROM (SELECT *, CAST(replace(rtrim(created_at, 'Z'), 'T', ' ') AS TIMESTAMP) AS t FROM orders_raw) GROUP BY order_id)
                          WHERE l IS NOT NULL AND a IS NOT NULL""").fetchone()
    pd.DataFrame([("Orders at 04:00-06:00, when stores are shut", before[0], after[0]), ("Night orders before nights launched", before[1], after[1]),
                  ("Orders saved by both systems with two different times", pair[0], pair[1])],
                 columns=["check", "without_fix", "with_fix"]).to_csv(OUT / "timezone_proof.csv", index=False)
    rows = [
        ("Duplicate order rows", raw - dedup, "Keep one row per order_id", raw, dedup),
        ("Test orders (is_test, customer C_TEST_QA)", dedup - typed, "Remove", dedup, typed),
        ("City spellings (13 variants of 4 cities)", bad_city, "Trim, lower-case, map to 4 names", typed, typed),
        ("  of which hidden trailing spaces", spaces, "trim() before mapping", typed, typed),
        ("UTC timestamps mixed with IST", utc, "Add 5h30m to legacy_pos rows", typed, typed),
        ("  delivered orders that change day/night after the fix", flipped, "Classify on IST only", typed, typed),
        ("Refunds stored as negative rows", refunds, "Move to a refunds table, link to original order", typed, typed - refunds),
        ("Cancelled orders", cancelled, "Exclude: only delivered orders count", typed - refunds, clean),
    ]
    assert typed - refunds - cancelled == clean
    return pd.DataFrame(rows, columns=["issue", "rows_affected", "fix", "rows_before", "rows_after"])


def main():
    get_data()
    con = duckdb.connect()
    build(con)
    OUT.mkdir(exist_ok=True)
    table = answers(con)
    table.to_csv(OUT / "answers.csv", index=False)
    write_answer_page(table)
    log = quality_log(con)
    log.to_csv(OUT / "data_quality.csv", index=False)
    con.execute(f"""COPY (SELECT order_id, customer_id, store_id, city, ts_ist, order_date, hour_ist, is_night,
        since_launch, week_no, experiment_group, gmv, discount, delivery_fee, promo_code, promised_minutes,
        delivered_minutes, refund_gmv, net_revenue, rider_cost, packaging_cost, night_store_cost, variable_cm, cm
        FROM order_margin ORDER BY ts_ist, order_id)
        TO '{(ROOT / 'data' / 'orders_clean.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    # City comes from the customer list, so users who never ordered keep their city.
    con.execute("CREATE TABLE users AS SELECT e.customer_id, e.experiment_group, c.city FROM experiment e JOIN customers c USING (customer_id)")
    for t in ("store_nights", "users"):
        con.execute(f"COPY (SELECT * FROM {t} ORDER BY ALL) TO '{(ROOT / 'data' / (t + '.parquet')).as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
    print(log.to_string(index=False)); print(); print(table.to_string(index=False))


if __name__ == "__main__":
    main()
