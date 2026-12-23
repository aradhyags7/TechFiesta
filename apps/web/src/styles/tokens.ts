/**
 * JS mirror of the CSS tokens, for canvas/WebGL renderers that can't read CSS
 * classes. One palette per theme; components read the current one through
 * useTokens() (src/stores/theme.ts) so they redraw when the theme changes.
 * Keep these in step with the two theme blocks in globals.css.
 */
import { hcl } from "d3";
import type { AccountRoleKind, NetworkLinkKind } from "@/api/generated/contracts";

export type ThemeName = "light" | "dark";

export interface Palette {
  canvas: string;
  surface: string;
  border: string;
  fg: string;
  fgMuted: string;
  accent: string;
  risk: string;
  review: string;
  inferred: string;
  bystander: string;
  unknown: string;
  simulated: string;
}

/** Sampled from the light console screenshot (see globals.css for the few lightness changes). */
const lightColor: Palette = {
  canvas: "#f4f7fa",
  surface: "#ffffff",
  border: "#e3eaf1",
  fg: "#0b0f13",
  fgMuted: "#4a5b6d",
  accent: "#005e76",
  risk: "#b8321a",
  review: "#8a5d05",
  inferred: "#5a3ad0",
  bystander: "#15754e",
  unknown: "#6b7f93",
  simulated: "#9330b1",
};

/** Sampled from the dark console screenshot (see globals.css for the few lightness changes). */
const darkColor: Palette = {
  canvas: "#0b0f13",
  surface: "#0f141a",
  border: "#1a222b",
  fg: "#eef3f8",
  fgMuted: "#6d8195",
  accent: "#22bbdd",
  risk: "#f26543",
  review: "#f0b53c",
  inferred: "#9a80f7",
  bystander: "#3fbb88",
  unknown: "#6b7f93",
  simulated: "#d78ef7",
};

/** Number of categorical series slots. */
export const SERIES_SLOTS = 4;
type Series = readonly [string, string, string, string];

/**
 * Categorical series colours, dataviz slots 1-4 in fixed order: light and dark
 * steps of the same hues. Checked with the palette validator against each
 * theme's surface. Dark passes every check. Light passes all but contrast
 * (three slots under 3:1 on cream), so each use pairs them with a legend or
 * direct labels and a table view.
 */
const lightSeries: Series = ["#257de0", "#f47230", "#00b894", "#f2a600"];
const darkSeries: Series = ["#338ced", "#e76624", "#00a888", "#d28e05"];
/**
 * Eight categorical slots for charts that name more things at once (the AFCE
 * accounts): the series colours, then magenta, green, violet and red, in this
 * fixed order. Never cycled: a ninth thing folds into a neutral "other".
 */
const lightCategorical = [...lightSeries, "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"] as const;
const darkCategorical = [...darkSeries, "#e24d8b", "#0aac23", "#9887ef", "#eb6263"] as const;

/** Role glyphs and labels. Each role has a distinct glyph so color is never the only channel. */
export const roleStyle: Record<AccountRoleKind, { glyph: string; label: string }> = {
  collector: { glyph: "▲", label: "Collector" },
  distributor: { glyph: "◆", label: "Distributor" },
  pass_through: { glyph: "►", label: "Pass-through" },
  consolidator: { glyph: "●", label: "Consolidator" },
  exit: { glyph: "■", label: "Exit" },
  coordinator: { glyph: "✦", label: "Coordinator" },
  bystander: { glyph: "○", label: "Potential bystander" },
  unknown: { glyph: "?", label: "Unknown" },
};

/**
 * An account with no role record. Not the supplied role "unknown": that one is
 * a classification the model made, this is the absence of one.
 */
export const noRoleStyle = { glyph: "—", label: "No role supplied" } as const;

export const linkStyle: Record<NetworkLinkKind, { dashed: boolean; label: string }> = {
  observed_transfer: { dashed: false, label: "Observed transfer" },
  shared_identifier: { dashed: false, label: "Shared identifier (verified)" },
  similarity: { dashed: true, label: "Inferred similarity (lead)" },
};

export interface ThemeTokens {
  color: Palette;
  seriesPalette: Series;
  categoricalPalette: readonly string[];
  roleColor: Record<AccountRoleKind, string>;
  /** An account with no role record. */
  noRoleColor: string;
  linkColor: Record<NetworkLinkKind, string>;
  /**
   * Cluster mode: one colour per cluster number (0 is the largest). The first
   * eight are the categorical palette; later ones step round the hue wheel by the
   * golden angle at the same lightness, so neighbours in the numbering differ.
   * No cluster: the neutral colour.
   */
  clusterColor: (cluster: number | undefined) => string;
  /** Risk mode: bucketed display of a SUPPLIED score. Never recomputed in the UI. */
  riskColor: (score: number | undefined) => string;
}

function tokens(color: Palette, seriesPalette: Series, exit: string, coordinator: string): ThemeTokens {
  return {
    color,
    seriesPalette,
    categoricalPalette: seriesPalette === lightSeries ? lightCategorical : darkCategorical,
    clusterColor: (cluster) => {
      const palette = seriesPalette === lightSeries ? lightCategorical : darkCategorical;
      if (cluster === undefined || cluster < 0) return color.unknown;
      if (cluster < palette.length) return palette[cluster]!;
      const dark = seriesPalette !== lightSeries;
      return hcl((cluster * 137.508 + 20) % 360, dark ? 52 : 58, dark ? 66 : 50).formatHex();
    },
    roleColor: {
      collector: color.risk,
      distributor: color.risk,
      pass_through: color.review,
      consolidator: color.inferred,
      exit,
      coordinator,
      bystander: color.bystander,
      unknown: color.unknown,
    },
    noRoleColor: color.unknown,
    linkColor: {
      observed_transfer: color.accent,
      shared_identifier: color.review,
      similarity: color.inferred,
    },
    riskColor: (score) => {
      if (score == null) return color.unknown;
      if (score >= 0.75) return color.risk;
      if (score >= 0.5) return color.review;
      return color.accent;
    },
  };
}

/** Exit and coordinator are picked so no role pair sits closer than in the original dark theme. */
export const themes: Record<ThemeName, ThemeTokens> = {
  light: tokens(lightColor, lightSeries, "#9b5bb6", "#88194a"),
  dark: tokens(darkColor, darkSeries, "#f387c7", "#c4c4ff"),
};
