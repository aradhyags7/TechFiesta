# Live Worker-Driven AMLSim Simulation & Ingestion Plan (Solution 2)

## 1. Objective

Enable the **Run Live Demo** / **Run Live Test** action in STRATUM to trigger a **fresh, worker-driven AMLSim simulation (or dynamic transaction slice)**, run the ML + AFCE pipeline, persist a new `snapshot_id` + `case_id` + `run_id` into SQLite, and stream live progress to the React workstation over SSE—so each live test produces a genuinely new transaction network rather than re-querying the static `amlsim-24k-2017-02-11` snapshot.

---

## 2. Current State vs. Target Architecture

| Layer | Current Static Demo (`amlsim-demo.db`) | Target Live Worker Architecture |
|---|---|---|
| **API Server** | `stratum_api.dev_server --db amlsim-demo.db` (`worker=disabled`) | API server with job queue / worker launcher enabled (`POST /api/v1/runs`) |
| **Data Source** | Pre-built frozen `amlsim-24k` (1,173,410 transactions) | Per-run generated or sliced AMLSim batch with unique `snapshot_id` & `run_id` |
| **ML + AFCE** | Executed offline via `scripts/build_amlsim_demo_db.py` | Executed asynchronously by `apps/worker` (`stratum_worker`) per job |
| **Frontend** | Queries static `CASE-amlsim-24k-2017-02-11` | Triggers `POST /api/v1/runs`, subscribes to SSE `/api/v1/events`, switches to new `case_id` |

---

## 3. Detailed Implementation Steps

### Step 1 — Worker Job Endpoint (`apps/api`)
1. Add or enable `POST /api/v1/runs` in `apps/api/src/stratum_api/routes/v1/`:
   - Accept `{ dataset_id, seed?: number, window_hours?: number }` (generating a fresh unused `seed` or timestamp-based `snapshot_id` if omitted).
   - Validate authenticated reviewer context (`X-Stratum-Reviewer-Id` or auth token).
   - Create a `runs` row with `status = "queued"` and return `202 Accepted` with `{ run_id, snapshot_id, case_id }`.
2. Enqueue the job to the background worker process (or in-process `ThreadPoolExecutor` / subprocess for local dev).

### Step 2 — Worker Pipeline Execution (`apps/worker`)
1. **Simulation / Data Generation:**
   - Invoke the AMLSim generator (or deterministic sub-window sampler for fast <10s demos) with the new `seed` to produce canonical transactions and accounts.
   - Never read AMLSim truth/label files during inference.
2. **ML Inference (`packages/ml`):**
   - Run LightGBM + GraphSAGE (`exp2-pw161_8-ep80-fg0.pt`) on the new snapshot's frozen point-in-time features.
   - Generate `RiskScore`, `Embedding`, and Leiden `CandidateRing` records.
3. **AFCE Execution (`crates/`):**
   - Pass top seeded candidates via `candidates_to_afce_inputs` to the Rust AFCE CLI with the 2-day temporal window.
   - Collect `AfceResult`, `FlowAllocation`, `Evidence`, `AccountRole`, and `BystanderAssessment` records.
4. **Durable Persistence:**
   - Write all records atomically into SQLite (using `INSERT OR IGNORE` for idempotent `candidate_rings` and proper `snapshot_id` / `run_id` / `case_id` foreign keys).
   - Update `runs.status = "completed"`.

### Step 3 — Live SSE Event Streaming (`apps/api` → `apps/web`)
1. Emit SSE events on `GET /api/v1/events` as each stage completes:
   - `run.started`
   - `transactions.ingested`
   - `ml.scored`
   - `afce.completed` (with `case_id`, `snapshot_id`, `run_id`, and `generation`)
2. In `apps/web/src/api/httpSource.ts` and the SSE client:
   - Listen for `afce.completed`, invalidate TanStack Query caches (`snapshots`, `cases`, `transactions`, `rings`, `evidence`), and navigate/select the newly created `case_id`.

### Step 4 — Frontend "Run Live Demo" Wiring (`apps/web`)
1. Wire the **RUN LIVE DEMO** button to `POST /api/v1/runs`.
2. Display live stage progress in the status bar (`queued` → `scoring` → `afce` → `completed`).
3. Automatically load the new `case_id` and `snapshot_id` into Command Center, Network Explorer, and Investigations.

---

## 4. Verification & Acceptance Criteria
- Clicking **RUN LIVE DEMO** creates a new `run_id`, `snapshot_id`, and `case_id` in SQLite.
- Command Center's **Live network** graph renders the newly generated transactions (distinct from previous runs).
- **Network Explorer**, **Chronos**, and **Investigations** resolve all ring accounts and evidence transfers for the new `case_id`.
- Existing static `amlsim-demo.db` data and backups remain intact and queryable.
