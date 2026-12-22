# STRATUM workstation starter (apps/web)

Foundation for the investigator workstation described in the Frontend & Visualization development plan. It builds, type-checks and passes its tests. It runs fully offline on a **synthetic fixture** that follows `contracts/schemas/v1` exactly.

## Run it

```bash
cd apps/web
pnpm install
pnpm dev            # http://localhost:5173
pnpm typecheck
pnpm test           # Vitest unit tests
pnpm exec playwright install chromium && pnpm test:e2e   # browser tests, on their own server at :5180
```

Requires Node 22+ and pnpm 10+.

To present the demo, follow [DEMO.md](DEMO.md): the click path, what is synthetic, what to do if a renderer fails, and known limitations.

### Live API mode (optional)

Fixture mode is the default and needs no server. To try the backend on `origin/backend` (not on main yet):

1. Run the API on `127.0.0.1:8000` with synthetic data. The repository has no entrypoint yet (HANDOFFS H-018 §6).
2. Copy `apps/web/.env.example` to `apps/web/.env.local` (Git ignores it) and fill in:
   - `STRATUM_API_URL`: where the dev proxy sends `/api` (default `http://127.0.0.1:8000`).
   - `STRATUM_TEST_REVIEWER_ID`: the backend's test-only reviewer header, which the proxy adds. Leave it empty to see the API's 401.
   - `VITE_STRATUM_REPLAY_GENERATION`: the event generation to stream. Empty: the live stream shows Unavailable. Dev server only: `pnpm build` always leaves it out, so a built bundle never carries a local generation.
3. Run `pnpm dev`, then choose **Live API** under Data source in the top bar. Switching clears every cached record, the open case and the replay.

Live mode uses only the routes the backend implements (`src/api/httpSource.ts`). Anything else, or any answer missing a required schema field, shows "Unavailable" with the reason. It never falls back to fixture data.

Risk scores are asked for as of the replay time while a replay is loaded, and as of now only when none is. `/snapshots` is asked once per source: a failed or unusable answer is kept until **Try again**, a stream reconnect or a mode switch.

> `pnpm install` creates `apps/web/pnpm-lock.yaml`. Lockfiles are a **shared path** under `docs/development/module-boundaries.md`. Agree with the team before committing it.

## What is already working

