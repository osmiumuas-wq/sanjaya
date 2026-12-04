# Proving

Proving Ground contestant integrations, season configurations and report templates (MASTER_PLAN.md 18).

## P6 evaluation design evidence

`evaluation-counterexamples.sql` contains eleven fictional arithmetic cases for Chapter 35: four interval scores, Holm's complete adjusted vector and decision mask, two independent null readouts, forecast issuance, stress inclusion, an undefined empty-slice score, and two mixed-set policy checks. The Holm row counts mismatches against independent constants after a deliberately permuted input is matched back by claim ID; zero mismatches is correct. Each row returns `test_name`, `expected`, `reference_value` and `faulty_value`. NULL is the correct answer for the empty slice; replacing it with zero is an error.

Run from the repository root in PowerShell, using the standard library only:

```powershell
@'
from pathlib import Path
import sqlite3

sql = Path("proving/evaluation-counterexamples.sql").read_text(encoding="utf-8")
with sqlite3.connect(":memory:") as connection:
    rows = connection.execute(sql).fetchall()
assert len(rows) == 11
for name, expected, actual, faulty in rows:
    if expected is None:
        assert actual is None and faulty is not None, name
    else:
        assert actual is not None and abs(actual - expected) < 1e-12, name
        assert faulty is None or abs(faulty - expected) > 1e-12, name
    print(name, "PASS")
'@ | python -
```

All eleven reference results must agree with their constants, and all eleven faulty results must disagree. These are original design fixtures, not a production statistics implementation or empirical forecast evidence. The independent-look calculation assumes two independent tests of true nulls, each with size 0.05; it must not be applied as the false-positive probability of overlapping cumulative tests. The raw interval scores use alpha 0.2 and no alpha/2 weighting.
