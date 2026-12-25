# Live AFCE handoff

This check exercises the native stage of Run Live Demo. It calls the
compiled simulator, ML seed selector, worker subprocess adapter, PyO3
binding and the Spectra and Aegis adapter. It also exercises the worker
SQLite writer and API read repository in memory. Candidate membership and
score are synthetic test inputs. No checkpoint or shared database is needed.

## Run from the repository root

Use a Python 3.11+ virtual environment, Rust and Cargo. In PowerShell run

```powershell
cargo build --locked --release --manifest-path crates/Cargo.toml -p stratum-cli
python -m pip install "jsonschema>=4.20,<5" -r packages/ml/requirements-leiden.txt ./crates/stratum-python
$env:PYTHONPATH = "$PWD;apps/worker/src;apps/api/src;packages/data/src;packages/intelligence/src;packages/ml/src"
python -B -m unittest discover -s crates -p test_live_afce.py -v
```

Use a fresh wheel and CLI built together. The internal manifest is now
version 4. Recompute older baselines with fresh run IDs before Prism.
The closed v1 records and shared schemas are unchanged.
The CLI escapes non-ASCII characters in JSON after computing native hashes.
This preserves Unicode identifiers when Windows reads pipes using a legacy
code page. Parse JSON before comparing records.

## Shrikar · request and completion

1. Freeze a single-currency snapshot and use the same cutoff for the
   graph, candidate and observed transfers. For AMLSim daily inputs load
   [daily-window.json](daily-window.json). Pass its gap to the ML seed
   selector and the full policy to `candidates_to_afce_inputs`. Depth 2
   means two transfers. Omit `source_sequence` when intraday order is
   unknown. Never derive order from CSV positions or transaction IDs.
2. Supply the selected request plus the worker envelope's `batch`,
   `manifest` and `config`. Match the ring and snapshot IDs. Optional
   candidate fields `dataset_id`, `run_id` and `currency` must match the
   ledger, AFCE request and seed currency when present. Mismatches raise
   `invalid_candidate`. Give different candidate searches distinct AFCE
   run IDs. The worker helper can reuse its caller's run ID across
   candidates, so assign IDs before submission and keep retries stable.
3. Persist the v1 result, metrics, allocations and evidence together.
   `manifest.lineage_ring_ids[snapshot_id]` identifies the submitted
   candidate, even with no evidence. Keep the candidate record separately.
   The result references only winners. Inspect `budget_exhausted` for a
   partial result. A null v1 projection cannot be published as success.
4. On `path_limit` the CLI exits with failure, writes the error to stderr
   and emits no result. The worker raises `AFCEExecutionError` and the
   binding raises `NativeError`. Persist no evidence for that attempt.
   Changing the path ceiling or policy requires a fresh AFCE run ID.

## Mayur · evidence and paths

Pass the original transactions, candidate, request, result and allocations
through `build_spectra_payload`. Supply `afce_evidence` separately to
Aegis. Each evidence ID resolves within the same run to observed
transaction IDs. An evidence list is ordered by ID, so use the native
`manifest.leads[].paths` for direction. Each entry contains ordered IDs
and one attributed amount in minor units. `support.transitions` records
the corresponding transfers between events. Keep alternatives separate.

The current worker's `AFCEOutput` projects v1 records and ring lineage.
To retain ordered paths and detailed outcomes, Shrikar's adapter must
also retain the native manifest and `manifest_sha256` alongside the result.
These fields remain internal pending consumer review.
The SQLite lineage writer stores allocation IDs. Consumers needing amounts
per transfer also need the allocation rows from the worker output.

| Per-currency outcome | Meaning |
|---|---|
| witness | Positive objective with verified attribution |
| zero_reward_witness | Feasible attribution with zero temporal reward, including a gap of exactly two days |
| no_eligible_paths | Seeds exist but no eligible continuation |
| no_eligible_seeds | All seeds masked in a Prism overlay |
| no_witness_found | Paths exist but this search has no witness yet |

Read the outcome together with `manifest.stop` and `certified`. A
next-day path has reward 5,000/10,000. Unknown same-day order and
three-day gaps yield no path in the daily check.

## Local acceptance results

On the Windows release build, the worker subprocess took 124.65 ms for
seed 41 and 81.40 ms for seed 42 in a two-call smoke run. Each call
explored three states, pruned one, and returned two allocations and one
evidence record without exhausting the budget. These single timings
include process startup and exclude snapshot generation and intelligence.

The five integration tests verified fresh identifiers, schema and reference
checks, CLI and binding parity, Unicode run IDs, stable replay, daily
boundaries, partial results, path-limit rejection, recovery and mismatched
candidate lineage. The split-path check verifies that the two exits of 800
and 100 debit the shared source by 900 minor units. After two writes the
API repository returned each run's original evidence, metrics, ring lineage
and allocation IDs.
Trained inference, durable case persistence, API, SSE and browser execution
require the separate team acceptance test.
