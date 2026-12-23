# Running the STRATUM workstation demo

The demo runs in **fixture mode**: every record on screen is synthetic, and no backend is needed. The browser test `tests/visual/smoke.spec.ts` clicks through the same steps as below, with every request to `/api` blocked, at 1440x900 and at 1920x1080.

## Before the demo

```bash
cd apps/web
pnpm install
pnpm dev            # http://localhost:5173
```

1. Open the URL that Vite prints. If port 5173 is busy, Vite picks another port, and 5173 may then be another project's app. The top bar must show **STRATUM** and **Synthetic fixture**, and Data source must be set to **Fixture**.
2. Open the **Command Center** once and wait for the graph. The first load of all is the slowest (see Performance under Known limitations).
3. Use a desktop window of at least 1440x900. Smaller sizes were not tested.
4. To check the whole path first: `pnpm exec playwright test tests/visual/smoke.spec.ts`. It starts its own server on port 5180, needs no backend, and fails on any console error except one known notice (see Known limitations).

The replay and the open case live in memory only. **A page reload loses them**: if you reload, run step 2 again.

## Click path

Views are opened from the left navigation. Do not reload between steps.

| # | Do this | You should see |
|---|---|---|
| 1 | **Stratum Lab.** Enter `scenario_id` = `SCN-layered-01`, `seed` = `8`, `event_count` = `17`, then **Request simulation**. | "Fixture demo: no backend job was started". The request steps end with "The fixture has no result for this configuration". |
| | Change `seed` to `7`, then **Request simulation** again. | "Synthetic result: scenario SCN-layered-01". The **Reveal ground truth (evaluation mode)** switch stays disabled, and no evaluation comparison appears. |
| 2 | **Replay.** In the bottom bar, set **Speed** to 8×, then **RUN LIVE DEMO**. Wait. | The bottom bar ends at `status: ended`, `as-of: 11:00:00 UTC`, `events: 17`. The last transfer is at 10:58; the clock then runs on to the last snapshot. |
| 3 | **Command Center**, then **Open in Network Explorer** on the first case. | The address ends in `/explorer?case_id=CASE-001`, the top bar says `case: CASE-001`, and the graph is ring SYN-C1. While the view loads it says "Loading view…"; switching views then keeps the case. |
| 4 | **AFCE Reconstruction.** Click row **AL-005** in the Allocations table. | Run `R-001`. The inspector shows AL-005 with ₹2,35,000.00 observed and ₹1,80,000.00 attributed, as two separate amounts. |
| 5 | **Spectra Roles.** Click **Table**. | The roles table lists an "Unknown" role. Account Y3's row says "— No role supplied". |
| 6 | **Aegis Bystanders.** | Account M: exposure ₹2,000.00, review required. The assessments say "Exposure is not involvement." |
| 7 | **Chronos.** Note account F and "run R-001" at snapshot S3. Then click timeline mark **S2** (seek back). | The generation (`gen:`) goes up by one, `as-of: 10:40:00 UTC`, account F is gone, the run is SYN-R-002, and transfer TX-0014 (10:44) is off the timeline. Under the second **Table** button, TX-0012 is listed and TX-0014 and TX-0015 are not. |
| 8 | **Prism** (still at S2). Tick account **M**, **Review request**, then **Submit scenario**. | Baseline run SYN-R-002. The result says "Unavailable" and "No counterfactual result for run SYN-R-002 excluding M". No hypothetical graph is drawn. |
| 9 | **Move the replay to S3 (11:00, run R-001).** In the bottom bar, click **S3 · 11:00:00 UTC**. | `as-of: 11:00:00 UTC`. Prism's baseline is now run R-001. |
| 10 | **Prism** at S3. Tick **M** again, **Review request**, then **Submit scenario**. | A second graph: "Hypothetical scenario SYN-CF-*n*, simulated run SYN-R-901", marked "Hypothetical · simulated · synthetic". The baseline graph does not change. |
| 11 | **Genome.** | The descriptor chart for `fixture-desc-0`, and "Feature names, units and scale: not supplied". |
| 12 | **Nexus.** Click **Ring SYN-C2**, then **Show table**. | "Ring network: 2 rings, 2 supplied links", ring SYN-C2's details, and the table of supplied ring links. |
| 13 | **Report.** | "Report view not mounted (awaiting Samruddhi, H-017)." The report check for CASE-001 is shown as a status. |

**Keyboard only:** the same path works with Tab, Shift+Tab, Enter, Space, End (in the Speed list) and typing. The first Tab stop is **Skip to main content**. Space plays and pauses the replay, except while a field or a control that uses Space has focus. `?` lists the shortcuts.

## What is synthetic

- **Every record in fixture mode.** Accounts (A–F, M, Y3 and others), rings SYN-C1 and SYN-C2, cases CASE-001 and CASE-002, runs R-001 and SYN-R-002, transfers, allocations, roles, bystander assessments, the timeline, fingerprints and ring links all come from `src/mocks/fixtures/syntheticDemo.ts`. They follow the v1 contract shapes. None came from the engine, the models, the backend or a real bank, and no record describes a real person.
- **Stratum Lab** starts no backend job. The seed 7 result is a fixture record; seed 8 has none, and the page says so.
- **The replay** plays 17 synthetic transfers from a fixture driver, not a live stream.
- **Prism's result** (SYN-CF-*n*, simulated run SYN-R-901) is a hypothetical, simulated fixture result. The baseline run is never changed.
- **The report** for CASE-001 is a fixture whose summary says "SYNTHETIC fixture report, not produced by the report pipeline". The workstation checks it but does not render it (H-017).
- **Ground truth** is withheld from every detection view. Only the Lab's evaluation mode could show it, and its switch stays disabled in this demo.
- **Performance numbers** in `PERFORMANCE.md` were measured on generated synthetic networks.

