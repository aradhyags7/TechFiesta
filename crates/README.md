# Native engine

## A1 ledger

Run from the repository root with stable Rust and Cargo.

```sh
cargo test --manifest-path crates/Cargo.toml --workspace
cargo fmt --manifest-path crates/Cargo.toml --all -- --check
```

* `stratum-core` defines v1 records, opaque IDs, UTC instants and positive
  minor units. The reader accepts up to nanosecond precision and rejects
  finer input to avoid silently collapsing ordered events.
* `stratum-data` reads normalized JSON bytes. Supply an array of transactions
  and separate graph and snapshot objects. See the [fixture test](stratum-graph/tests/ledger.rs)
  for a complete local example. Its graph and snapshot are test context only.
* `stratum-graph` binds those records to an explicit dataset. Require equal
  graph and snapshot cutoffs and exact transaction membership. Include both
  endpoints in the account list. Replayed identical records collapse by ID.
  Conflicting rows fail the entire build.

Share a completed `Ledger` with `Arc` if multiple runs need it. Use
`window` for inclusive incoming or outgoing ranges and `successors` for
one same-currency step. Both use binary search over sorted event indices.
Unknown keys return `None`, while a known key can yield an empty iterator.
Supply a sequence map only for events with comparable source ordering.
Pass an empty map when ordering is unknown. Never pass row numbers or
transaction IDs as evidence of order.

The caller must establish observation-time availability upstream. Event
time alone cannot establish what was known at a historical cutoff. No
ground truth, model features or allocations enter this graph.

## M2 allocation and M3 exact-small search

1. Parse the v1 request with `stratum_data::request`. The worker is responsible
   for joining the ring to the snapshot. Choose `stratum_flow::Limits` with
   maximum events per path, positive consecutive gap, inclusive total horizon
   and a path count ceiling per currency. Durations used in the reward must
   fit signed 64-bit nanoseconds.
2. Build `stratum_flow::Run::new(&ledger, request, limits)`. This pins the
   snapshot and partitions seed IDs by currency. Every eligible prefix with
   at least two events is a candidate terminal path. A path limit aborts
   construction instead of silently dropping candidates.
3. Call `stratum_afce::exact_run(&run)`. Currency codes are processed in
   sorted order against one state budget. A state limit aborts the request
   with metrics for the interrupted partition. Results are never summed
   across currencies. See [the integration tests](stratum-afce/tests/exact.rs).
4. For each optimum inspect `allocation.amounts()` indexed into
   `allocation.model().paths()`. An empty map means no eligible path.
   `audit()` reports touched events, transition amounts and unique source
   value. Use `residual(id)` for untouched events too. Keep alternatives
   isolated by cloning before a speculative commit.

Exact-small uses the [temporal objective](../research/mathematics/README.md).
Its integer numerator divided by the model denominator is a search utility.
The path set and frontier may grow exponentially. State counts exclude
path generation. This release returns one exact witness or an error.
The test-only JSON-lines adapter is internal to the oracle comparison.

## M4 budgeted AFCE

Use the same frozen `Run` as M3. See [the budget and evidence tests](stratum-afce/tests/anytime.rs)
for complete examples.

```rust
let report = stratum_afce::anytime(&run, Default::default(), Default::default())?;
let records = report.evidence(observed_at, 5000)?;
```

The second argument to `anytime` is a `Policy`. By default it retains one
verified witness and applies no heuristic queue limit. Increase `keep` for
additional distinct feasible examples. They may include partial allocations
completed with zeros. Only the best objective can be certified. Setting
`width` drops the lowest priority waiting state on overflow per currency.
Peak frontier counts retained entries after trimming. This is a state count,
not a byte limit.

The third argument accepts an optional cancellation flag and monotonic
deadline. The search checks both before each pop. It visits nonempty
currencies in lexicographic round-robin order and shares `max_states`.
One pop includes at most two child states. Generation, bound computation,
verification and archive maintenance cost time within that step. Neither
interrupts nor timing include the earlier graph and path preparation.

Read `stop()` and `certified()` separately. An empty frontier after heuristic
drops carries no optimality claim. Each partition's best numerator and
optional upper bound use its own denominator. Empty archives have value
zero. A missing upper bound means no certified gap is available. Safe
prunes and heuristic drops have independent counters.

### Evidence handoff

Supply an actual UTC collection time at or after the snapshot cutoff and
a Jaccard threshold in basis points from 1 to 10,000. The 50% example
is illustrative. Compare event ID sets only within one snapshot and currency,
in score order against existing representatives. Store intersection and
union counts. A shared event places both hypotheses in overlapping time
windows. Grouping never combines their amounts.

Lead IDs hash a versioned JSON array of dataset, snapshot, run, currency
and sorted path/amount pairs with SHA-256. Allocation IDs incorporate
the lead, event and debit. Evidence IDs also bind the observation time.
The source ledger retains the observed amounts. The worker must bind each
run ID to its immutable inputs, ring, configuration and build before storage.

`Bundle.v1` contains only winner references per currency and the associated
closed v1 records. A state limit sets `budget_exhausted` when work remains.
Cancellation, deadline and heuristic loss withhold this projection. Keep
those statuses, ordered paths, grouping and alternatives internal pending
schema review. Do not infer path matching from per-event totals.

## M5 worker integration

The [Python and CLI guide](stratum-python/README.md) covers the installed
wheel, native snapshot lifecycle, candidate joins, typed failures and
retry checks. Both entry points use the same AFCE adapter. The
[synthetic job](stratum-cli/tests/job.json) is a local integration fixture.

## M6 Prism

[Prism](stratum-prism/README.md) reruns AFCE with selected accounts and
their incident transfers excluded. The [Python and CLI example](stratum-python/README.md#m6-prism)
uses the original snapshot handle and saved AFCE response.

## M7 simulation, tracing and historical runs

The [schedule executor](stratum-simulator/README.md) accepts synthetic
transfer intents. The [worker guide](stratum-python/README.md#m7-historical-replay-and-tracing)
describes observation cutoffs and bounded AFCE diagnostics. See the
[integration checks](stratum-python/tests/test_replay.py) for a schedule
running through the Python wheel, AFCE and Prism.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.
