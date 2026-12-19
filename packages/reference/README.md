# Reference solvers

Bounded instances with explicit constraints and objective → Feasibility, objective value and solver status.

Use Python 3.11+ with the dependencies in requirements.txt. From the repository root in PowerShell run

```powershell
python -m pip install -r packages/reference/requirements.txt
$env:PYTHONPATH = "$PWD/packages/reference/src"
python -m unittest discover -s packages/reference/tests -v
python packages/reference/tests/compare.py
```

`enumerate_paths` accepts validated, deduplicated events from one snapshot.
Use integer ticks in the same unit for event times, gap and horizon. Compare
source sequences only within a common ordering domain. Partition seeds by
currency. The oracle scans all rows independently of the Rust graph.

`exhaustive` checks every bounded integer vector up to a configurable product
limit. `highs` solves an integer packing model with one constraint per event
and rechecks the witness in Python. Compare numerators only for optimal
results. A timeout can include a feasible witness. A size limit yields no
claim. Scores use temporal utility scaled by 10,000 and half-up rounding.

The last command requires Cargo. It runs 100 seeded synthetic cases through
the Rust example twice, reversing row order on replay. It checks path IDs,
integer rewards, witness feasibility, objective and deterministic replay.
The Python solver never receives the Rust path list as optimization input.