## If a renderer fails

Each view has a way to keep going without its graph or chart:

| View | Renderer | If it fails | Keep going with |
|---|---|---|---|
| Command Center | cosmos.gl (WebGL2) | An SVG graph with the badge "Simplified view: WebGL2 unavailable". Very large graphs show a note instead. | **List** |
| Network Explorer, Spectra, Aegis, Chronos, Prism | AntV G6 (canvas) | An SVG graph with the badge "Simplified view: parallel transfers overlap, use the table". Accounts can still be selected, also from the keyboard. | **Table** (Explorer, Spectra), the second **Table** in Chronos, **Show tables** in Prism, the assessment list in Aegis |
| AFCE Reconstruction | D3, with ELK in a worker | "The flow could not be laid out". Above 400 transfers the diagram is not drawn. | The Allocations table, always shown below |
| Genome | D3 (SVG) | | **Show as table** |
| Nexus | cosmos.gl (WebGL2) | An SVG graph with the badge "Simplified view: WebGL2 unavailable" | **Show table** |
| Live Intelligence, Benchmarks, Telemetry (not on the path) | ECharts | | **Show as table** |

The browser tests check the case-graph fallback only (Network Explorer, with canvas drawing turned off). The other fallbacks are in the code but were not exercised in this pass.

**If a whole view breaks**, the page shows an error instead of the workstation. There is no error screen of our own yet. Reload the page, run step 2 again, and go on from the step that failed.

**If someone switched to Live API**, set Data source back to **Fixture**. The switch clears the open case and the replay, so start again at step 2.

## Known limitations

### Live mode is not demo-ready

Live API mode works only as far as the backend on `origin/backend` (f315b10) allows. HANDOFFS H-018 (Shrikar) lists what stops it:

- `GET /snapshots` lacks the required `schema_version` and `graph_id`. Snapshots are therefore Unavailable, and so are the replay cursor, the times of runs, and everything that needs a run: attributed amounts, search metrics, bystanders and Prism's baseline. **Try again** asks once more.
- Roles lack `schema_version`. The AFCE route returns a wrapper instead of `engine/afce-result`, and its metrics and bystander assessments lack required fields. Error bodies lack `request_id`.
- `GET /transactions` and `GET /cases/{case_id}/explanations` always return empty lists, and `GET /rings/{ring_id}/emergence` always returns 404. The workstation treats all three as not served.
- `GET /rings/{ring_id}/timeline` returns one record per snapshot and run, and the workstation shows Unavailable rather than pick one.
- No route lists event generations or seeks. The generation comes from `.env.local`, on the dev server only.
- Not served at all: fingerprints, flow allocations, the report, counterfactuals and simulations.
- The repository has no entry point to run the API locally, and its authentication is a test-only header (H-018 §6–7).

Each gap shows "Unavailable" with its reason. Live mode never falls back to fixture data.

### Waiting on other owners

- **Report view (H-017, Samruddhi):** not mounted. The route only checks the report.
- Lab job status and the release of ground truth (H-013); Prism's route, scenario IDs and deltas (H-012); Genome's feature names (H-014); emergence timing (H-011); the values for reviewer decisions (H-005, H-010).

### Performance

Measured on one laptop, see `PERFORMANCE.md`:

- The first load of the Command Center ever took 9.7 s at 1,000 accounts; later loads took about 2.6 s. Open it once before the demo.
- 60 FPS is the display's ceiling, so the headroom is unknown. Replay was tested at about 30 events per second, not in bursts.
- A Network Explorer case of 308 accounts is usable but not smooth. The AFCE diagram draws at most 400 transfers.
- The whole click path took 10.9 s at 1440x900 and 12.5 s at 1920x1080 (medians of 3 runs, 23 December 2026, with memory short). The slowest steps were the first load, opening the case, the AFCE diagram, Prism's hypothetical scenario and Nexus, at 0.9–2.6 s each.

### Accessibility: what was checked

Checked in this pass, and nothing more. This is not a full WCAG audit, and no claim of compliance is made.

- **Keyboard:** `tests/visual/a11y.spec.ts` runs the click path above with the keyboard only. At each control it presses, it checks that a focus mark is visible. The skip link is the first Tab stop and moves focus to the main view. G6's canvases are out of the tab order.
- **Names:** on the 11 views of the path, every visible control has an accessible name, no focusable element sits inside `aria-hidden`, and each graph, canvas and chart sits in a labelled group or image. This checks names in the page, not a real screen reader.
- **Contrast:** `tests/unit/contrast.test.ts` computes ratios from the theme colours: 4.5:1 for text on the three surfaces and on the tinted badges and buttons, and 3:1 for the focus ring, form field borders and graph marks. It does not check every element on screen.
- **Reduced motion:** with the system setting on, the money-movement particles are not drawn and no animation loops. The replay still plays, pauses, steps and seeks.
- **Replay status** sits in a polite live region. The region was checked, not how a screen reader reads it.

Not checked: a screen reader (NVDA, JAWS, VoiceOver), zoom to 200% and reflow, forced colours or high contrast, colour-blind simulation, touch, and browsers other than Chromium.

### Other

- The browser console may show "ResizeObserver loop completed with undelivered notifications." This comes from cosmos.gl and is harmless. The demo test ignores exactly this message and fails on any other.
- Desktop only. Tested in Chromium at 1440x900 and 1920x1080.
