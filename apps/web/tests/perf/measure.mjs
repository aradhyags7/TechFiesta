/**
 * Measures the Command Center on generated synthetic networks: production build,
 * installed Chrome, visible window (headless Chromium may draw without the GPU).
 *
 *   pnpm perf                 # 1000 and 5000 accounts, 3 runs each
 *   pnpm perf --runs=1 --sizes=1000
 *
 * Leave the mouse and keyboard alone while it runs: the window is real and reacts to both.
 * A replay marked `valid: false` delivered nothing: ignore its numbers. The script then
 * exits with code 1 and prints the page's "[replay]" log, which shows what playback did.
 *
 * Prints JSON. Copy real numbers, with the machine details, into docs/PERFORMANCE.md.
 */
import { execFileSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { chromium } from "@playwright/test";
import { build, preview } from "vite";

const arg = (name, fallback) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=")[1] ?? fallback;
const sizes = arg("sizes", "1000,5000").split(",").map(Number);
const runs = Number(arg("runs", "3"));
const PORT = 4179;
const PHASE_MS = 4000;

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

async function measure(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.bringToFront();
  const log = [];
  page.on("console", (m) => m.text().startsWith("[replay]") && log.push(`${Date.now() - t0} ms ${m.text()}`));
  await page.addInitScript(() => {
    window.__startup = [];
    new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__startup.push(e.duration))).observe({ type: "longtask", buffered: true });
  });
  const t0 = Date.now();
  await page.goto(`http://localhost:${PORT}/`);
  await page.locator('[data-testid="cosmos-overview"][data-ready="true"]').waitFor({ timeout: 60_000 });
  const readyMs = Date.now() - t0;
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
  await page.getByRole("button", { name: "Play", exact: true }).click();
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
  return { counts, readyMs, startupLongTasksMs: startup, idle, pan, replay: { ...replay, eventsApplied: events, counts: replayCounts, status, valid, ...(valid ? {} : { log }) }, gpu };
}

const results = {
  machine: { cpu: os.cpus()[0].model, ramGB: +(os.totalmem() / 2 ** 30).toFixed(1), freeGB: +(os.freemem() / 2 ** 30).toFixed(1), os: os.version() },
  commit: execFileSync("git", ["rev-parse", "--short", "HEAD"]).toString().trim(),
  phaseMs: PHASE_MS,
  sizes: {},
};
for (const size of sizes) {
  process.env.VITE_FIXTURE = `synthetic-${size}`;
  const outDir = path.join("dist", `perf-${size}`);
  await build({ logLevel: "error", build: { outDir, emptyOutDir: true } });
  const server = await preview({ logLevel: "error", build: { outDir }, preview: { port: PORT, strictPort: true } });
  const browser = await chromium.launch({
    channel: "chrome",
    headless: false,
    args: ["--window-size=1480,1040", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"],
  });
  results.chrome = browser.version();
  try {
    results.sizes[size] = [];
    for (let i = 0; i < runs; i++) results.sizes[size].push(await measure(browser));
  } finally {
    await browser.close();
    await server.close();
  }
}
console.log(JSON.stringify(results, null, 1));
