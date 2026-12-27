<div align="center">

# STRATUM · `FT-04`

**Financial Network Investigation Workstation & Temporal Money-Mule Attribution Engine**

[![Rust Engine](https://img.shields.io/badge/Engine-Rust%20%2B%20PyO3-dea584?style=flat-square&logo=rust)](crates/README.md)
[![Python 3.11+](https://img.shields.io/badge/Pipeline-Python%203.11%2B-3776ab?style=flat-square&logo=python&logoColor=white)](packages/ml/README.md)
[![React 19 + TS](https://img.shields.io/badge/Workstation-React%2019%20%2B%20TypeScript-61dafb?style=flat-square&logo=react&logoColor=black)](apps/web/package.json)
[![Contracts v1](https://img.shields.io/badge/Contracts-JSON%20Schema%20v1-0f766e?style=flat-square)](contracts/schemas/v1)

</div>

> **Investigative Decision Support Only:** STRATUM surfaces leads for **human review** and performs **no automated account actions**. It keeps observed transfers strictly distinct from attributed flows, ML risk estimates, and counterfactual simulations, while preserving full evidence IDs, source snapshots, integer minor currency units, UTC timestamps, and model provenance ([`SECURITY.md`](SECURITY.md)).

---

## Table of Contents

- [Overview](#overview)
- [Architecture & Processing Pipeline](#architecture--processing-pipeline)
- [Investigation Workstation Views](#investigation-workstation-views)
- [Repository Structure](#repository-structure)
- [Rust Engine (`crates/`)](#rust-engine-crates)
- [Python Packages (`packages/`)](#python-packages-packages)
- [Data Contracts (`contracts/`)](#data-contracts-contracts)
- [API Endpoints (`apps/api`)](#api-endpoints-appsapi)
- [Quick Start (Local Development)](#quick-start-local-development)
- [Testing & Verification](#testing--verification)
- [Governance, Security & Contributing](#governance-security--contributing)

---

## Overview

Money-mule networks split, layer, and rapidly forward illicit funds across accounts, making static per-account alerts noisy and multi-hop attribution brittle. **STRATUM** connects point-in-time graph machine learning, an exact/budgeted native Rust temporal flow attribution engine, structural intelligence modules, counterfactual "what-if" exclusion analysis, and a purpose-built interactive investigation workstation:

- **Leakage-Safe Point-in-Time Features & Graph Learning (`L1`–`L5`):** 12-feature historical account extraction, rule baselines, LightGBM + TreeSHAP attribution, HeteroGraphSAGE node scoring & embeddings, and Leiden candidate-ring discovery with explicit AFCE seed hints.
- **Native Rust Temporal Flow Attribution (`AFCE` & `Prism`):** Exact and Anytime Best-First temporal constrained flow attribution over sorted event ledgers (`stratum-afce` / `stratum-cli` / PyO3 wheel), paired with non-mutating account-exclusion counterfactuals (`stratum-prism`).
- **Network Intelligence Stack (`L9`–`L11` & `Genome`):**
  - **Spectra:** Rule-supported role classification (`collector`, `distributor`, `consolidator`, `pass_through`, `exit`, `coordinator`, `bystander`, `unknown`) backed by ordered native flow paths.
  - **Aegis:** Bystander vs. participant exposure analysis comparing attributed funds against historical legitimate payment behavior (`possible_bystander`, `possible_participant`, `uncertain`) with coded review rationales.
  - **Genome:** 55-descriptor (`110`-element normalized vector) network fingerprinting spanning structure, motifs, financial ratios, timing burstiness, counterparty repetition, and role mix.
  - **Nexus:** Hard-link and similarity correlation across candidate rings into multi-ring operations.
  - **Chronos:** Longitudinal snapshot replay tracking ring lineage (continuations, splits, merges, expansions, migrations) and statistically confirmed change-point emergence.
- **Contract-Driven Persistence & Real-Time Streaming:** Canonical JSON Schema v1 exchange payloads, SQLite lineage migrations (`001`–`006`), authenticated REST + Server-Sent Events (SSE) replay/tailing, and human reviewer feedback with atomic audit logging.

---

## Architecture & Processing Pipeline

```mermaid
flowchart LR
    subgraph Data["1. Data & Simulation"]
        D1["packages/data<br/>Ingestion, Dedup, Parquet, Snapshots"]
        D2["packages/simulation<br/>Synthetic Scenarios & Ground Truth"]
    end

    subgraph ML["2. Scoring & Discovery (L1–L5)"]
        M1["L1/L2 Baselines<br/>Rules + LightGBM / TreeSHAP"]
        M2["L3 GraphSAGE<br/>Scores & Embeddings"]
        M3["L5 Leiden Rings<br/>Candidate Rings + Seed Hints"]
    end

    subgraph Engine["3. Native Rust Engine (crates/)"]
        R1["stratum-graph / stratum-flow<br/>Immutable Time-Ordered Ledger"]
        R2["stratum-afce<br/>Budgeted Temporal Flow Search"]
        R3["stratum-prism<br/>Counterfactual Exclusion Re-runs"]
    end

    subgraph Intel["4. Network Intelligence (L9–L11)"]
        I1["Spectra & Aegis<br/>Roles + Bystander Exposure"]
        I2["Genome & Nexus<br/>55-Feature Fingerprints & Operations"]
        I3["Chronos<br/>Lineage & Emergence Change-Points"]
    end

    subgraph Serving["5. Worker, API & Workstation"]
        W1["apps/worker<br/>Job Queue & Pipeline Runner"]
        A1["apps/api<br/>v1 REST + SSE + SQLite Lineage"]
        U1["apps/web<br/>16-View Investigation Workstation"]
    end

    D1 --> M1 --> M2 --> M3
    D2 --> W1
    M3 --> R1 --> R2
    R2 --> R3
    R2 --> I1 --> I2 --> I3
    I1 & I2 & I3 & R2 & R3 --> W1 --> A1 --> U1
```

Architectural rules enforced across modules (see [`ARCHITECTURE.md`](ARCHITECTURE.md)):
1. **Strict Temporal Cutoff Discipline:** Features and graphs use only observations available at `as_of`; truth labels remain isolated from inference and model explainability stays distinct from financial attribution.
2. **Evidence Provenance:** Every flow allocation, role proposal, bystander assessment, counterfactual run, and investigation report links back to dataset, snapshot, run, and immutable `evidence_id` records.
3. **No UI Recomputation:** The React workstation renders verified model outputs, native reconstructions, and evidence metadata without altering or recomputing backend findings client-side.

---

## Investigation Workstation Views

`apps/web` implements **16 views** organized across four investigative workflows ([`apps/web/src/app/navigation.ts`](apps/web/src/app/navigation.ts)), supporting both **Fixture Mode** (offline exploration) and **Live API Mode** (connected to `apps/api`):

| Group | View | Route | Milestone | Capabilities |
|---|---|---|---|---|
| **Operate** | **Command Center** | `/command-center` | `M2` | Global suspicious case queue, WebGL network overview (`@cosmos.gl/graph`), account & ring triage |
| **Operate** | **Live Intelligence** | `/live` | `M2` | Live SSE run playback, generation tailing, real-time account & event updates |
| **Operate** | **Stratum Lab** | `/lab` | `M6` | Launch live simulation configurations, submit custom `AFCE` seed jobs, toggle ground-truth evaluation |
| **Investigate** | **Investigations** | `/investigations` | `M3` | Case inspection, evidence summaries, and authenticated reviewer feedback (`approve` / `clear`) |
| **Investigate** | **Network Explorer** | `/explorer` | `M3` | Multi-layer force/temporal graph (`@antv/g6`, 2D/3D, ELK), ring hull grouping, evidence filters |
| **Investigate** | **Account Intelligence** | `/accounts` | `M3` | Per-account 12-feature telemetry, risk trajectory, counterparties, and role evidence |
| **Investigate** | **AFCE Reconstruction** | `/afce` | `M4` | Time-expanded flow paths, `d3-sankey` allocation diagrams, search bounds & residual budgets |
| **Investigate** | **Chronos** | `/chronos` | `M5` | Rolling snapshot timelines, ring lineage transitions, and PELT/CUSUM emergence markers |
| **Investigate** | **Prism** | `/prism` | `M6` | Side-by-side baseline vs. hypothetical account-exclusion counterfactual graphs |
| **Intelligence** | **Spectra Roles** | `/spectra` | `M5` | Role classification topology, confidence & coverage matrix, path transition breakdown |
| **Intelligence** | **Aegis Bystanders** | `/aegis` | `M5` | Incoming exposure ratios, historical payment behavior, and coded bystander/participant outlooks |
| **Intelligence** | **Genome** | `/genome` | `M7` | 55-descriptor structural, motif, financial, timing, and behavioral fingerprint explorer |
| **Intelligence** | **Nexus** | `/nexus` | `M7` | Cross-ring identifier hard-links, cosine similarity edges, and multi-ring operations graph |
| **Evidence** | **Benchmarks** | `/benchmarks` | `M7` | Synthetic vs. planted benchmark evaluation views & comparative model metrics |
| **Evidence** | **Telemetry** | `/telemetry` | `M7` | API request latencies, SSE stream health, and worker pipeline execution diagnostics |
| **Evidence** | **Report** | `/reports` | `M7` | 6-section printable investigation dossier (`Executive Summary`, `Evidence Ledger`, roles, bystander, ops) + JSON export |

**Frontend Stack:** React 19, TypeScript, Vite 8, Tailwind CSS v4, TanStack React Query & Virtual, Zustand, AntV G6, `@cosmos.gl/graph`, Three.js / React Three Fiber, D3 & `d3-sankey`, ECharts, ELKjs, PixiJS, Vitest, and Playwright.

---

## Repository Structure

```text
TechFiesta/
├── apps/
│   ├── api/                 # Python WSGI v1 REST + SSE server, SQLite migrations (001–006) & repositories
│   ├── worker/              # Background job executor, ML/AFCE/Intelligence pipeline adapters
│   └── web/                 # React 19 + TypeScript Investigation Workstation (15 views)
├── crates/                  # 9-crate Rust workspace: native ledger, AFCE search, Prism, simulator, PyO3, CLI
├── packages/
│   ├── data/                # Ingestion, UTC normalization, deduplication, Parquet/Arrow & snapshot prep
│   ├── ml/                  # Account features, L1 rules, L2 LightGBM+SHAP, L3 GraphSAGE, L5 Leiden, L7 alerts
│   ├── intelligence/        # Spectra roles, Aegis bystander review, Genome, Nexus, Chronos timeline
│   ├── reference/           # Independent exhaustive & HiGHS reference solvers for M3/M6 oracle checks
│   └── simulation/          # Deterministic synthetic scenario generators (10 topologies + combined streams)
├── contracts/
│   ├── schemas/v1/          # Canonical JSON Schemas (common, domain, engine, events, intelligence, investigation, ml, simulation)
│   ├── examples/            # Valid & invalid contract payload samples
│   └── fixtures/            # Minimal shared synthetic fixtures
├── datasets/                # Dataset specifications, mappings & gitignored raw/processed/snapshot dirs
├── scripts/                 # Offline synthetic GraphSAGE trainer & AMLSim demo DB builder
├── benchmarks/reports/      # M0–M9 native algorithm audits & latency/optimality measurements
├── infrastructure/          # Reserved configs for deployment, Docker, MLflow, NATS, observability & Postgres
├── docs/                    # Architecture specs, module boundaries, validation & presentation docs
├── research/                # Mathematical formulation of temporal flow objectives & bounds
└── tests/                   # Cross-module contract & integration test locations
```

---

## Rust Engine (`crates/`)

Managed as a Cargo workspace in [`crates/Cargo.toml`](crates/Cargo.toml) (`edition`/workspace dependencies include `chrono`, `serde`, `serde_json`, `pyo3`, `rayon`):

| Crate | Purpose |
|---|---|
| [`stratum-core`](crates/stratum-core) | Canonical v1 domain types, opaque identifiers, nanosecond-validated UTC instants, integer minor currency units |
| [`stratum-data`](crates/stratum-data) | Streaming JSON reader for normalized transactions, graphs, snapshots, and `AFCE` requests |
| [`stratum-graph`](crates/stratum-graph) | Immutable dataset-bound `Ledger` with binary-searched temporal windows and same-currency successors |
| [`stratum-flow`](crates/stratum-flow) | Frozen `Run` path construction (`Limits`: hop count, consecutive gap, horizon, seed partitioning) |
| [`stratum-afce`](crates/stratum-afce) | Exact-small search (`M3`) & budgeted Anytime Best-First temporal flow engine (`M4`) with certified bounds & SHA-256 evidence IDs |
| [`stratum-prism`](crates/stratum-prism) | Counterfactual ledger overlay rerunning AFCE with excluded accounts removed (`M6`) |
| [`stratum-simulator`](crates/stratum-simulator) | Native synthetic transfer schedule executor for `M7` historical replay and trace verification |
| [`stratum-python`](crates/stratum-python) | `stratum_native` PyO3 Python extension exposing native ledger, AFCE, Prism, and replay bindings |
| [`stratum-cli`](crates/stratum-cli) | Standalone native executable (`adapter_version = 4`) invoked by worker/API subprocess adapters |

---

## Python Packages (`packages/`)

| Package | Path | Key Capabilities |
|---|---|---|
| **Data** | [`packages/data`](packages/data/README.md) | UTF-8 JSON ingestion, ISO-8601 → UTC normalization, `(dataset_id, transaction_id)` dedup, Arrow/Parquet persistence, SHA-256 manifests, leakage-safe feature preparation |
| **ML** | [`packages/ml`](packages/ml/README.md) | 12 account features, L1 rule baseline, chronological split (`train`/`val`/`test`), L2 LightGBM + TreeSHAP, L3 2-layer directed GraphSAGE, L5 Leiden candidate rings & seed hints, L7 alert rendering |
| **Intelligence** | [`packages/intelligence`](packages/intelligence/README.md) | **Spectra** (ordered v4 path role inference), **Aegis** (exposure & merchant/recurring history review), **Chronos** (rolling window evolution, lineage, change-points), **Genome** (`genome-1` 55-descriptor vectors), **Nexus** (hard-links & operations) |
| **Simulation** | [`packages/simulation`](packages/simulation/README.md) | Deterministic generator across 10 topologies (`normal`, `fan-in`, `fan-out`, `gather-scatter`, `scatter-gather`, `multi-layer-chain`, `circular-network`, `connected-networks`, `merchant-exposure`, `gradual-emergence`) with separate truth files |
| **Reference** | [`packages/reference`](packages/reference/README.md) | Independent exhaustive & HiGHS MILP reference solvers verifying Rust exact optima (`M3`) and Prism exclusions (`M6`) |

---

## Data Contracts (`contracts/`)

All cross-service payloads conform to strict JSON Schema `1.0.0` definitions under [`contracts/schemas/v1/`](contracts/schemas/v1):

- **`common/`**: `error`, `identifier`, `money` (integer minor units + ISO-4217 currency), `pagination`, `paginated-response`, `timestamp`
- **`domain/`**: `account`, `counterparty`, `customer`, `graph`, `snapshot`, `transaction`
- **`engine/`**: `afce-request`, `afce-result`, `counterfactual-request`, `counterfactual-result`, `flow-allocation`, `search-metrics`
- **`ml/`**: `candidate-ring`, `embedding`, `features`, `inference-request`, `inference-result`, `risk-score`, `risk-score-status`
- **`intelligence/`**: `account-role`, `bystander-assessment`, `emergence`, `fingerprint`, `network-link`, `operation`, `timeline`
- **`investigation/`**: `case`, `evidence`, `explanation`, `feedback`, `audit-event`, `report`
- **`simulation/`**: `configuration`, `scenario`, `ground-truth`, `simulation-result`
- **`events/`**: `envelope` (SSE / event-log delivery contract)

---

## API Endpoints (`apps/api`)

Served by [`apps/api/src/stratum_api/app.py`](apps/api/src/stratum_api/app.py) with fail-closed `AuthProvider` enforcement (`TestAuthProvider` in dev mode via `x-test-reviewer-id`):

| Method & Path | Purpose |
|---|---|
| `GET /api/v1/events` | Server-Sent Events (SSE) replay & live tailing across event generations |
| `GET /api/v1/events/generations` | List available event stream generations |
| `POST /api/v1/runs` · `POST /api/v1/simulations` | Trigger full investigation / simulation worker runs (`Idempotency-Key` supported) |
| `GET /api/v1/runs/{run_id}` · `GET /api/v1/simulations/{run_id}` | Poll run lifecycle (`queued` / `running` / `completed` / `failed`) |
| `POST /api/v1/analysis/afce` · `GET /api/v1/analysis/afce/{id}` | Submit custom Lab AFCE seed jobs & retrieve search results/metrics |
| `POST /api/v1/counterfactuals` | Run live Prism counterfactual account exclusions via `stratum-cli` |
| `POST /api/v1/cases/{case_id}/feedback` | Submit authenticated investigator decision (`approve` / `clear`) with atomic audit log |
| `GET /api/v1/cases`, `/cases/{id}`, `/cases/{id}/report`, `/cases/{id}/audit-events` | Paginated case queue, structured dossier reports, and audit trails |
| `GET /api/v1/snapshots`, `/rings`, `/rings/{id}/roles`, `/timeline`, `/emergence` | Snapshot, Leiden ring, Spectra role, and Chronos lineage/emergence queries |
| `GET /api/v1/risk-scores`, `/evidence`, `/allocations`, `/network-links`, `/operations`, `/fingerprints` | Evidence provenance, attributed allocations, Nexus ops, and Genome fingerprints |
| `GET /api/v1/accounts`, `/accounts/{id}`, `/accounts/{id}/counterparties`, `/transactions`, `/activity/totals`, `/telemetry` | Paginated ledger exploration, account intelligence, and live API latency telemetry |

---

## Quick Start (Local Development)

### Prerequisites

- **Rust & Cargo** (stable toolchain)
- **Python ≥ 3.11** (with `pip` / virtual environment)
- **Node.js ≥ 18** & **pnpm**

### 1. Build the Native Rust CLI (`stratum-cli`)

```bash
cargo build --release --manifest-path crates/Cargo.toml -p stratum-cli
```

*(Optional Python wheel for PyO3 native bindings:)*
```bash
python -m pip install "./crates/stratum-python" "jsonschema>=4.20,<5"
```

### 2. Install Python Dependencies & Train/Seed Local Artifacts

Model weights and runtime SQLite databases live outside Git (under `$LOCALAPPDATA/STRATUM` on Windows or `~/STRATUM` on Unix).

```bash
# Install pipeline dependencies (LightGBM, GraphSAGE, Leiden, Intelligence, Data)
python -m pip install -r packages/ml/requirements-lightgbm.txt \
                      -r packages/ml/requirements-graphsage.txt \
                      -r packages/ml/requirements-leiden.txt \
                      -r packages/intelligence/requirements.txt

# Train the offline synthetic GraphSAGE checkpoint (sim-live-demo-graphsage-v1.pt)
python scripts/train_synthetic_graphsage.py
```

<details>
<summary>Optional: Build an AMLSim SQLite demo database (<code>scripts/build_amlsim_demo_db.py</code>)</summary>

```bash
python scripts/build_amlsim_demo_db.py --force
```

Generates a local SQLite database strictly from real pipeline outputs without altering synthetic fixtures or fabricating missing evidence.

</details>

### 3. Start the Backend API & Background Worker

In PowerShell (from repository root):

```powershell
$env:PYTHONPATH = "apps/api/src;apps/worker/src;packages/data/src;packages/intelligence/src;packages/ml/src;packages/simulation/src"
python -m stratum_api.dev_server --host 127.0.0.1 --port 8000 --db stratum-dev.db --seed synthetic --enable-worker
```

- `--seed synthetic` populates idempotent `SYN-*` test records.
- `--enable-worker` starts `BackgroundJobWorker` in-process to drain `/api/v1/runs`, `/api/v1/simulations`, and `/api/v1/analysis/afce` jobs.

### 4. Start the Web Workstation (`apps/web`)

```bash
cd apps/web
pnpm install
```

Copy [`apps/web/.env.example`](apps/web/.env.example) to `apps/web/.env.local` for **Live API** mode:

```dotenv
STRATUM_API_URL=http://127.0.0.1:8000
STRATUM_TEST_REVIEWER_ID=reviewer-local-1
```

Then run the workstation:

```bash
# Standard dev server (http://localhost:5173) — switch between Fixture and Live API in the top bar
pnpm dev

# Optional: 250-account synthetic-clusters fixture preset
pnpm dev --mode synthetic-clusters --port 5174
```

---

## Testing & Verification

Run validation suites per module from the repository root:

```bash
# Rust Workspace (all 9 crates + formatting)
cargo test --manifest-path crates/Cargo.toml --workspace
cargo fmt --manifest-path crates/Cargo.toml --all -- --check

# Web Workstation (Typecheck, Vitest unit tests, production build, Playwright E2E)
pnpm --dir apps/web typecheck
pnpm --dir apps/web test
pnpm --dir apps/web build
pnpm --dir apps/web test:e2e

# Python Suites (set PYTHONPATH as appropriate for the modules under test)
pytest apps/api/tests apps/worker/tests packages/intelligence/tests packages/simulation/tests
python -m unittest discover -s packages/data/tests -v
python -m unittest discover -s packages/ml/tests -v
python -m unittest discover -s packages/reference/tests -v
```

For full cross-stack synthetic verification (native `stratum-cli`, PyO3 wheel, Spectra, Aegis, Chronos, PELT, Nexus, and L7 alert rendering), see [`crates/README.md`](crates/README.md#m9-native-demo-and-offline-fallback) and [`packages/ml/README.md`](packages/ml/README.md#phase-1-synthetic-validation).

---

## Governance, Security & Contributing

- **Module Ownership & PR Rules:** See [`docs/development/module-boundaries.md`](docs/development/module-boundaries.md) and [`CONTRIBUTING.md`](CONTRIBUTING.md). Keep one task per branch, preserve shared schemas under [`contracts/schemas/v1/`](contracts/schemas/v1), and propose contract changes before altering consumers.
- **Security & Data Policy:** Never commit raw transaction records, PII, access tokens, trained model weights (`.pt`/`.pkl`), or run outputs (`.db`). Follow [`SECURITY.md`](SECURITY.md).
- **Change History:** See [`CHANGELOG.md`](CHANGELOG.md).
