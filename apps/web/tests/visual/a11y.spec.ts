/**
 * Accessibility checks we wrote ourselves (no axe-core). What they cover:
 * - Keyboard only: the demo path, every control reached with Tab or Shift+Tab
 *   (no mouse), each showing a visible focus change, none trapping focus.
 * - Names: every control on each demo view has an accessible name, nothing
 *   focusable hides inside aria-hidden, and every graph canvas or chart is labelled.
 * - Reduced motion: no looping decorative animation; replay still plays, pauses,
 *   steps and seeks.
 * Not covered: a real screen reader, zoom/reflow, and colour pairs outside
 * tests/unit/contrast.test.ts.
 */
import { expect, test, type Locator, type Page } from "@playwright/test";

const footer = (page: Page) => page.getByRole("contentinfo", { name: "Playback controls" });
const nav = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "Workstation views" }).getByRole("link", { name });

/**
 * Presses Tab (or Shift+Tab when the target comes earlier in the page) until the
 * target has focus. Fails if it is never reached: unreachable, or focus is trapped.
 */
async function tabTo(page: Page, target: Locator, max = 400) {
  const el = await target.elementHandle({ timeout: 15_000 });
  if (!el) throw new Error("target not found");
  for (let i = 0; i < max; i++) {
    const way = await el.evaluate((t) => {
      const a = document.activeElement;
      if (a === t) return "here";
      if (!a || a === document.body) return "forward";
      return t.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_PRECEDING ? "forward" : "backward";
    });
    if (way === "here") return;
    await page.keyboard.press(way === "forward" ? "Tab" : "Shift+Tab");
  }
  throw new Error(`Not reached with the keyboard in ${max} key presses: ${await target.evaluate((t) => t.outerHTML.slice(0, 160))}`);
}

/** Focus must change how the element, or a mark inside it, is drawn. */
async function expectFocusVisible(page: Page) {
  const shown = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | SVGElement | null;
    if (!el || el === document.body) return "nothing focused";
    const look = () =>
      [el, ...el.querySelectorAll("*")]
        .map((n) => {
          // Only what is drawn: an outline whose style is none, or a zero-width border,
          // can change colour on focus and still show nothing.
          const s = getComputedStyle(n);
          const outline = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 ? `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}` : "none";
          const border = s.borderTopStyle !== "none" && parseFloat(s.borderTopWidth) > 0 ? `${s.borderTopWidth} ${s.borderTopColor}` : "none";
          const stroke = s.stroke !== "none" && parseFloat(s.strokeWidth) > 0 ? `${s.stroke} ${s.strokeWidth}` : "none";
          return [outline, border, stroke, s.boxShadow, s.opacity].join("|");
        })
        .join(";");
    const focused = look();
    el.blur();
    const blurred = look();
    el.focus();
    return focused !== blurred ? "ok" : `no visible focus: ${el.outerHTML.slice(0, 160)}`;
  });
  expect(shown).toBe("ok");
}

async function press(page: Page, target: Locator, key = "Enter") {
  await tabTo(page, target);
  await expectFocusVisible(page);
  await page.keyboard.press(key);
}

test("the skip link is the first stop and moves focus to the main view", async ({ page }) => {
  await page.goto("/command-center");
  await expect(page.getByText("Synthetic fixture")).toBeVisible({ timeout: 15_000 });
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to main content" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible();
  await expectFocusVisible(page);
  await page.keyboard.press("Enter");
  await expect(page.locator("main#main")).toBeFocused();
});

