# M0–M9 native audit

The handbook's page 10 restriction changes the eligible path set. Both
the original Rust generator and independent reference allowed a second
designated seed inside a path. Agreement between them missed the error.
For seeds AB and BC, AB → BC and BC → CD remain valid. AB → BC → CD
is excluded. Both shorter paths debit the same BC capacity. This rule is
now tested directly in both languages. The [original M8 report](M8.md)
remains a record of the earlier experiment.

## Acceptance review

| Milestone | Checked implementation and outcome |
|---|---|
| M0 | [Model and review boundaries](../../research/mathematics/README.md) cover the objective, safe bounds, fixtures and open schema decisions. The team's approval of shared extensions is still external. |
| M1 | [Ledger checks](../../crates/stratum-graph/tests/ledger.rs) cover indexed windows against scans, ties, cycles, duplicate conflicts, currencies and a newly tested empty snapshot with an isolated account. |
| M2 | [Allocation tests](../../crates/stratum-flow/tests/allocation.rs) reproduce 94,500 source units, merge rollback and conservation. Seed boundaries now match the plan. HiGHS retains the time limit and available upper bound. |
| M3 | [Exact comparison](../../packages/reference/tests/compare.py) matched both independent oracles and reversed replay on 100 cases. Bound tests enumerate completions and check the optimized fallback. |
| M4 | Budget, interrupt, overlap and heuristic-loss tests passed. Separate lead support now includes rank, objective, unresolved seed amount, observed and residual values, injections, terminals and transitions. |
| M5 | [Worker checks](../../crates/stratum-python/tests/test_worker.py) cover installed wheel, CLI, pinned snapshots and typed errors. A conflicting successful run ID on one handle now fails. Durable retry enforcement across handles remains service-owned. |
| M6 | [Prism checks](../../packages/reference/tests/compare_prism.py) matched 600 filtered-ledger optima and preserved 100 baseline replays. The independent checker validates each selected overlay witness. |
| M7 | [History and simulator tests](../../crates/stratum-python/tests/test_replay.py) cover observation cutoff, tied order, bounded trace, truth exclusion, insufficient funds and stable replays. |
| M8 | Updated results below cover search controls, amount approximations, overlap, explicit seed coverage and independent batch parallelism. |
| M9 | [Live demo and fallback](../../crates/README.md#m9-native-demo-and-offline-fallback) passed with a fresh recording. The rehearsal rejects corrupted transition support and stale recording digests. |

The release workspace passed 30 Rust tests. The profiling feature passed
nine AFCE tests, overlapping the workspace suite. Python passed 18 worker,
four demo and four reference tests. These checks use synthetic data.
The worker envelope is internal version 2. See the [migration and retry
guide](../../crates/stratum-python/README.md#internal-adapter-version-2).
No shared v1 field changed.

## Current reconstruction results

Same [quality protocol](../README.md#protocol) and synthetic seeds 0–99.
Each budget column counts matches to the optimal objective out of 100.
The gap at eight is the mean shortfall divided per case by 10,000 times
seed capacity. Work and median search time refer to the 100,000 cap.
The last three methods count path visits, the others count queue pops.
These units have different costs. Empty optima count as matches.

| Method | 1 | 4 | 8 | 32 | 100,000 | Gap at 8 | Total work | Median µs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| AFCE | 72 | 84 | 94 | 99 | 100 | 0.00936 | 1047 | 1.5 |
| FIFO | 72 | 80 | 87 | 99 | 100 | 0.02243 | 1156 | 1.6 |
| No pruning or zero shortcut | 72 | 84 | 94 | 99 | 100 | 0.00936 | 4287 | 3.2 |
| Beam 1 | 72 | 87 | 95 | 95 | 95 | 0.00719 | 346 | 1.2 |
| Beam 4 | 72 | 84 | 94 | 99 | 99 | 0.00936 | 735 | 1.4 |
| Greedy | 72 | 87 | 89 | 89 | 89 | 0.02021 | 247 | 0.3 |
| Sampling | 60 | 73 | 73 | 73 | 73 | 0.04621 | 247 | 0.3 |
| Depth two | 66 | 79 | 79 | 79 | 79 | 0.03049 | 178 | 0.3 |

All 4,000 final witnesses passed independent checks. AFCE used 305 safe
prunes at the highest cap. The no-prune control still uses bound priority.
For the 512-exit single-seed hub, search p50/p95/p99 was 2.755 / 4.077 /
5.103 ms, compared with 11.144 / 14.951 / 20.316 ms on f93300c. Native
median total was 4.480 ms versus 12.564 ms. Both stopped at 128 pops.
The current build also assembles richer lead support, so the comparison
includes other changes. At 16 exits median total rose from 0.195 to 0.258 ms.

## Additional controls

* A0 found 547 topological candidates and 247 eligible paths under the
  same seed boundaries. Independent path maxima overcommitted 61 graphs.
* A3 enumerated identical feasible vectors and optima on 88 graphs with
  at most four paths. Canonical choices took 608 visits versus 1,164
  with permutations.
* A4 used a separate Python layered search on all 100 cases. Keep the
  highest objective at each path cursor and exact residual vector.
  The integer control matched 100 optima and generated 2,739 children.
  Offering only zero or the available maximum matched 98 with 1,191
  children. Independently grouping residuals by floor division by two
  matched 94 with 1,097 children. Total times for seven passes after one
  warmup were 30.55, 15.71 and 14.22 ms respectively. Actual capacities
  were always enforced. These lossy controls stay outside native AFCE.
* Seed coverage at eight pops on the 66 two-seed cases yielded a nonempty
  witness in 49 cases with the first seed alone and 58 with both. Changing
  the universe also changes the denominator and allowed paths. This measures
  coverage only. A5 learned ranking still requires frozen upstream hints.
* A7 retained 224 leads, forming 93 groups at 50% Jaccard and 165 at
  100%. Every alternative was independently checked for both settings.
  Group membership never adds attributed amounts.

## A6 batch experiment

The isolated Rayon 1.11.0 benchmark processes 100 original requests plus
the 66 single-seed variants above. Every job has a distinct ID and an
eight-pop budget. The four-thread pool preserves input order. Compare
every full response with serial output except elapsed milliseconds.
Timing includes native input parsing, ledger construction, search and
result assembly. Pool startup, comparisons and final JSON encoding are
outside the timer. Alternate order for five warmups and 21 measured pairs.

| Execution | Batch p50 / p95 / p99 ms | Jobs/s |
|---|---|---:|
| Serial | 35.59 / 38.25 / 43.01 | 5,326 |
| Four threads | 12.74 / 20.26 / 23.91 | 12,885 |

All outputs matched. Both modes shared one process with peak working set
17.62 MiB. This tests independent jobs only. Each individual AFCE search
remained serial. No production scheduling policy changed.

## Reproduction and limits

Use the [benchmark commands](../README.md) and current wheel. From the
repository root run the additional batch measurement in PowerShell.

```powershell
cargo build --manifest-path benchmarks/parallel/Cargo.toml --release --target-dir target/parallel
python benchmarks/batch.py target/parallel/release/stratum-batch-bench.exe benchmarks/results/batch-local
```

Local ignored records under `benchmarks/results/` include
`audit-final`, `audit-profile`, `audited/controls.jsonl` and `batch-audit`.
Runs used Windows 11 build 26300, Intel family 6 model 186 stepping 2,
12 logical CPUs, Rust 1.85.0 release, Python 3.14.5 and HiGHS 1.16.1.
The manifests identify the pre-commit worktree as dirty. The measurement
binary SHA-256 was `4d5df31ae55716d80943b5acd8edb237763af2338e00e69055f938ba18855d6a`
and the batch binary SHA-256 was `98a50db3fba536d36490b813394828031e068308c4d984b1f29b764f2612042b`.
Use repeated measurements for decisions on other hardware.

The synthetic jobs have no validated account labels, planted allocation
truth or frozen ML rankings. No detection, ring recovery or real-world
attribution accuracy follows. External worker persistence, API and UI
delivery, downstream intelligence, team scenario approval and a full
cross-team rehearsal remain unverified. The exercises here cover native
interfaces and local fixtures only.
