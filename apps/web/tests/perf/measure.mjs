/**
 * Browser performance on a production build, installed Chrome, visible window (headless
 * Chromium may draw without the GPU).
 *
 *   pnpm perf                                            # Command Center, 1000 and 5000 accounts, 3 runs, 1440x900
 *   pnpm perf --runs=1 --sizes=1000                      # quick check
 *   pnpm perf --viewports=1440x900,1920x1080             # each size at each viewport
 *   pnpm perf --what=demo --viewports=1440x900,1920x1080 # the DEMO.md click path on the default fixture
 *   pnpm perf --what=overview,demo                       # both
 *
 * overview: the Command Center on generated synthetic networks (idle, pan and zoom, replay).
 * demo: each step of docs/DEMO.md, timed from the action until the view shows what the step
 *   waits for, with the long tasks in that time. Each run starts in a fresh browser context.
 *
 * Leave the mouse and keyboard alone while it runs: the window is real and reacts to both.
 * A replay marked `valid: false` delivered nothing, and a demo run marked `valid: false`
 * did not reach a step: ignore their numbers. The script then exits with code 1.
 * Free memory is sampled before and after every run (`freeGB`).
 *
 * Prints JSON. Copy real numbers, with the machine details, into docs/PERFORMANCE.md.
 */
import { execFileSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { chromium } from "@playwright/test";
import { build, preview } from "vite";

/** The Command Center's default view, drawn: 3D up to 1,000 accounts, 2D above. */
const VIEW_READY = '[data-testid="ring-3d"][data-ready="true"], [data-testid="cosmos-overview"][data-ready="true"]';

const arg = (name, fallback) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=")[1] ?? fallback;
const sizes = arg("sizes", "1000,5000").split(",").map(Number);
const runs = Number(arg("runs", "3"));
const what = new Set(arg("what", "overview").split(","));
const viewports = arg("viewports", "1440x900").split(",").map((v) => {
  const [width, height] = v.split("x").map(Number);
  if (!width || !height) throw new Error(`--viewports: "${v}" is not WIDTHxHEIGHT`);
  return { width, height, key: `${width}x${height}` };
});
const PORT = 4179;
const PHASE_MS = 4000;
const gb = (bytes) => +(bytes / 2 ** 30).toFixed(2);

/** Runs in the page: collects frame gaps and long tasks for `ms`. */
const record = (page, ms) =>
  page.evaluate(
    (ms) =>
      new Promise((resolve) => {
        const gaps = [];
        const tasks = [];
        const observer = new PerformanceObserver((list) => list.getEntries().forEach((e) => tasks.push(e.duration)));
        observer.observe({ type: "longtask" });
        const start = performance.now();
        let last = start;
        requestAnimationFrame(function frame(now) {
          gaps.push(now - last);
          last = now;
          if (now - start < ms) return requestAnimationFrame(frame);
          observer.disconnect();
          gaps.shift();
          gaps.sort((a, b) => a - b);
          const at = (q) => gaps[Math.min(gaps.length - 1, Math.floor(gaps.length * q))];
          resolve({
            fps: Math.round((gaps.length / gaps.reduce((s, g) => s + g, 0)) * 10000) / 10,
            p95FrameMs: Math.round(at(0.95) * 10) / 10,
            worstFrameMs: Math.round(gaps.at(-1)),
            longTasks: tasks.length,
            longTaskMs: Math.round(tasks.reduce((s, d) => s + d, 0)),
            longestTaskMs: Math.round(Math.max(0, ...tasks)),
          });
        });
      }),
    ms,
  );

async function measureOverview(browser, viewport) {
  const freeGB = [gb(os.freemem())];
  const page = await browser.newPage({ viewport: { width: viewport.width, height: viewport.height } });
  await page.bringToFront();
  const log = [];
  page.on("console", (m) => m.text().startsWith("[replay]") && log.push(`${Date.now() - t0} ms ${m.text()}`));
  await page.addInitScript(() => {
    window.__startup = [];
    new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__startup.push(e.duration))).observe({ type: "longtask", buffered: true });
  });
  const t0 = Date.now();
  await page.goto(`http://localhost:${PORT}/`);
  // The Command Center opens in 3D up to 1,000 accounts and in 2D above that; readyMs is its default view.
  await page.locator(VIEW_READY).waitFor({ timeout: 60_000 });
  const readyMs = Date.now() - t0;
  // The phases below measure the 2D overview in its Risk colouring, as before 3D became the default.
  await page.getByRole("button", { name: "2D", exact: true }).click();
  await page.locator('[data-testid="cosmos-overview"][data-ready="true"]').waitFor({ timeout: 60_000 });
  await page.getByRole("radiogroup", { name: "Encoding mode" }).getByRole("radio", { name: "Risk" }).click();
  const counts = await page.getByText(/accounts · .* tx \(loaded\)/).textContent();
  const startup = await page.evaluate(() => window.__startup.map(Math.round));
  await page.waitForTimeout(1500);

  const idle = await record(page, PHASE_MS);

  const box = await page.getByTestId("cosmos-overview").boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  const panning = record(page, PHASE_MS);
  await page.mouse.move(cx, cy);
  const end = Date.now() + PHASE_MS;
  for (let i = 0; Date.now() < end; i++) {
    if (i % 60 === 0) await page.mouse.wheel(0, i % 120 === 0 ? -240 : 240);
    if (i % 60 === 5) await page.mouse.down();
    await page.mouse.move(cx + 120 * Math.sin(i / 8), cy + 80 * Math.cos(i / 8));
    if (i % 60 === 55) await page.mouse.up();
    await page.waitForTimeout(16);
  }
  await page.mouse.up();
  const pan = await panning;

  await page.getByLabel("Speed").selectOption("8");
  // GEN-1 already includes every account, so the replay runs with the whole graph on screen.
  await page.getByRole("button", { name: /^GEN-1 / }).click();
  await page.waitForTimeout(1000);
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await page.waitForTimeout(500);
  const replay = await record(page, PHASE_MS);
  const events = Number((await page.getByText(/^events: /).textContent()).replace(/\D/g, ""));
  const status = (await page.getByText(/^status: /).textContent()).replace("status: ", "");
  const replayCounts = await page.getByText(/accounts · .* tx \(loaded\)/).textContent();
  const gpu = await page.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : "unknown";
  });
  const valid = events > 0 && status === "playing";
  if (!valid) {
    process.exitCode = 1;
    console.error(`Empty replay (status ${status}, ${events} events):\n  ${log.join("\n  ")}`);
  }
  await page.close();
  freeGB.push(gb(os.freemem()));
  return { counts, readyMs, startupLongTasksMs: startup, idle, pan, replay: { ...replay, eventsApplied: events, counts: replayCounts, status, valid, ...(valid ? {} : { log }) }, gpu, freeGB };
}

