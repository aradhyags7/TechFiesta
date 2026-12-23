# Benchmarking

Frozen datasets, budgets, seeds, hardware and model versions → Reproducible comparison tables and raw run references.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## M8 reconstruction measurements

See the [M0–M9 audit](reports/audit.md) for corrected results and the
additional batch experiment. The original M8 tables are historical.

Run from the repository root with Rust, Python 3.11+ and the project
[reference dependencies](../packages/reference/requirements.txt).
Use a virtual environment and install psutil for process memory sampling.
All examples below use PowerShell. Omit the .exe extension on Linux.

```powershell
python -m pip install psutil -r packages/reference/requirements.txt
New-Item -ItemType Directory -Force -Path target | Out-Null
cargo build --offline --release --manifest-path crates/Cargo.toml -p stratum-afce --example measure --features benchmarks
Copy-Item crates/target/release/examples/measure.exe target/after.exe
python benchmarks/run.py quality benchmarks/results/quality-local target/after.exe
python benchmarks/run.py profile benchmarks/results/profile-local target/after.exe
```

Omit --offline when dependencies
are missing. The output directory must be new. Raw inputs, sample timings,
allocation vectors, executable digests and run summaries stay in the ignored
results tree. Retain those files with the experiment, outside version control.

To repeat the matched experiment, build the same example from commit
`f93300c` in a separate checkout with the same compiler and dependency
versions. Copy its executable to target/before.exe. Pass both executables to
the current runner. Build the baseline with `profile-bounds` instead of
`benchmarks` only for the instrumented pilot. Per-bound clock calls can
distort short timings.

```powershell
python benchmarks/run.py profile benchmarks/results/paired-local target/before.exe target/after.exe
python benchmarks/run.py profile benchmarks/results/timers-local target/instrumented.exe --repeats 21
python -m pip install ./crates/stratum-python
python experiments/ablations/afce/controls.py benchmarks/results/quality-local/controls.jsonl
$env:PYTHONPATH = "$PWD/packages/reference/src"
python packages/reference/tests/compare_prism.py
```

### Protocol

* Quality runs reuse seeds 0–99 from the reference suite. Each input is a
  six-event synthetic graph with explicit seeds, integer amounts, tied or
  missing source order, one currency per search, configured depth and time
  windows. The runner checks eligibility, capacity, numerator and independent
  solver status. Each search is timed seven times after two warmups. The
  last returned witness is checked. Empty optima count as matches.
* AFCE and FIFO share the same bound and branching rule. FIFO orders the
  frontier by insertion. The no-prune control retains bound ordering while
  disabling both bound rejection and zero-reward suffix completion.
  Beam widths cap the retained frontier per currency. These searches charge
  one pop per unit. Greedy, depth two and sampling charge one path visit per
  unit and fill the bottleneck. Greedy uses descending reward and canonical
  IDs. Depth two filters the same list to two-event paths. Sampling uses
  a seeded SplitMix64 shuffle without replacement. A visit and a queue pop
  have different costs. Compare the simple methods on final utility and
  report their work separately.
* Profile runs use one INR seed of 2n units and n parallel exits of 1–3
  units. Depth is two. Delays cycle through 1–9 seconds with 10-second
  gap and horizon limits. Each worker starts fresh per degree and stays
  alive through five warmups and 101 samples. Input order alternates
  between executables. The runner checks witnesses and equivalent search
  counters after every observation.
* Native total measures input parsing through serialization of evidence and
  result records. Round trip adds JSON-line transport and the benchmark
  envelope. Neither includes startup, Python bindings or a database.
  Percentiles use nearest rank. Throughput is repetitions divided by summed
  native time. Peak memory is process peak working set on Windows or VmHWM
  on Linux, including startup and warmups. Missing counters remain null.
