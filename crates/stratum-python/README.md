# M5 native worker handoff

Use the [synthetic job](../stratum-cli/tests/job.json) to exercise both
entry points. Its batch and request match the repository fixtures.
The graph, snapshot, ring, observation time and policy are synthetic
test context. This adapter accepts small JSON inputs.

## Build and check

Run from the repository root with Rust, Cargo and a Python 3.11+ virtual
environment. The CLI builds without Python. For the Python package, pip
uses Maturin to build a wheel from this checkout.

```sh
cargo build --manifest-path crates/Cargo.toml -p stratum-cli
cargo test --manifest-path crates/Cargo.toml --workspace
python -m pip install ./crates/stratum-python
python -m unittest discover -s crates/stratum-python/tests -v
```

The parity tests use the debug CLI by default. Set `STRATUM_CLI` to an
alternate executable path to check a release build. For a redistributable
wheel, run `maturin build --release --manifest-path crates/stratum-python/Cargo.toml`
with Maturin installed. Build separately for each operating system and
architecture.

### CLI

```powershell
Get-Content -Raw crates/stratum-cli/tests/job.json | & crates/target/debug/stratum-cli.exe afce
```

On Unix use `crates/target/debug/stratum-cli afce < crates/stratum-cli/tests/job.json`.
Send exactly one UTF-8 JSON job on stdin. Success writes one JSON response
to stdout. A rejected job exits 1 with an error code in JSON on stderr.
Incorrect command usage exits 2.

### Python

```python
import json
from pathlib import Path
import stratum_native as native

job = json.loads(Path("crates/stratum-cli/tests/job.json").read_text())
handle = native.load_snapshot(job["batch"], job["manifest"])
try:
    response = native.run_afce(handle, job["request"], job["config"])
    print(response["manifest"]["stop"], response["manifest_sha256"])
finally:
    native.close_snapshot(handle)
```

Native code copies the input into a frozen ledger. Multiple calls can share
one handle. Rust holds its own reference during each run and releases the
Python interpreter lock during computation. Closing twice is safe. Calls
that already pinned the ledger retain it until they finish. A later call
raises `NativeError("snapshot_closed")`. Bound concurrent work in the worker.

## Input responsibilities

* **Shrikar** supplies normalized v1 transaction rows, the dataset ID,
  v1 graph and snapshot, and optionally a map named `source_sequence`
  from transaction ID to a comparable nonnegative source sequence.
  Omit unknown values. Filter by observation availability upstream.
* **Harsh** supplies the unchanged v1 candidate in `config.candidate`.
  The worker materializes distinct seed IDs in the v1 request. Match
  snapshot and ring IDs. Validate candidate accounts and seeds against
  the pinned ledger. Paths may leave the community. The example reaches
  C from candidate accounts A and B.
* **Run policy** fixes the actual UTC evidence collection time `observed_at`,
  event count limit `depth`, consecutive `gap_seconds`, total
  `horizon_seconds`, per-currency `max_paths` and Jaccard threshold
  `overlap_bps`. Optional `keep` defaults to 1 and `width` defaults to
  unrestricted. Limit state pops via `request.max_states`. The worker
  controls process resources and timeouts. No withheld labels are accepted.

## Response and retries

The job, configuration and response envelope are internal. Only the
individual **v1** result, metrics, allocation and evidence objects follow
the shared schemas. No new API route or event is implied.

1. Inspect `manifest.stop`, `certified` and per-currency counters. A state
   limit retains verified partial evidence with `budget_exhausted=true`.
   A dropped heuristic state suppresses the v1 projection. A null `v1`
   requires review of internal status before any publication. An empty
   allocation list can be a valid completed search.
2. Keep each lead separate. Every ordered path pairs its transaction IDs
   with an integer amount. The sample carries 9,000,000 INR minor units
   across both events. The two rows represent one source amount. Resolve
   allocation and evidence IDs within the same run and immutable snapshot.
   Wide aggregate amounts and objective numerators are decimal strings in
   the internal manifest.
3. Pin input artifacts and the actual engine build in durable worker
   storage. Compare `manifest.context_sha256` on retries using the same
   run ID. Reject conflicts. Preserve `observed_at` on identical retries.
   The ledger digest includes normalized accounts, events and known order.
   The manifest digest covers the native JSON serialization of the manifest
   and excludes elapsed time. These digests are native comparison keys.
   A digest alone cannot retrieve a stored object.
4. Save the manifest and matching records before emitting completion.
   A handle remembers one context digest per successful AFCE run ID until
   closed. Concurrent conflicting runs cannot both succeed. Trace sampling
   can vary without changing the context. A new handle or CLI invocation
   has no prior bindings, so cross-process enforcement stays with the worker.

### Internal adapter version 3

The worker reads `manifest.lineage_ring_ids`, keyed by snapshot ID.
Version 3 includes the validated input ring in this map even for an empty
search. It records the candidate submitted to the engine. It does not
confirm a ring or create a candidate record in the database. The map
is covered by the manifest digest and is outside the closed v1 result.
Recompute older baselines before using them with this build of Prism.
See the [AMLSim reproduction](../daily-handoff.md).

The eligibility policy `seed-boundary-v1` permits termination at a second
seed and forbids using it as an intermediate event. Rebuild the CLI and
wheel together. Preserve old recordings under their original build.
Use a fresh run ID to recompute before Prism because old manifests will
fail baseline replay. The closed v1 wire records are unchanged.

