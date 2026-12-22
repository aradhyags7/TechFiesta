# Command Center performance

Measured on 22 December 2026 with **generated synthetic networks** (`src/mocks/fixtures/syntheticNetwork.ts`). These numbers describe the browser UI on one laptop. They say nothing about the backend, the engine or the models.

## Result

The overview averaged the display's 60 Hz limit at both sizes, with at most an occasional missed frame (33 ms) and no long tasks once the graph had loaded. Loading is the slow part: about 3 seconds for 1,000 accounts and 5 seconds for 5,000.

Median of 5 runs per size, 4 seconds per phase:

| Accounts | Transactions loaded | Phase | FPS | 95th percentile frame | Worst frame in any run | Long tasks (all runs) |
|---|---|---|---|---|---|---|
| 1,000 | 2,000 | Idle | 60.1 | 17.0 ms | 18 ms | 0 |
| 1,000 | 2,000 | Pan and zoom | 60.1 | 16.9 ms | 33 ms | 0 |
| 1,000 | about 1,640 | Replay | 60.1 | 17.0 ms | 18 ms | 0 |
| 5,000 | 10,000 | Idle | 60.1 | 17.0 ms | 20 ms | 0 |
| 5,000 | 10,000 | Pan and zoom | 60.1 | 16.9 ms | 18 ms | 0 |
| 5,000 | about 7,635 | Replay | 60.1 | 17.0 ms | 33 ms | 0 |

| Accounts | Time until the graph is drawn (median, range) | Longest startup task |
|---|---|---|
| 1,000 | 2.6 s (2.6–2.8 s) | 277 ms |
| 5,000 | 5.3 s (4.7–6.1 s) | 321 ms |

A long task is one that blocks the main thread for more than 50 ms.

## What to know before quoting these

- **60 FPS is the ceiling here.** The display refreshes at 60 Hz, so these runs cannot show how much headroom is left.
- **The first load ever is slower.** The first trial at 1,000 accounts took 9.7 s, with startup tasks of 1.0 s and 1.4 s. A CPU profile of a later load found about 0.9 s in the browser compiling cosmos.gl's shaders, which are cached afterwards. Open the Command Center once before a demo.
- **Replay speed was modest.** About 30 events per second, which is the fixture driver's maximum. Bursts of hundreds of events per second are not tested.
- **One earlier replay did not run.** In a first set of 3 runs per size, one replay at 1,000 accounts applied 0 events. It did not happen again in 8 targeted attempts, in another 10 runs, or in the 10 runs above, and the cause is unknown. That set is not in the tables. The app now logs a `[replay]` warning when play delivers nothing for 3 seconds. `pnpm perf` marks such a run `valid: false`, prints that log and exits with code 1.

## Setup

| | |
|---|---|
| CPU | Intel Core 3 100U |
| GPU | Intel integrated graphics, through ANGLE and Direct3D 11 |
| RAM | 7.6 GB, 1.6 GB free at the start |
| OS | Windows 11 Home |
| Browser | Chrome 159.0.8154.112, visible window, 1440x900 |
| Build | Production build, served locally |

Replay starts from a point where every account already has a transfer, so the whole graph is on screen throughout.

## Case graph in the Network Explorer

A quick stress check, not a benchmark: **one run**, on the development build, in headless Chromium at 1920x1080. The transfers were generated and injected for the check, and are not in the app.

| Accounts drawn | Transfers drawn | Time until drawn | Main thread blocked by selecting an account | By switching the layout |
|---|---|---|---|---|
| 308 | 908 | 2.3 s | about 0.3 s | 0.2–0.3 s |

A case of this size is usable but not smooth: each selection, filter or layout change redraws the whole graph. Not tested: larger cases, and a replay on a case this large.

## AFCE flow diagram

Also a quick check, not a benchmark: **one run per size**, development build, headless Chromium at 1920x1080, after one page load to warm up the dev server. The transfers and allocations were generated and injected for the check, and are not in the app.

| Transfers drawn | Time until drawn | Longest main-thread task while loading | Selecting an allocation |
|---|---|---|---|
| 157 | 2.5 s | 120 ms | 161 ms |
| 400 | 4.3 s | 318 ms | 135 ms |

ELK runs in the layout worker, so the page stays responsive while it works. The longest tasks are React drawing the bands. Run in Node, the layout alone took about 0.3 s for 150 transfers and 2.4 s for 400.

The view draws at most 400 transfers. Above that it says so and shows only the allocation table. At 400 the diagram is complete but too dense to read without zooming in.

## Telemetry view

The Telemetry view (`src/hooks/useBrowserTelemetry.ts`) shows live measurements of the browser it runs in. It is a monitor, not a benchmark, and its numbers are not the ones above.

- Once a second while the view is open: frame rate from `requestAnimationFrame`, time spent in long tasks from `PerformanceObserver`, used JS heap from `performance.memory`, the replay display buffer's size and the replay events applied in the last second. The last 120 samples are kept.
- Long tasks and the JS heap are reported by Chromium-based browsers only. Elsewhere those panels say "Unavailable in this browser".
- Sampling stops when the view closes or the tab is hidden, and starts afresh when it shows again. The view only reads the replay store, and sends nothing anywhere.
- Opening the view adds a frame loop of its own, so it slightly changes what it measures.

## Run it again

```bash
cd apps/web
pnpm perf                          # 1,000 and 5,000 accounts, 3 runs each, about 2 minutes
pnpm perf --runs=5                 # the runs reported here
pnpm perf --sizes=1000 --runs=1    # quick check
```

It opens a real Chrome window. Close other apps, and leave the mouse and keyboard alone until it finishes.

To browse a generated network yourself, start the dev server with `VITE_FIXTURE=synthetic-5000`. The top bar then names it as a generated synthetic fixture.
