/**
 * FPS of the homepage (/) in a visible browser window: idle at the hero, idle at chapter 3
 * (night), and while scrolling through the chapters. Counts frames the scene
 * actually rendered (data-frames on the stage), not only animation callbacks.
 *
 *   node tests/perf/homepage-fps.mjs [baseURL] [WxH]
 *   e.g. node tests/perf/homepage-fps.mjs http://localhost:5185 1440x900
 *
 * Uses installed Chrome; set BROWSER=msedge to use Edge instead. Throttling of covered
 * windows is turned off, so another window on top does not cut the frame rate.
 * Measure on mains power: on battery the integrated GPU is throttled.
 */
import { chromium } from "@playwright/test";

const base = process.argv[2] ?? "http://localhost:5180";
const [w, h] = (process.argv[3] ?? "1440x900").split("x").map(Number);
const browser = await chromium.launch({ channel: process.env.BROWSER ?? "chrome", headless: false, args: [`--window-size=${w},${h + 120}`, "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling"] });
const page = await browser.newPage({ viewport: { width: w, height: h } });
await page.goto(`${base}/`);
await page.waitForSelector('.stratum-home[data-scene="live"]', { timeout: 30_000 });
await page.waitForTimeout(2000);

const frames = () => page.evaluate(() => Number(document.querySelector(".sh-stage")?.getAttribute("data-frames") ?? 0));
async function idle(label, ms = 5000) {
  const a = await frames(), t = Date.now();
  await page.waitForTimeout(ms);
  const fps = ((await frames()) - a) / ((Date.now() - t) / 1000);
  return { label, fps: Math.round(fps * 10) / 10 };
}
async function scrolling(ms = 6000) {
  const a = await frames(), t = Date.now();
  const worst = await page.evaluate((dur) => new Promise((done) => {
    const net = document.getElementById("sh-network"), from = net.offsetTop - innerHeight, to = net.offsetTop + net.offsetHeight - innerHeight;
    const start = performance.now();
    let last = start, worstGap = 0;
    const step = (now) => {
      worstGap = Math.max(worstGap, now - last);
      last = now;
      const f = Math.min(1, (now - start) / dur);
      window.scrollTo(0, from + (to - from) * f);
      if (f < 1) requestAnimationFrame(step);
      else done(Math.round(worstGap));
    };
    requestAnimationFrame(step);
  }), ms);
  const fps = ((await frames()) - a) / ((Date.now() - t) / 1000);
  return { label: "scrolling through the chapters", fps: Math.round(fps * 10) / 10, worstFrameMs: worst };
}

const results = [await idle("idle at the hero")];
results.push(await scrolling());
await page.evaluate(() => {
  const el = document.querySelector('[data-chapter="3"]');
  window.scrollTo(0, el.offsetTop + innerHeight * 0.175);
});
await page.waitForTimeout(1500);
results.push(await idle("idle at chapter 3 (night)"));
const dpr = await page.evaluate(() => window.devicePixelRatio);
console.log(JSON.stringify({ viewport: `${w}x${h}`, devicePixelRatio: dpr, results }, null, 2));
await browser.close();