/** The docs/DEMO.md click path on the default fixture, step by step. */
async function measureDemo(browser, viewport) {
  const freeGB = [gb(os.freemem())];
  const page = await browser.newPage({ viewport: { width: viewport.width, height: viewport.height } });
  await page.bringToFront();
  await page.addInitScript(() => {
    window.__tasks = [];
    new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__tasks.push(e.duration))).observe({ type: "longtask", buffered: true });
  });
  const nav = (name) => page.getByRole("navigation", { name: "Workstation views" }).getByRole("link", { name });
  const footer = page.getByRole("contentinfo", { name: "Playback controls" });
  const inspector = page.getByRole("complementary", { name: "Context inspector" });
  const shown = (locator, timeout = 60_000) => locator.first().waitFor({ state: "visible", timeout });
  const graphDrawn = () => page.locator('[data-testid="case-graph"][data-ready="true"]').first().waitFor({ timeout: 60_000 });
  const steps = [];
  /** Times `act` plus `ready`; long tasks are those that started in that time. */
  const step = async (name, act, ready) => {
    await page.evaluate(() => window.__tasks && (window.__tasks.length = 0)).catch(() => {});
    const t = performance.now();
    await act();
    await ready();
    const ms = Math.round(performance.now() - t);
    const tasks = await page.evaluate(() => window.__tasks.splice(0));
    steps.push({ step: name, ms, longTasks: tasks.length, longestTaskMs: Math.round(Math.max(0, ...tasks)) });
  };

  let valid = true;
  try {
    await step("1 First load: Command Center drawn", () => page.goto(`http://localhost:${PORT}/`), () =>
      page.locator(VIEW_READY).waitFor({ timeout: 60_000 }));
    await step("2 Lab: view shown", () => nav(/Stratum Lab/).click(), () => shown(page.getByRole("form", { name: "Simulation configuration" })));
    const form = page.getByRole("form", { name: "Simulation configuration" });
    await form.getByLabel("scenario_id").fill("SCN-layered-01");
    await form.getByLabel(/^seed/).fill("7");
    await form.getByLabel(/^event_count/).fill("17");
    await step("2 Lab: seed 7 result shown", () => form.getByRole("button", { name: "Request simulation" }).click(), () =>
      shown(page.getByRole("list", { name: "Request steps" }).getByText(/Synthetic result/)));
    await page.getByLabel("Speed").selectOption("8");
    await step("3 Replay at 8x to the end (paced by the replay speed)", () => page.getByRole("button", { name: "Play replay" }).click(), () =>
      shown(footer.getByText("status: ended"), 120_000));
    await step("4 Command Center: view shown", () => nav(/Command Center/).click(), () =>
      page.locator(VIEW_READY).waitFor({ timeout: 60_000 }));
    await step("4 Open CASE-001: Network Explorer graph drawn", () => page.getByRole("button", { name: "Open in Network Explorer" }).first().click(), async () => {
      await shown(page.getByRole("group", { name: /^Ring SYN-C1: \d+ accounts/ }));
      await graphDrawn();
    });
    await step("5 AFCE: flow diagram drawn", () => nav(/AFCE Reconstruction/).click(), () => shown(page.getByTestId("flow-diagram")));
    await step("5 AFCE: allocation AL-005 selected", () => page.getByRole("table", { name: "Allocations" }).getByRole("row", { name: /^AL-005/ }).click(), () =>
      shown(inspector.getByRole("heading", { name: "AL-005" })));
    await step("6 Spectra: graph drawn", () => nav(/Spectra Roles/).click(), async () => {
      await shown(page.getByRole("table", { name: "Roles in ring SYN-C1 by snapshot" }));
      await graphDrawn();
    });
    await step("7 Aegis: graph drawn", () => nav(/Aegis Bystanders/).click(), async () => {
      await shown(page.getByRole("list", { name: "Bystander assessments" }));
      await graphDrawn();
    });
    await step("8 Chronos: graph at S3 drawn", () => nav(/Chronos/).click(), async () => {
      await shown(page.getByRole("group", { name: /^Ring SYN-C1 at snapshot S3: / }));
      await graphDrawn();
    });
    await step("8 Chronos: seek back to S2 shown", () => page.getByRole("button", { name: /^Seek to snapshot S2,/ }).click(), async () => {
      await shown(page.getByRole("group", { name: /^Ring SYN-C1 at snapshot S2: / }));
      await shown(footer.getByText("as-of: 10:40:00 UTC"));
    });
    await step("9 Prism: baseline SYN-R-002 drawn", () => nav(/Prism/).click(), () => shown(page.getByRole("group", { name: /^Baseline run SYN-R-002: \d+ accounts/ })));
    await step("10 Move the replay to S3: baseline R-001 drawn", () => footer.getByRole("button", { name: /^S3 · 11:00:00 UTC/ }).click(), () =>
      shown(page.getByRole("group", { name: /^Baseline run R-001: \d+ accounts/ })));
    const pick = page.getByRole("form", { name: "Pick accounts to exclude" });
    await pick.getByRole("checkbox", { name: /^M(, in ring)?$/ }).check();
    await step("11 Prism: hypothetical scenario drawn", async () => {
      await pick.getByRole("button", { name: "Review request" }).click();
      await page.getByRole("group", { name: "Review request" }).getByRole("button", { name: "Submit scenario" }).click();
    }, () => shown(page.getByRole("group", { name: /^Hypothetical scenario SYN-CF-\d+, simulated run SYN-R-901: \d+ accounts/ })));
    await step("12 Genome: chart drawn", () => nav(/Genome/).click(), () => shown(page.getByRole("img", { name: /^Descriptor values, fixture-desc-0\./ })));
    await step("13 Nexus: ring network drawn", () => nav(/Nexus/).click(), () =>
      page.locator('[data-testid="nexus-cosmos"][data-ready="true"]').waitFor({ timeout: 60_000 }));
    await step("14 Report: view shown", () => nav(/^Report$/).click(), () => shown(page.getByText("Report view not mounted (awaiting Samruddhi, H-017).")));
  } catch (e) {
    valid = false;
    process.exitCode = 1;
    console.error(`Demo run stopped after ${steps.length} steps: ${e.message.split("\n")[0]}`);
  }
  await page.close();
  freeGB.push(gb(os.freemem()));
  return { valid, totalMs: steps.reduce((s, x) => s + x.ms, 0), steps, freeGB };
}