| Area | File(s) | Status |
|---|---|---|
| Shell: left nav, top command bar, main canvas, inspector, bottom playback strip | `src/layouts/WorkstationLayout.tsx` | Working |
| Routing for all 15 views + report mount | `src/app/router.tsx`, `src/app/navigation.ts` | Working |
| Contract types for every v1 schema | `src/api/generated/contracts.ts` | Hand-mirrored from schemas |
| Data seam: fixture (default) or live API, switched in the top bar | `src/api/source.ts`, `mockSource.ts`, `httpSource.ts`, `client.ts`, `switchSource.ts` | Working; live routes as on `origin/backend` f315b10 (H-018) |
| Contract checks for live answers (extra fields dropped, missing ones named) | `src/api/liveChecks.ts`, `src/api/http.ts` | Working |
| TanStack Query hooks + mutations | `src/api/queries`, `src/api/mutations` | Working |
| One investigation state (Zustand) | `src/stores/investigation.ts` | Working |
| Replay with stale-generation guard and dedupe | `src/stores/playback.ts`, `src/visualization/simulation/fixtureReplay.ts` | Working (fixture driver); the clock runs on to the last snapshot |
| Live replay over SSE (fetch stream, Last-Event-ID resume, reconnecting, stale, stopped) | `src/api/sse.ts`, `src/visualization/simulation/liveReplay.ts` | Working against the backend's SSE route; generation from `.env.local` until a route lists them (H-018) |
| One seek order: pause, new generation, load snapshot, reset, resume | `src/hooks/useSeek.ts` | Working; snapshot route awaiting Shrikar (H-002) |
| Synthetic fixture (A→B→C/D→E→F, bystander M, ring SYN-C2, dangling EV-005) | `src/mocks/fixtures/syntheticDemo.ts` | Working |
| Renderer-neutral graph view model | `src/visualization/graph/viewModel.ts` | Working |
| SVG preview graph (also the no-WebGL fallback) | `src/visualization/graph/PreviewGraph.tsx` | Working |
| Risk / role / flow legend + encoding modes | `src/components/panels/Legend.tsx` | Working |
| Context inspector (account / transaction / evidence / case, observed vs attributed, missing refs) | `src/components/panels/ContextInspector.tsx` | Working |
| Virtualized transaction table | `src/components/tables/TransactionTable.tsx` | Working |
| Command Center (live graph + stream + case queue) | `src/features/command-center/View.tsx` | Working (cosmos.gl, PixiJS; SVG fallback) |
| Live Intelligence (activity charts) | `src/features/live-intelligence/View.tsx` | Working (ECharts) |
| Network Explorer (case graph, filters, neighbourhoods, path focus, evidence) | `src/features/network-explorer/View.tsx` | Working (AntV G6; SVG fallback) |
| Investigations (case queue, evidence, reviewer decision) | `src/features/investigations/View.tsx` | Working; decision values awaiting Shrikar (H-005) |
| AFCE reconstruction (time-expanded flow, run status, allocations) | `src/features/afce/View.tsx` | Working (D3, d3-sankey, ELK in a worker); no search replay until H-007 |
| Chronos (snapshot timeline, emergence marks, controls, graph per snapshot) | `src/features/chronos/View.tsx` | Working (D3 timeline, AntV G6); emergence timing awaiting Mayur (H-011) |
| Spectra (role overlay, counts per snapshot, selectable roles) | `src/features/spectra/View.tsx` | Working (AntV G6) |
| Aegis (exposure layer and panel, reviewer decision) | `src/features/aegis/View.tsx` | Working (AntV G6); bystander review values awaiting Shrikar (H-010) |
| Prism (baseline and hypothetical graphs, scenario review, results tied to their run) | `src/features/prism/View.tsx` | Working on synthetic results (AntV G6 ×2); route, scenario IDs and deltas awaiting Aradhya and Shrikar (H-012) |
| Stratum Lab (checked configuration, fixture-demo lifecycle, replay controls, evaluation mode) | `src/features/laboratory/View.tsx` | Working as a fixture demo; job status and ground-truth release awaiting Mayur and Shrikar (H-013) |
| Genome (supplied fingerprint vectors on aligned bars, similarity leads) | `src/features/genome/View.tsx` | Working (D3); feature names and scales awaiting Mayur (H-014) |
| Nexus (ring meta-graph, solid and dashed supplied links, link evidence) | `src/features/nexus/View.tsx` | Working (cosmos.gl; SVG fallback); link timing and operations awaiting Mayur (H-014) |
| Benchmarks (supplied AFCE search metrics per run) | `src/features/benchmarks/View.tsx` | Working (ECharts); ML results and run context awaiting Harsh and Aradhya (H-016) |
| Telemetry (measured browser frame rate, long tasks, heap, replay buffer) | `src/features/telemetry/View.tsx`, `src/hooks/useBrowserTelemetry.ts` | Working (ECharts); engine stream telemetry awaiting Shrikar (H-015) |
| Report route (fetches and checks the active case's report) | `src/app/ReportMount.tsx` | Checks the report; the view itself awaiting Samruddhi (H-017) |
| Every other view | `src/features/*/View.tsx` | Placeholder listing purpose, renderer, contracts and gaps |
| Design tokens | `src/styles/globals.css`, `src/styles/tokens.ts` | Working |
| Tests | `tests/unit/`, `tests/visual/` | Run `pnpm test` and `pnpm test:e2e` |

## Rules baked into the code

- Views never import fixtures. They call hooks in `src/api/queries`, which go through the active `DataSource`.
- No authoritative risk, attribution, roles or groupings are computed in the UI. Missing values render as "Unavailable", never 0.
- Observed amount and attributed amount stay as separate fields (`observedMinor`, `allocatedMinor`).
- Money stays in integer minor units until `formatMinor()` at display time.
- Every seek or reset bumps `generation`. Events from an older generation are dropped.
- `src/features/reports/` belongs to the reports owner. The workstation mounts it from `src/app/ReportMount.tsx` only.

## Not done yet (next milestones)

Live mode still lacks what H-018 lists: snapshots in contract form (and with them run times), transactions, explanations, emergence, fingerprints, flow allocations, the report, counterfactual and simulation routes, a generation list and seeking. Each shows "Unavailable" until the backend serves it.