test("the demo path works from the keyboard alone", async ({ page }) => {
  test.setTimeout(240_000);
  await page.goto("/command-center");
  await expect(page.getByText("Synthetic fixture")).toBeVisible({ timeout: 15_000 });

  // Lab: type the configuration, request it.
  await press(page, nav(page, /Stratum Lab/));
  const form = page.getByRole("form", { name: "Simulation configuration" });
  await expect(form).toBeVisible({ timeout: 15_000 });
  for (const [field, value] of [["scenario_id", "SCN-layered-01"], [/^seed/, "7"], [/^event_count/, "17"]] as const) {
    await tabTo(page, form.getByLabel(field));
    await expectFocusVisible(page);
    await page.keyboard.press("ControlOrMeta+A");
    await page.keyboard.type(value);
  }
  await press(page, form.getByRole("button", { name: "Request simulation" }));
  await expect(page.getByRole("list", { name: "Request steps" })).toContainText("Synthetic result: scenario SCN-layered-01");

  // Replay at the top speed, to the end.
  await tabTo(page, page.getByLabel("Speed"));
  await expectFocusVisible(page);
  await page.keyboard.press("End");
  await expect(page.getByLabel("Speed")).toHaveValue("8");
  await press(page, page.getByRole("button", { name: "Play replay" }));
  await expect(footer(page).getByText("status: ended")).toBeVisible({ timeout: 30_000 });

  // Case.
  await press(page, nav(page, /Command Center/));
  await press(page, page.getByRole("button", { name: "Open in Network Explorer" }).first());
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);
  // The case is open before the keyboard moves on, as in DEMO.md step 3.
  await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible({ timeout: 15_000 });

  // AFCE: an allocation row.
  await press(page, nav(page, /AFCE Reconstruction/));
  const row = page.getByRole("table", { name: "Allocations" }).getByRole("row", { name: /^AL-005/ });
  await press(page, row);
  await expect(row).toHaveAttribute("aria-selected", "true");
  // The flow diagram's account boxes are focusable too, with their own focus mark.
  await tabTo(page, page.locator("[data-box]").first());
  await expectFocusVisible(page);

  // Aegis: an account on the graph.
  await press(page, nav(page, /Aegis Bystanders/));
  const m = page.getByRole("button", { name: "Account M, exposure ₹2,000.00, review required" });
  await press(page, m);
  await expect(m).toHaveAttribute("aria-pressed", "true");

  // Chronos: seek back with a timeline mark.
  await press(page, nav(page, /Chronos/));
  await press(page, page.getByRole("button", { name: /^Seek to snapshot S2,/ }));
  await expect(page.getByRole("group", { name: /^Ring SYN-C1 at snapshot S2:/ })).toBeVisible();

  // Prism: build a scenario, then move to S3 and build it again.
  await press(page, nav(page, /Prism/));
  const pick = page.getByRole("form", { name: "Pick accounts to exclude" });
  const submit = async () => {
    const box = pick.getByRole("checkbox", { name: /^M(, in ring)?$/ });
    if (!(await box.isChecked())) await press(page, box, "Space");
    await expect(box).toBeChecked();
    await press(page, pick.getByRole("button", { name: "Review request" }));
    await press(page, page.getByRole("group", { name: "Review request" }).getByRole("button", { name: "Submit scenario" }));
  };
  await submit();
  await expect(page.getByText(/No counterfactual result for run SYN-R-002 excluding M/)).toBeVisible();
  await press(page, footer(page).getByRole("button", { name: /^S3 · 11:00:00 UTC/ }));
  await expect(page.getByRole("group", { name: /^Baseline run R-001:/ })).toBeVisible({ timeout: 15_000 });
  await submit();
  await expect(page.getByRole("group", { name: /^Hypothetical scenario SYN-CF-\d+, simulated run SYN-R-901:/ })).toBeVisible({ timeout: 15_000 });

  // Genome: open the table fallback. Nexus: pick a ring, show the table.
  await press(page, nav(page, /Genome/));
  await press(page, page.getByText("Show as table").first());
  await expect(page.getByRole("table", { name: /^Descriptor values/ })).toBeVisible();
  await press(page, nav(page, /Nexus/));
  await press(page, page.getByRole("button", { name: "Ring SYN-C2" }));
  await expect(page.getByRole("heading", { name: "Ring SYN-C2" })).toBeVisible();
  await press(page, page.getByRole("button", { name: "Show table" }));
  await expect(page.getByRole("table", { name: "Supplied ring links" })).toBeVisible();

  // Report.
  await press(page, nav(page, /^Report$/));
  await expect(page.getByText("Generated 2026-01-01 11:05:00 UTC", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Evidence ledger (4 IDs)" })).toBeVisible();
});

const VIEWS: [string, RegExp][] = [
  ["Command Center", /Command Center/],
  ["Stratum Lab", /Stratum Lab/],
  ["Network Explorer", /Network Explorer/],
  ["AFCE", /AFCE Reconstruction/],
  ["Spectra", /Spectra Roles/],
  ["Aegis", /Aegis Bystanders/],
  ["Chronos", /Chronos/],
  ["Prism", /Prism/],
  ["Genome", /Genome/],
  ["Nexus", /Nexus/],
  ["Report", /^Report$/],
];

test("every control and graph on the demo views has a name for screen readers", async ({ page }) => {
  test.setTimeout(180_000);
  await page.goto("/explorer?case_id=CASE-001");
  await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(footer(page).getByRole("status")).toContainText("status:");
  for (const [view, link] of VIEWS) {
    await nav(page, link).click();
    // Settled: nothing in the view is still loading.
    await expect(page.locator("main").getByText(/^(Loading|Laying out)/)).toHaveCount(0, { timeout: 20_000 });
    await page.waitForTimeout(500);
    const problems = await page.evaluate(() => {
      const CONTROLS =
        'a[href],button,summary,input:not([type="hidden"]),select,textarea,[role="button"],[role="link"],[role="switch"],[role="checkbox"],[role="radio"],[role="tab"],[tabindex]:not([tabindex="-1"])';
      const text = (n: Element | null | undefined) => (n?.textContent ?? "").replace(/\s+/g, " ").trim();
      const nameOf = (el: Element) => {
        const by = el.getAttribute("aria-labelledby");
        if (by) {
          const t = by.split(/\s+/).map((id) => text(document.getElementById(id))).join(" ").trim();
          if (t) return t;
        }
        const label = el.getAttribute("aria-label")?.trim();
        if (label) return label;
        const labels = (el as HTMLInputElement).labels;
        if (labels?.length) {
          const t = [...labels].map((l) => text(l)).join(" ").trim();
          if (t) return t;
        }
        const title = el.getAttribute("title")?.trim();
        if (title) return title;
        if (!["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName)) return text(el);
        return "";
      };
      const shown = (el: Element) => {
        const s = getComputedStyle(el);
        return s.display !== "none" && s.visibility !== "hidden" && el.getClientRects().length > 0;
      };
      const out: string[] = [];
      for (const el of document.querySelectorAll(CONTROLS)) {
        if (!shown(el) || (el as HTMLButtonElement).disabled) continue;
        if (el.closest('[aria-hidden="true"]')) out.push(`focusable inside aria-hidden: ${el.outerHTML.slice(0, 120)}`);
        else if (!nameOf(el)) out.push(`no name: ${el.outerHTML.slice(0, 120)}`);
      }
      // A canvas marked aria-hidden is decorative or repeated elsewhere (the money-movement
      // particles; G6's layers, whose accounts are buttons). Any other must sit in a labelled group or image.
      for (const c of document.querySelectorAll("main canvas")) {
        if (c.closest('[aria-hidden="true"]') || !shown(c)) continue;
        if (!c.closest('[role="group"][aria-label],[role="img"][aria-label]')) out.push(`canvas without a labelled group or image: ${c.parentElement?.outerHTML.slice(0, 120)}`);
      }
      for (const host of document.querySelectorAll('main [data-testid="case-graph"]')) {
        if (!host.closest('[role="group"][aria-label]')) out.push(`case graph without a labelled group: ${host.outerHTML.slice(0, 120)}`);
      }
      for (const svg of document.querySelectorAll("main svg")) {
        const r = svg.getBoundingClientRect();
        if (r.width < 100 || r.height < 60 || svg.closest('[aria-hidden="true"]') || svg.getAttribute("aria-hidden") === "true") continue;
        const owner = svg.closest('[role="group"][aria-label],[role="img"][aria-label],[aria-labelledby]');
        if (!owner) out.push(`chart without a label: ${svg.outerHTML.slice(0, 120)}`);
      }
      return out;
    });
    expect(problems, `${view}`).toEqual([]);
  }
});

test("if canvas drawing fails, the case graph falls back to SVG that still works from the keyboard", async ({ page }) => {
  // As on a machine where the browser gives no 2D canvas: CaseGraph shows its SVG fallback.
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      return type === "2d" ? null : (original as (...a: unknown[]) => RenderingContext | null).call(this, type, ...rest);
    } as typeof original;
  });
  await page.goto("/explorer?case_id=CASE-001");
  const fallback = page.getByTestId("svg-fallback");
  await expect(fallback).toBeVisible({ timeout: 15_000 });
  await expect(fallback.getByText("Simplified view: parallel transfers overlap, use the table")).toBeVisible();
  const node = fallback.getByRole("button", { name: /^Account / }).first();
  await press(page, node);
  await expect(page.getByRole("complementary", { name: "Context inspector" }).getByRole("heading", { name: /^Account / })).toBeVisible();
});

