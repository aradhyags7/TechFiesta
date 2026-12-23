# Browser performance

These numbers describe the browser UI on one laptop, with synthetic data only. They say nothing about the backend, the engine or the models.

## Demo path and both viewports (23 December 2026)

Measured with `pnpm perf --what=overview,demo --viewports=1440x900,1920x1080 --runs=3` on commit `0892063`: production build, from a clean checkout, 3 runs per viewport, each run in a fresh browser context.

> **The machine was short of memory throughout:** 0.6–0.9 GB of 7.6 GB free, sampled before and after every run (the 22 December runs started with 1.6 GB free). Other apps were open. Read these numbers as from a loaded machine.

The screen is 1920x1080 at 125% scaling (1536x864 CSS pixels), so Playwright emulated both viewports in a larger window, at device scale factor 1. Same laptop, Chrome and GPU as in [Setup](#setup).

### The demo path

Each step of [DEMO.md](DEMO.md) on the default synthetic fixture, timed from the action until the view shows what the step waits for. "Drawn" means the graph or chart reports that it has drawn. The seek step stops when the view shows S2 and 10:40. Times include the test driver's own round trips. Median of 3 runs, with the range:

| DEMO.md step | 1440x900 (ms) | 1920x1080 (ms) | Long tasks in 3 runs, 1440x900 / 1920x1080 (longest) |
|---|---|---|---|
| Before step 1: first load, Command Center drawn | 1,652 (1,229–2,630) | 1,516 (1,486–1,518) | 16 (739 ms) / 19 (264 ms) |
| 1 Lab view shown | 155 (131–156) | 243 (225–253) | 0 / 0 |
| 1 Lab, seed 7 result shown | 257 (199–266) | 274 (268–303) | 0 / 0 |
| 2 Replay at 8× to the end, paced by the replay speed | 1,939 (1,936–1,949) | 1,956 (1,956–2,003) | 0 / 0 |
| 3 Command Center view shown | 334 (302–351) | 533 (481–592) | 5 (93 ms) / 9 (143 ms) |
| 3 Open CASE-001, Network Explorer graph drawn | 1,035 (1,013–1,279) | 1,278 (1,170–1,382) | 6 (251 ms) / 8 (264 ms) |
| 4 AFCE flow diagram drawn | 919 (908–919) | 1,452 (968–1,477) | 0 / 0 |
| 4 AFCE allocation AL-005 selected | 102 (71–123) | 159 (108–161) | 0 / 1 (50 ms) |
| 5 Spectra graph drawn | 477 (316–478) | 641 (520–646) | 3 (60 ms) / 4 (83 ms) |
| 6 Aegis graph drawn | 343 (309–434) | 443 (423–1,039) | 3 (87 ms) / 3 (85 ms) |
| 7 Chronos graph at S3 drawn | 418 (355–500) | 566 (512–949) | 0 / 1 (95 ms) |
| 7 Chronos seek back to S2 shown | 295 (280–317) | 443 (387–536) | 0 / 5 (94 ms) |
| 8 Prism baseline SYN-R-002 drawn | 199 (173–255) | 160 (109–346) | 0 / 0 |
| 9 Move the replay to S3, baseline R-001 drawn | 159 (141–217) | 219 (180–363) | 0 / 2 (71 ms) |
| 10 Prism hypothetical scenario drawn | 1,046 (1,038–1,160) | 1,038 (1,005–1,072) | 2 (67 ms) / 1 (121 ms) |
| 11 Genome chart drawn | 316 (309–320) | 331 (294–459) | 0 / 1 (56 ms) |
| 12 Nexus ring network drawn | 921 (920–954) | 967 (931–1,072) | 5 (166 ms) / 3 (151 ms) |
| 13 Report view shown | 324 (269–337) | 343 (280–416) | 0 / 1 (51 ms) |
| **All steps** | **10.9 s (10.6–11.9 s)** | **12.5 s (12.2–13.8 s)** | |

- The slow steps are the first load (up to 2.6 s, in the first run at 1440x900), opening the case (1.0–1.4 s), the AFCE flow diagram (0.9–1.5 s), Prism's hypothetical scenario (1.0–1.2 s) and Nexus (0.9–1.1 s). Every other step's median is under 0.7 s.
- Most steps took longer at 1920x1080 than at 1440x900.
- The replay's 1.9–2.0 s is set by the 8× speed, not by drawing.

### Command Center at both viewports

The same measurement as on 22 December, generated synthetic networks, 4 seconds per phase, median of 3 runs:

| Accounts | Viewport | Phase | FPS | 95th percentile frame | Worst frame in any run | Long tasks (all runs) |
|---|---|---|---|---|---|---|
| 1,000 | 1440x900 | Idle | 60.1 | 16.8 ms | 17 ms | 0 |
| 1,000 | 1440x900 | Pan and zoom | 60.1 | 16.9 ms | 17 ms | 0 |
| 1,000 | 1440x900 | Replay | 60.1 | 16.8 ms | 17 ms | 0 |
| 1,000 | 1920x1080 | Idle | 60.1 | 16.9 ms | 18 ms | 0 |
| 1,000 | 1920x1080 | Pan and zoom | 60.1 | 16.9 ms | 18 ms | 0 |
| 1,000 | 1920x1080 | Replay | 60.1 | 16.9 ms | 18 ms | 0 |
| 5,000 | 1440x900 | Idle | 60.1 | 16.9 ms | 17 ms | 0 |
| 5,000 | 1440x900 | Pan and zoom | 60.1 | 16.9 ms | 18 ms | 0 |
| 5,000 | 1440x900 | Replay | 56.1 | 33.1 ms | 67 ms | 1 (51 ms) |
| 5,000 | 1920x1080 | Idle | 60.1 | 16.9 ms | 18 ms | 0 |
| 5,000 | 1920x1080 | Pan and zoom | 60.1 | 16.8 ms | 19 ms | 0 |
| 5,000 | 1920x1080 | Replay | 54.6 | 33.3 ms | 50 ms | 1 (59 ms) |

| Accounts | Viewport | Time until the graph is drawn (median, range) | Longest startup task |
|---|---|---|---|
| 1,000 | 1440x900 | 2.7 s (2.7–3.4 s) | 409 ms |
| 1,000 | 1920x1080 | 2.7 s (2.2–2.8 s) | 167 ms |
| 5,000 | 1440x900 | 5.4 s (5.4–5.9 s) | 294 ms |
| 5,000 | 1920x1080 | 5.5 s (4.5–9.6 s) | 207 ms |

- Idle and pan and zoom held 60.1 FPS at both sizes and both viewports.
- **At 5,000 accounts the replay dropped below 60 FPS** (56.1 and 54.6, with 33 ms frames at the 95th percentile), where on 22 December it held 60.1. This pass had less free memory; the cause was not isolated.
- One 5,000-account load at 1920x1080 took 9.6 s; the other two took 4.5 and 5.5 s.
- Each replay phase applied 118–142 events, about 30 a second, as before.

## Command Center at 1440x900 (22 December 2026)

Measured with **generated synthetic networks** (`src/mocks/fixtures/syntheticNetwork.ts`).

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

## 3D candidate-ring view (23 December 2026)

Command Center, **3D** switch, spinning. The installed Edge, headless but with the laptop's Intel graphics through Direct3D 11 (checked from the WebGL renderer string), 125% scaling, 4 s counted after the view settled. Playwright's bundled headless shell draws without the graphics chip (17 fps for a scratch copy at 250 accounts), so it was not used. One 8 GB laptop: Intel Core 3 100U, Intel Graphics, 7.6 GB usable.

| Fixture | Accounts | Window (canvas) | Frames per second | Draw time per frame | JS heap |
|---|---|---|---|---|---|
| Demo (`syntheticDemo.ts`) | 16 | 1440x900 (498x450) | 60, 59.8 | 0.53–0.57 ms | 56 MB |
| `VITE_FIXTURE=synthetic-clusters` | 250 | 1440x900 (498x450) | 60, 60 | 2.0–2.1 ms | 55–57 MB |
| `VITE_FIXTURE=synthetic-1000` | 1,000 | 1440x900 (498x450) | 60, 60 | 4.5–4.9 ms | 52–62 MB |
| `VITE_FIXTURE=synthetic-1000` | 1,000 | 1920x1080 (978x641) | 55.5, 46 | 6.2–6.4 ms | 47–54 MB |

Two runs each. At 1920x1080 the 95th-percentile frame stayed at 18.3 ms in both runs, so the lower mean comes from a few long frames. The heap is the whole page; the view's own data is small (a scratch copy used 2–10 MB at 250 to 8,000 accounts).

- **Limit: 1,000 accounts** (`src/visualization/graph/ring3d/limits.ts`). Above it the 3D button is disabled and says why; 2D (WebGL) handles large graphs.
- **One stroke per link.** The first version drew all links as one path. With the 1,000 generated accounts, whose links cross the whole picture, that ran at 13–14 fps while its JavaScript took only 2–3 ms; the graphics side was the cost. A scratch test of 2,000 long links: one path 19 fps, paths of 100 links 15 fps, one stroke per link 60 fps. The view now strokes each link on its own.
- 60 fps is the display's ceiling, so the headroom at 60 is unknown. Headless runs leave out the cost of putting the page on a real screen.
- Reproduce: start a server with one of the fixtures above (for example `pnpm dev --mode synthetic-clusters --port 5174 --strictPort`), open the Command Center, press **3D**. The canvas's `data-draw-ms` attribute holds the mean draw time of the last 60 frames.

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
pnpm perf --runs=5                 # the 22 December runs
pnpm perf --sizes=1000 --runs=1    # quick check
pnpm perf --what=overview,demo --viewports=1440x900,1920x1080 --runs=3   # the 23 December runs, about 6 minutes
```

It opens a real Chrome window. Close other apps, and leave the mouse and keyboard alone until it finishes.

To browse a generated network yourself, start the dev server with `VITE_FIXTURE=synthetic-5000`. The top bar then names it as a generated synthetic fixture.