Each lead's `support` records the currency, one-based rank within that
currency, objective numerator and unresolved seed amount against the
original denominator, including masked seed capacity in Prism. Touched
events list observed, injected, terminated and residual amounts. An
untouched event retains its full observed capacity. Transitions resolve
ordered transaction IDs and attributed minor units within that lead.
For the example job TX-01 → TX-02 carries 9,000,000. The TX-01 residual
is 1,000,000. Reversing the transition or increasing it by one fails
the independent support check. Each partition also records the eligible
path count, generated states and peak frontier. The archive holds examples
encountered during top-one search without a global top-K guarantee.

Keep this metadata internal pending review with Shrikar, Mayur and
Sameera. The worker should preserve the original ring score, snapshot and
build. Display partial status even when a verified witness exists.

## Failure handling

Catch `stratum_native.NativeError` and inspect `exc.args[0]`. The CLI
returns the same engine codes in its `error` field.

| Code | Worker action |
| --- | --- |
| invalid_job, invalid_json, invalid_batch, invalid_manifest, invalid_ledger | Check shape, IDs, source order, timestamps, currency and membership. |
| invalid_request, invalid_config, invalid_candidate, snapshot_mismatch, unknown_seed | Correct the input or join before retrying. |
| path_limit | Enumeration exceeded its guard. Review the configuration under a fresh run ID. |
| snapshot_closed | Load the pinned batch and manifest again. |
| run_conflict | Retry with the original context or assign a fresh ID for a changed run. |
| search_failed, internal_error | Record failure and investigate. Never publish a successful result. |

## M6 Prism

Pass the full saved AFCE response as the baseline. This example uses the
same installed package and synthetic job as above.

```python
import json
from pathlib import Path
import stratum_native as native

job = json.loads(Path("crates/stratum-cli/tests/job.json").read_text())
request = dict(schema_version="1.0.0", scenario_id="P1", run_id="R1",
               excluded_account_ids=["B"])
handle = native.load_snapshot(job["batch"], job["manifest"])
try:
    baseline = native.run_afce(handle, job["request"], job["config"])
    comparison = native.run_prism(handle, baseline, request)
    print(comparison["comparisons"])
finally:
    native.close_snapshot(handle)
```

For the CLI, send one object with `batch`, `manifest`, `baseline` and
`request` on stdin to `stratum-cli prism`. Only the nested request and
the output's `result` are v1 counterfactual objects. Keep the full
comparison envelope internal. The `simulated` field contains the separate
AFCE response. In this example both events touch B. The simulated INR
partition has no eligible seeds and its attributed amount is zero.

Reject `invalid_scenario` for malformed exclusions, `unknown_account` for
absent accounts and `stale_baseline` for a mismatched run, ledger, replay
or chained simulation. Use a new scenario ID for changed exclusions.
The worker must load a trusted saved baseline and retain its immutable
input and engine build. Replay checks consistency, not authenticity.
The original AFCE computation is repeated before each simulation, so
allow for both searches in worker resource planning.

See [Prism comparison semantics](../stratum-prism/README.md) for status
handling. Deployment, persistence and endpoints remain service-owned.

## M7 historical replay and tracing

For historical runs, put a `history` object in the internal snapshot
manifest. An example for the two-event fixture follows.

```json
{
  "visibility": "observed",
  "model_version": "fixture-v1",
  "model_cutoff": "2025-12-01T00:00:00Z",
  "candidate_as_of": "2026-01-01T10:05:00Z",
  "arrivals": [
    {"transaction_id": "TX-01", "available_at": "2026-01-01T10:00:00Z"},
    {"transaction_id": "TX-02", "available_at": "2026-01-01T10:05:00Z"}
  ]
}
```

In observed mode supply exactly one arrival per unique transaction.
Both event time and availability must be at or before the snapshot cutoff.
The graph must already identify the exact visible transaction set and the
account universe known at that cutoff. The native reader filters input rows
and sequence metadata and verifies graph membership. Future rows and late
arrivals are excluded from the replay hash. The worker must pin the
historical account list, model and candidate. Native checks enforce
model cutoff <= candidate time <= snapshot time against supplied metadata.
The adapter cannot inspect training history or validate those declarations.

When only event times exist, use `retrospective` and omit arrivals.
The manifest labels that limitation. Omit history only for an already
prepared M5 snapshot with upstream visibility checks. An invalid historical
join fails with `invalid_history`, `invalid_manifest` or `invalid_ledger`.

Set `config.trace_limit` to a maximum of 10,000 pops. Zero or omission
disables tracing. The top-level `trace` is an internal diagnostic outside
v1 and the replay digest. Read `dropped_events` before treating the stored
prefix as complete. Sequence numbers follow the global dequeue order.
State, parent, child and heuristic-drop IDs are local to a currency.
The cursor identifies the next ordered path. The incumbent records verified
support, an objective numerator and the amount counted once at source.
Bound prunes and discarded queue entries have separate counters. Wall time
can vary. No trace is sent to an external service.

Pass the AFCE response directly to Prism. It verifies the deterministic
baseline without replaying optional telemetry. The worker owns seek
generations, storage and event delivery. Consumers should reject responses
whose run or snapshot no longer matches the requested view.