test.describe("with reduced motion", () => {
  test.use({ reducedMotion: "reduce" });

  test("decorative motion is off, and replay still plays, pauses, steps and seeks", async ({ page }) => {
    test.setTimeout(120_000);
    const looping = () =>
      page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running" && a.effect?.getComputedTiming().iterations === Infinity).length);

    await page.goto("/command-center");
    await expect(page.getByText("Synthetic fixture")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("ring-3d").getByRole("button", { name: "Spin" })).toBeVisible(); // the 3D view does not spin
    await page.getByRole("button", { name: "2D", exact: true }).click(); // the particles are in the 2D view
    await expect(page.getByTestId("cosmos-overview")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("money-flow")).toHaveCount(0); // the money-movement particles
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur()); // so Space below goes to the shortcut, not the 2D button
    expect(await looping()).toBe(0);

    // Play and pause, with the Space shortcut.
    await page.locator("body").press("Space");
    await expect(footer(page).getByText("status: playing")).toBeVisible();
    await expect(footer(page).getByText(/^events: [1-9]\d*$/)).toBeVisible({ timeout: 15_000 });
    await page.locator("body").press("Space");
    await expect(footer(page).getByText("status: paused")).toBeVisible();
    const paused = await footer(page).getByText(/^events: \d+$/).textContent();
    await page.waitForTimeout(1500);
    await expect(footer(page).getByText(/^events: \d+$/)).toHaveText(paused!);

    // Step and seek, in Chronos.
    await page.goto("/chronos?case_id=CASE-001");
    await expect(page.getByTestId("chronos-timeline")).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: /^Seek to snapshot S1,/ }).click();
    await expect(footer(page).getByText("as-of: 10:15:00 UTC")).toBeVisible();
    await page.getByRole("button", { name: "Step forward to S2" }).click();
    await expect(page.getByRole("button", { name: /^Seek to snapshot S2,/ })).toHaveAttribute("aria-pressed", "true");
    await expect(footer(page).getByText("as-of: 10:40:00 UTC")).toBeVisible();
    await footer(page).getByRole("button", { name: /^S3 · 11:00:00 UTC/ }).click();
    await expect(footer(page).getByText("as-of: 11:00:00 UTC")).toBeVisible();
    expect(await looping()).toBe(0);
  });
});
