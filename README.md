# Zippto Night Owl

Are midnight-to-4 AM orders making or losing money? India AI Open, Round 2, Data Analyst (Build).

**Answer:** they lose ₹21.52 each. A night order earns ₹48.71 after rider and packaging, but night stores cost ₹70.23 per order. Bengaluru and Mumbai are close to break-even; Gurugram and Hyderabad get half the orders they need. Free delivery raised night orders by 14.9%, but the lift fell from 37% in week 1 to zero in week 8.

- **Report and CFO memo:** [report/Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf)
- **Live dashboard:** _add link after deploying_
- **Answer table with queries:** [outputs/ANSWERS.md](outputs/ANSWERS.md) (also as [CSV](outputs/answers.csv))

[![Rebuild and test](https://github.com/vipulpandey21/zippto-night-owl/actions/workflows/tests.yml/badge.svg)](https://github.com/vipulpandey21/zippto-night-owl/actions/workflows/tests.yml) Every push rebuilds all numbers from the official dataset and fails if any of them changes.

## Where each requirement is

| Requirement | Where to look |
|---|---|
| M1 Data quality | Report page 3, [data_quality.csv](outputs/data_quality.csv), [01_clean.sql](sql/01_clean.sql) |
| M2 Unit economics | Report pages 3 and 4, [02_margin.sql](sql/02_margin.sql) |
| M3 The 12 questions | [ANSWERS.md](outputs/ANSWERS.md), report pages 2 and 8 |
| M4 Experiment | Report pages 5 and 6, [experiment.py](src/experiment.py) |
| M5 Dashboard | [app.py](app.py), live link above |
| M6 CFO memo | Report page 1 |
| M7 AI judgment | Report page 7 |
| Bonus: day orders, 4-week forecast, ask the data | Report page 6, dashboard |

## Run it

Needs Python 3.12 or newer.

```
pip install -r requirements-dev.txt
python src/pipeline.py      # downloads the dataset, cleans it, answers the 12 questions
python src/experiment.py    # free delivery vs control
python src/economics.py     # margin tables, break-even, bonus analyses
python src/make_report.py   # PDF report
pytest -q                   # recomputes the 12 answers in pandas and the experiment intervals by resampling
streamlit run app.py        # dashboard
```

## What is where

| Path | What it does |
|---|---|
| `sql/01_clean.sql` | Duplicates, test orders, city names, UTC to IST, refunds |
| `sql/02_margin.sql` | Contribution margin per order, including the night store cost |
| `sql/questions/` | One query for each of the 12 questions |
| `src/pipeline.py` | Runs the SQL in DuckDB and writes `outputs/` and `data/` |
| `src/experiment.py` | Randomisation checks, effects with confidence intervals, novelty test |
| `src/economics.py` | Margin by city and hour, break-even, refund and discount risk, day-order spillover, 4-week forecast |
| `src/ask.py` | Turns a plain-English question into one SQL query, using fixed rules |
| `app.py` | Streamlit dashboard |
| `tests/test_answers.py` | Second calculation of every answer, sharing no code with the SQL |

## Definitions

- Night is 00:00 to 04:00 IST. Since launch means from 28 September 2026, 00:00 IST.
- Margin = 22% × (GMV - discount) + delivery fee - rider - packaging - night store cost.
- Night store cost is ₹2,300 per night-enabled store per night, shared by that store-night's orders.
- A refund belongs to the order it refunds, not to the time it was booked.
- The margin counts 22% of each discount, as in the brief. [econ_discount_scenarios.csv](outputs/econ_discount_scenarios.csv) shows each plan if Zippto pays the full NIGHT15 discount instead.
