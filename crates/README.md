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
ground truth, model features or allocations enter this graph. Future flow
and search modules enforce shared capacity, horizon and depth.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.