/** Builds the app with `fixture` (undefined: the default demo fixture), serves it, and runs `fn` per viewport. */
async function withBuild(fixture, outName, fn) {
  if (fixture) process.env.VITE_FIXTURE = fixture;
  else delete process.env.VITE_FIXTURE;
  const outDir = path.join("dist", outName);
  await build({ logLevel: "error", build: { outDir, emptyOutDir: true } });
  const server = await preview({ logLevel: "error", build: { outDir }, preview: { port: PORT, strictPort: true } });
  const w = Math.max(...viewports.map((v) => v.width));
  const h = Math.max(...viewports.map((v) => v.height));
  const browser = await chromium.launch({
    channel: "chrome",
    headless: false,
    args: [`--window-size=${w + 40},${h + 140}`, "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"],
  });
  results.chrome = browser.version();
  try {
    const out = {};
    for (const viewport of viewports) {
      out[viewport.key] = [];
      for (let i = 0; i < runs; i++) out[viewport.key].push(await fn(browser, viewport));
    }
    return out;
  } finally {
    await browser.close();
    await server.close();
  }
}

const results = {
  machine: { cpu: os.cpus()[0].model, ramGB: +(os.totalmem() / 2 ** 30).toFixed(1), freeGB: gb(os.freemem()), os: os.version() },
  commit: execFileSync("git", ["rev-parse", "--short", "HEAD"]).toString().trim(),
  phaseMs: PHASE_MS,
  viewports: viewports.map((v) => v.key),
};
if (what.has("overview")) {
  results.sizes = {};
  for (const size of sizes) results.sizes[size] = await withBuild(`synthetic-${size}`, `perf-${size}`, measureOverview);
}
if (what.has("demo")) results.demo = await withBuild(undefined, "perf-demo", measureDemo);
console.log(JSON.stringify(results, null, 1));
