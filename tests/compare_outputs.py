"""Compare a fresh rebuild with the published numbers. Run: python tests/compare_outputs.py <folder with the published outputs>

The 12 answers must match exactly. Other tables may differ by 0.001%, because curve fitting rounds differently on each system.
"""
import sys
from pathlib import Path

import pandas as pd

old, new = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / "outputs"
names = sorted(p.name for p in old.glob("*.csv"))
assert names and names == sorted(p.name for p in new.glob("*.csv")), "the list of tables changed"
assert (old / "ANSWERS.md").read_text(encoding="utf-8") == (new / "ANSWERS.md").read_text(encoding="utf-8"), "ANSWERS.md changed"
for name in names:
    exact = name == "answers.csv"
    pd.testing.assert_frame_equal(pd.read_csv(old / name), pd.read_csv(new / name), check_exact=exact,
                                  **({} if exact else {"rtol": 1e-5, "atol": 1e-6}), obj=name)
print(f"{len(names)} tables match the published numbers")
