/**
 * WCAG 2.1 contrast of both themes,
 * computed from the tokens in globals.css:
 * text 4.5:1 (1.4.3, AA for normal-size text), non-text 3:1 (1.4.11: focus
 * ring, form field borders, graph marks). Covers the colour pairs listed here,
 * not every pixel the app draws: opacity, images and canvas output are not checked.
 * Also checks that tokens.ts, which canvas renderers use, matches the CSS.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { themes, type ThemeTokens } from "@/styles/tokens";

const root = path.resolve(import.meta.dirname, "../../src");
const css = readFileSync(path.join(root, "styles/globals.css"), "utf8");

/** The `--color-*: #hex` declarations inside the first block that `opener` starts. */
function block(opener: string): Record<string, string> {
  const start = css.indexOf(opener);
  if (start < 0) throw new Error(`no ${opener} in globals.css`);
  const body = css.slice(start, css.indexOf("\n}", start));
  return Object.fromEntries([...body.matchAll(/--color-([a-z0-9-]+):\s*(#[0-9a-f]{6})/gi)].map((m) => [m[1]!, m[2]!.toLowerCase()]));
}
const dark = block("@theme {");
const lightOverrides = block(':root[data-theme="light"] {');
/** Each palette as the page resolves it, with the tokens.ts mirror the canvas renderers use. */
const palettes: { name: string; css: Record<string, string>; js: ThemeTokens }[] = [
  { name: "dark theme", css: dark, js: themes.dark },
  { name: "light theme", css: { ...dark, ...lightOverrides }, js: themes.light },
];

type Rgb = [number, number, number];
const rgb = (h: string): Rgb => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb;
const lum = ([r, g, b]: Rgb) => {
  const f = (v: number) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const ratio = (a: Rgb, b: Rgb) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
};
/** `top` at `alpha` over `base`, as Tailwind's color/NN classes draw it. */
const over = (top: Rgb, alpha: number, base: Rgb): Rgb => top.map((t, i) => Math.round(alpha * t + (1 - alpha) * base[i]!)) as Rgb;

const SURFACES = ["canvas", "surface", "surface-2"];
/** Colours the app uses as text (grep text-<token> in src). */
const TEXT = ["fg", "fg-muted", "accent", "accent-2", "risk", "review", "inferred", "bystander", "simulated"];
/** Badge tones whose text is the tone itself, on the tone at 10%. */
const TINTED_BADGES = ["accent", "review", "inferred", "bystander", "simulated"];

it("each override block sets every colour, so none leaks from another palette", () => {
  for (const b of [lightOverrides]) expect(Object.keys(b).sort()).toEqual(Object.keys(dark).sort());
});

for (const { name: paletteName, css: tokens, js: jsTokens } of palettes) {
  const c = (name: string) => {
    const v = tokens[name];
    if (!v) throw new Error(`no --color-${name} in globals.css`);
    return rgb(v);
  };

  describe(paletteName, () => {
    describe("text contrast (4.5:1)", () => {
      for (const s of SURFACES) {
        for (const t of TEXT) it(`${t} on ${s}`, () => expect(ratio(c(t), c(s))).toBeGreaterThanOrEqual(4.5));
        it(`tabs text (fg at 60%) on ${s}`, () => expect(ratio(over(c("fg"), 0.6, c(s)), c(s))).toBeGreaterThanOrEqual(4.5));
        for (const t of TINTED_BADGES) it(`${t} badge on ${s}`, () => expect(ratio(c(t), over(c(t), 0.1, c(s)))).toBeGreaterThanOrEqual(4.5));
        for (const a of [0.15, 0.25]) it(`default button text on accent/${a * 100} over ${s}`, () => expect(ratio(c("accent"), over(c("accent"), a, c(s)))).toBeGreaterThanOrEqual(4.5));
        // Risk on its own tint can fail, so the risk badge and the danger button use body text (fg).
        for (const a of [0.1, 0.15, 0.25]) it(`body text on risk/${a * 100} over ${s}`, () => expect(ratio(c("fg"), over(c("risk"), a, c(s)))).toBeGreaterThanOrEqual(4.5));
      }
    });

    describe("non-text contrast (3:1)", () => {
      for (const s of SURFACES) {
        it(`focus ring (accent) on ${s}`, () => expect(ratio(c("accent"), c(s))).toBeGreaterThanOrEqual(3));
        it(`form field border (control) on ${s}`, () => expect(ratio(c("control"), c(s))).toBeGreaterThanOrEqual(3));
      }
      // Graph marks are drawn on the surface; their meaning also has a label, glyph or line style.
      for (const t of ["accent", "risk", "review", "inferred", "bystander", "unknown", "simulated"]) {
        it(`graph mark ${t} on surface`, () => expect(ratio(c(t), c("surface"))).toBeGreaterThanOrEqual(3));
      }
      for (const [role, hex] of Object.entries(jsTokens.roleColor)) {
        it(`role ${role} on surface`, () => expect(ratio(rgb(hex), c("surface"))).toBeGreaterThanOrEqual(3));
      }
    });

    it("tokens.ts matches globals.css", () => {
      const js = jsTokens.color;
      const pairs = { canvas: js.canvas, surface: js.surface, border: js.border, fg: js.fg, "fg-muted": js.fgMuted, accent: js.accent, risk: js.risk, review: js.review, inferred: js.inferred, bystander: js.bystander, unknown: js.unknown, simulated: js.simulated };
      for (const [name, hex] of Object.entries(pairs)) expect(hex, name).toBe(tokens[name]);
    });
  });
}

it("the risk badge and the danger button use the body text checked above", () => {
  const badge = readFileSync(path.join(root, "components/ui/badge.tsx"), "utf8");
  const button = readFileSync(path.join(root, "components/ui/button.tsx"), "utf8");
  expect(badge).toMatch(/risk: "[^"]*\btext-fg\b[^"]*bg-risk\/10/);
  expect(button).toMatch(/danger: "bg-risk\/15 text-fg [^"]*hover:bg-risk\/25"/);
});
