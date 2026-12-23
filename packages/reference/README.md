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
results. A timeout can include a feasible witness. HiGHS records its
configured time limit and finite solver upper bound when available.
A size limit yields no
claim. Scores use temporal utility scaled by 10,000 and half-up rounding.

The last command requires Cargo. It runs 100 seeded synthetic cases through
the Rust example twice, reversing row order on replay. It checks path IDs,
integer rewards, witness feasibility, objective and deterministic replay.
The Python solver never receives the Rust path list as optimization input.

### M4 budget comparison

The same command evaluates six shared pop limits with unrestricted and
width-one queues. It checks monotonic incumbent scores for each fixed policy,
compares bounds to the independent optimum and validates available v1
records against the repository schemas. Replays exclude elapsed time.

Observed objective matches on 100 tiny synthetic cases with seeds 0 through
99, Rust 1.85.0 and HiGHS 1.16.1 are shown below. Equal objective values
can have different feasible allocations. Cases with no eligible path count
as matches when both values are zero.

| State budget | Unrestricted | Width one |
| ---: | ---: | ---: |
| 1 | 72 | 72 |
| 2 | 79 | 79 |
| 4 | 84 | 87 |
| 8 | 94 | 95 |
| 32 | 99 | 95 |
| 100,000 | 100 | 95 |

The width-one policy can discard a better branch permanently. These counts
measure objective agreement on the generated inputs only. They do not
estimate detection accuracy or production performance.

### M6 filtered-ledger comparison

With the current wheel installed in the same environment and the reference
package on PYTHONPATH, run `python packages/reference/tests/compare_prism.py`
from the repository root. Each of 100 graphs is tested with six separate
account exclusions. Both independent solvers rebuild the eligible path
set from filtered rows. The script checks v1 counterfactual schemas, fixed
denominators, removed event counts, certified objectives, allocation
membership and unchanged baseline digests.
The independent single-currency checker also reconstructs every lead's
paths, objective, transitions, source and terminal amounts, residuals,
allocation IDs and evidence IDs. It checks the winner projection separately.
These results use the corrected seed boundary. A path can end at a second
seed but cannot extend beyond it.
