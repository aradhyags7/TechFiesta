/**
 * Candidate-ring colours, shared by the 2D and 3D views so a ring has the same
 * colour in both. The first four come from the look reference
 * (cluster-3d-reference.html), then the dark theme's categorical colours.
 * Colour only tells rings apart; it never means risk or guilt. From the fifth
 * ring on a colour can come round again, but the letter is always new.
 */
import { themes } from "@/styles/tokens";

export type Rgb = [number, number, number];

const REFERENCE: Rgb[] = [
  [40, 180, 255],
  [180, 90, 255],
  [255, 140, 50],
  [60, 220, 110],
];

/** 3D, dark theme: accounts in no ring. (2D uses the theme's own grey and ink.) */
export const GREY: Rgb = [150, 160, 175];
/** 3D, dark theme. Accounts in more than one ring: neutral, never one ring's colour. */
export const MULTI: Rgb = [228, 233, 242];
/** 3D, light theme: the same grey as 2D (#6b7f93) and a dark ink, so both show on a light background. */
export const GREY_LIGHT: Rgb = [107, 127, 147];
export const MULTI_LIGHT: Rgb = [38, 46, 60];

/** Ring k's colour (k is the ring's index in ringGroups.ts, stable for the whole replay). */
export function ringRgb(k: number): Rgb {
  if (k < REFERENCE.length) return REFERENCE[k]!;
  const v = parseInt(themes.dark.clusterColor(k).slice(1), 16);
  return [v >> 16, (v >> 8) & 255, v & 255];
}

/** The same colour as #rrggbb, for the 2D renderers. */
export function ringHex(k: number): string {
  return `#${ringRgb(k).map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

export const css = (c: Rgb, a = 1) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;
