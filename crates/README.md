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

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.
