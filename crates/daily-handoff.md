# AMLSim daily transfer handoff

## February 11 demo policy

Harsh's builder at [037de8c](https://github.com/aradhyags7/TechFiesta/commit/037de8c)
sets depth 2, gap 172,800 seconds and horizon 172,800 seconds before
selecting seeds. [daily-window.json](daily-window.json) now matches it.
No override is needed on that version. Depth counts events, so this
allows one transition, even when more events could fit in the horizon.

| Separation | Supported seed hint from this pair | Native eligibility | Reward per minor unit |
|---|---|---|---:|
| Same day without source order | No | No | — |
| Next day | Yes, subject to the seed filters | Yes | 5,000 |
| Exactly two days | No | Yes | 0 |
| Three days | No | No | — |

This assumes the same currency, a shared intermediate account and two
visible transfers. The selector prefers candidates with a strictly later
exit strictly inside the gap. AFCE accepts the inclusive boundary and can
return a zero-reward witness when there is no better path. Check the
lead's numerator before describing an attribution as positively scored.
Count competing exits and review alternatives on busy accounts. The
window is a demo choice, with no measured false-link rate.

Only a trusted increasing source sequence on both events permits a tie.
CSV ordinals and transaction IDs do not establish intraday order.
Use an explicit dataset policy shared by the seed selector and AFCE.
Inferring daily precision from midnight timestamps could silently widen
the window for other ledgers. Elapsed time here means calendar-day
separation at the extract's precision.

## Verify an existing two-event result

Run against the original demo DB and the matching synthetic extract.
The checker opens SQLite read-only and defaults to the February 11
snapshot and evidence prefix `8eec749d`. It rejects missing or ambiguous
records. Use the full ID with `--prefix` when available.

```powershell
$base = Join-Path $env:LOCALAPPDATA STRATUM
python crates/check_daily_pair.py "$base/demo/amlsim-demo.db" "$base/benchmarks/amlsim-24k-v1/transactions.jsonl"
```

For the reported record, check that the ordered IDs resolve to
`amlsim-tx-460195` and `amlsim-tx-462957`. Evidence transaction IDs are stored in
sorted order, so the checker determines direction from the source dates.
It checks endpoints, currency, cutoff and the time window and counts
visible next-day and second-day exits, including the selected one.
The capacity is an upper limit. Confirm the actual attributed amount and
seed using the original native lead and request. This check alone cannot
prove that the same funds moved, or establish illicit activity.

## Earlier builder diagnosis

The [extract](../packages/ml/tools/amlsim_extract.py) writes all events at
midnight UTC with day precision. The [loader](../apps/worker/src/stratum_worker/pipeline/amlsim_loader.py)
passes the timestamps through without an ordering map. The
[worker](../apps/worker/src/stratum_worker/pipeline/ml_adapter.py) selects
the first candidate with explicit seeds. If none exist it raises an error.
A completed search on this path therefore already had a candidate.

AFCE requires at least two linked, same-currency events. Equal times need
trusted source order. Distinct dates are at least 86,400 seconds apart.
Neither can pass the default 600-second gap and 1,200-second horizon.
With a single currency the engine pops one root, prunes nothing and ends
with no evidence. A higher state budget cannot create eligible paths.
The candidate score and overlap threshold do not filter these paths.

The old native response also omitted the map the adapter reads for case
lineage. That explains missing case ring references independently of the
evidence count. The backend still needs to persist the candidate itself
for a ring lookup. Rebuild the CLI and regenerate the case to see new IDs.

## Reproduce without the shared database

Run from the repository root in PowerShell. The small synthetic check uses
the real worker adapter and a constructed candidate. It needs no model.

```powershell
cargo build --locked --release --manifest-path crates/Cargo.toml -p stratum-cli
$env:PYTHONPATH = "apps/worker/src;apps/api/src;packages/data/src;packages/intelligence/src;packages/ml/src"
python -B -m unittest discover -s crates -p test_daily_handoff.py -v
```

On a machine with the matching extract, feature inputs, ML dependencies
and checkpoint, compare two fresh outputs for the same snapshot. The
first command explicitly restores the earlier timing policy so the
comparison also works with the new defaults. Seed selection may differ.

```powershell
$dir = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
'{"depth":3,"gap_seconds":600,"horizon_seconds":1200}' | Set-Content -Encoding ascii "$dir/old.json"
python scripts/build_amlsim_demo_db.py --output "$dir/default.db" --run-id check-default --afce-config "$dir/old.json"
python scripts/build_amlsim_demo_db.py --output "$dir/daily.db" --run-id check-daily --afce-config crates/daily-window.json
@'
import sqlite3, sys
from pathlib import Path
for name in ("default", "daily"):
    path = Path(sys.argv[1]) / (name + ".db")
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        print(name, db.execute("""
            SELECT r.run_id, m.explored, m.pruned, r.budget_exhausted,
                   json_array_length(r.allocation_ids_json),
                   json_array_length(r.evidence_ids_json), r.lineage_ring_ids_json
            FROM afce_results r JOIN search_metrics m USING (run_id)
        """).fetchall())
'@ | python - $dir.FullName
```

The default path cap
of 50 still applies. A path-limit error is different from empty evidence.
The builder merges overrides into config only. State limits belong in the
request, so putting `max_states` in the override is invalid.

The [account labels](../packages/ml/amlsim-benchmark-labels.md) refer to
February 12–18 outcomes after the February 11 snapshot. They cannot
establish whether a specific earlier path was laundering. Keep labels
out of inference. A daily-window result is a conditional attribution,
and even a second empty result only describes that candidate and policy.
