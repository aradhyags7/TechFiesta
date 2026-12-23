# AMLSim daily transfer handoff

## Diagnosis for the February 11 demo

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
and checkpoint, compare two fresh outputs for the same snapshot.

```powershell
$dir = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
python scripts/build_amlsim_demo_db.py --output "$dir/default.db" --run-id check-default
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

The opt-in policy permits two days per hop and four days total at the
default depth of three. This gives a one-day hop positive temporal
utility. A gap exactly equal to the allowed maximum gives a two-event
path zero utility. Same-day order remains unknown. The default path cap
of 50 still applies. A path-limit error is different from empty evidence.
The builder merges overrides into config only. State limits belong in the
request, so putting `max_states` in the override is invalid.

The [account labels](../packages/ml/amlsim-benchmark-labels.md) refer to
February 12–18 outcomes after the February 11 snapshot. They cannot
establish whether a specific earlier path was laundering. Keep labels
out of inference. A daily-window result is a conditional attribution,
and even a second empty result only describes that candidate and policy.
