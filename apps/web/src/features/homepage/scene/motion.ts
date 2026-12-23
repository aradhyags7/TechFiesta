/** Scroll → scene: plain functions, shared by the page and the 3D scene, and unit-tested. */
import { KEYS, type Key } from "../content";

export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const smooth = (a: number, b: number, x: number) => {
  const t = clamp((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

export interface PageMetrics {
  scrollY: number;
  vh: number;
  /** Top of the chapters, in page coordinates. */
  chaptersTop: number;
  /** Height of one chapter. */
  chapterHeight: number;
  /** Top of "Break ground", relative to the window. */
  endTop: number;
}

/**
 * Scroll position as a scene position: 0 → 1 across the hero, 1 → 4 across the four
 * chapters, and 5 once "Break ground" is in view.
 */
export function sceneProgress(m: PageMetrics): number {
  if (m.endTop < m.vh) return 5;
  if (m.scrollY < m.chaptersTop - m.vh * 0.1 && m.scrollY < m.vh) return clamp(m.scrollY / (m.vh * 1.02));
  return clamp(1 + (m.scrollY - m.chaptersTop) / m.chapterHeight, 1, 4);
}

/** 0 = day, 1 = night. Night falls between 2.2 and 2.8 and lifts again before "Break ground". */
export const nightAt = (q: number) => smooth(2.2, 2.8, q) * (q > 4.4 ? 1 - smooth(4.5, 4.9, q) : 1);

/** Core height as a share of full height: the cores rise between the first two chapters. */
export const coreRiseAt = (q: number) => lerp(0.1, 1, smooth(1.1, 1.8, q));

/**
 * Milliseconds since the last frame, for easing: 16 on the first frame, never negative,
 * at most 250. A negative step (a clock that restarted) would make the easing NaN and
 * turn the scene black.
 */
export const frameDelta = (now: number, last: number) => (last > 0 && now >= last ? Math.min(250, now - last) : 16);

/** Camera key at a scene position, holding near each stop so each chapter settles. */
export function keyAt(q: number, keys: Key[] = KEYS): Key {
  const i = Math.min(keys.length - 2, Math.floor(clamp(q, 0, keys.length - 1)));
  const f = smooth(0.12, 0.88, q - i);
  const a = keys[i]!, b = keys[i + 1]!;
  return a.map((v, j) => lerp(v, b[j]!, f)) as Key;
}

/** Mixes two #rrggbb colours. */
export function mixHex(a: string, b: string, t: number): string {
  const p = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  return "#" + x.map((v, i) => Math.round(lerp(v, y[i]!, t)).toString(16).padStart(2, "0")).join("");
}
