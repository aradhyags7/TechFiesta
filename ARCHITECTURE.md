# Stratum architecture

## Processing order

1. Data adapters normalize sources into event-time ordered batches. Retain incomplete observations. Generate historical features using only what was available at the decision time.
2. L1 rules and L2 LightGBM establish baselines. L3 HeteroGraphSAGE or Multi-PNA produces scores and embeddings. L4 PU training, L6 anomaly features and L8 distilled inference are experiments.
3. L5 Leiden generates candidate rings. Rust AFCE explores feasible paths within and across communities. Keep separate hypotheses for ambiguous attribution. Prism recomputes a copy for hypothetical exclusions.
4. L9 Spectra proposes roles. Aegis reviews bystander exposure. Genome fingerprints feed L10 Nexus, which separates shared identifiers from similarity leads. L11 Chronos stores time-indexed results. Record both the estimated change date and when it became observable.
5. Preserve the original ring score and log role, operation and growth adjustments separately. L7 assembles source-linked evidence. The API serves the workstation and receives human feedback for subsequent reviewed datasets.

## Runtime boundaries

Parquet and Arrow carry batches. The Python worker calls Rust through PyO3. FastAPI exposes versioned resources and streams events to React. PostgreSQL holds case state. NATS is planned for replay. The UI renders evidence without recalculating model outputs.

## Validation

Use NFPC for supported account tasks. Multi-hop paths may be incomplete. Use AMLworld pattern metadata where available and controlled Stratum Lab scenarios for role, bystander and operation labels. Compare AFCE to independent bounded reference solutions. Keep training and evaluation chronologically separate.
