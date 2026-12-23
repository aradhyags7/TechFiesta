/**
 * 3D candidate-ring view: plain 2D canvas with its own projection, after
 * cluster-3d-reference.html (its look, none of its data). The Command Center's
 * default view, in its own chunk. Rings are the supplied ml/candidate-ring
 * records at the replay cursor (ringGroups.ts); colour tells them apart and
 * means nothing else. Follows the theme: the reference's dark glow in dark
 * mode; in light mode a light background, plain blending and darker links.
 *
 * A canvas has no focusable accounts: the view that mounts this keeps the list
 * view for keyboard and screen-reader use.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useInvestigation } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { themes } from "@/styles/tokens";
import { cn } from "@/utils/cn";
import { MULTI_RING_LABEL, NO_RING_LABEL, NONE, ringLabel, ringLetter, ringsText, useRingGroups } from "../ringGroups";
import { GREY_LIGHT, MULTI_LIGHT } from "../ringPalette";
import type { GraphVM } from "../viewModel";
import { buildScene, css, GREY, HOME, MULTI, pick, project, ringRgb, type Camera, type Rgb, type Scene, type Vec3 } from "./scene";

interface Props {
  graph: GraphVM;
  /** The canvas could not start: the parent goes back to 2D. */
  onFail: () => void;
}

type Point = [number, number, number, number];
interface Drag {
  x: number;
  y: number;
  sx: number;
  sy: number;
  pan: boolean;
  moved: boolean;
}

const HINT = "Drag to turn, Shift+drag to move, wheel to zoom, click to inspect.";
const SPIN = 0.18; // radians per second, the reference's 0.003 per frame at 60 fps
const ZOOM_MIN = 0.6;
const ZOOM_MAX = 4;

export default function Ring3D({ graph, onFail }: Props) {
  const groups = useRingGroups(true) ?? NONE;
  const scene = useMemo(() => buildScene(graph, groups), [graph, groups]);
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const light = useTokens() !== themes.dark;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [spin, setSpin] = useState(!reduced);
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const [ready, setReady] = useState(false);
  const [showLegend, setShowLegend] = useState(true);

  // Everything the frame loop reads lives in one ref, so it never waits for a render.
  const live = useRef({
    scene,
    cam: { ...HOME, centre: [...HOME.centre] as Vec3, pan: [...HOME.pan] as [number, number] } as Camera,
    target: { zoom: 1, centre: [0, 0, 0] as Vec3 },
    pos: new Map<string, Vec3>(),
    proj: [] as Point[],
    focus: null as number | null,
    spin: !reduced,
    reduced,
    hover: -1,
    drag: null as Drag | null,
    dirty: true,
    /** Width the legend covers on the left; the drawing fits beside it. */
    inset: 0,
    light,
    /** Background gradient, centre then edge, from the --ring3d-bg-* CSS variables (globals.css). */
    bg: [light ? "#ffffff" : "#0c1a30", light ? "#e6ecf3" : "#050b16"] as [string, string],
  });
  const legendRef = useRef<HTMLDivElement>(null);

  useEffect(() => setSpin(!reduced), [reduced]);

  useEffect(() => {
    live.current.light = light;
    live.current.dirty = true;
    // Read on the next frame, once the new theme's CSS applies. The page can set its own colours.
    const id = requestAnimationFrame(() => {
      const s = canvasRef.current && getComputedStyle(canvasRef.current);
      const a = s?.getPropertyValue("--ring3d-bg-1").trim();
      const b = s?.getPropertyValue("--ring3d-bg-2").trim();
      if (a && b) live.current.bg = [a, b];
      live.current.dirty = true;
    });
    return () => cancelAnimationFrame(id);
  }, [light]);

  // Showing or hiding the legend changes the room beside it.
  useEffect(() => {
    const canvas = canvasRef.current;
    const legend = legendRef.current;
    const room = legend ? legend.offsetWidth + 16 : 0;
    live.current.inset = legend && canvas && canvas.clientWidth - room >= 320 ? room : 0;
    live.current.dirty = true;
  }, [showLegend, groups]);

  // New scene: accounts already drawn glide to their new place, new ones start there.
  useEffect(() => {
    const l = live.current;
    l.scene = scene;
    const keep = new Map<string, Vec3>();
    for (const n of scene.nodes) keep.set(n.id, l.pos.get(n.id) ?? [...n.p]);
    l.pos = keep;
    l.dirty = true;
    if (focus !== null && !scene.bubbles.some((b) => b.ring === focus)) setFocus(null);
  }, [scene, focus]);

  useEffect(() => {
    const l = live.current;
    l.focus = focus;
    const b = focus === null ? undefined : scene.bubbles.find((x) => x.ring === focus);
    l.target = b ? { zoom: Math.min(3.5, Math.max(1.4, scene.extent / (b.r * 1.7))), centre: b.c } : { zoom: 1, centre: [0, 0, 0] };
    l.dirty = true;
  }, [focus, scene]);

  useEffect(() => {
    live.current.spin = spin;
    live.current.reduced = reduced;
    live.current.dirty = true;
  }, [spin, reduced]);

  useEffect(() => {
    live.current.hover = hover?.i ?? -1;
    live.current.dirty = true;
  }, [hover]);

  // The frame loop: runs only while the canvas is on screen and the tab is visible.
  useEffect(() => {
    const canvas = canvasRef.current!;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      onFail();
      return;
    }
    const l = live.current;
    let raf = 0;
    let last = 0;
    let onScreen = true;
    const drawTimes: number[] = [];
    let first = true;

    const frame = (t: number) => {
      raf = 0;
      const dt = Math.min(0.1, last ? (t - last) / 1000 : 0);
      last = t;
      const e = l.reduced ? 1 : 1 - Math.exp(-dt * 7);
      let moving = false;
      const cam = l.cam;
      const ease = (from: number, to: number) => {
        const next = from + (to - from) * e;
        if (Math.abs(next - to) > 1e-3) moving = true;
        return Math.abs(next - to) <= 1e-3 ? to : next;
      };
      cam.zoom = ease(cam.zoom, l.target.zoom);
      cam.centre = cam.centre.map((v, i) => ease(v, l.target.centre[i]!)) as Vec3;
      for (const n of l.scene.nodes) {
        const p = l.pos.get(n.id)!;
        if (p[0] !== n.p[0] || p[1] !== n.p[1] || p[2] !== n.p[2]) l.pos.set(n.id, [ease(p[0], n.p[0]), ease(p[1], n.p[1]), ease(p[2], n.p[2])]);
      }
      if (l.spin && !l.drag && l.hover < 0) {
        cam.ry += SPIN * dt;
        moving = true;
      }
      if (moving || l.dirty) {
        const started = performance.now();
        draw(ctx, canvas, l);
        drawTimes.push(performance.now() - started);
        if (drawTimes.length >= 60) {
          canvas.dataset.drawMs = (drawTimes.reduce((a, b) => a + b, 0) / drawTimes.length).toFixed(2);
          drawTimes.length = 0;
        }
        l.dirty = false;
        if (first) {
          first = false;
          setReady(true);
        }
      }
      schedule();
    };
    const schedule = () => {
      if (!raf && onScreen && document.visibilityState === "visible") raf = requestAnimationFrame(frame);
    };
    const wake = () => {
      last = 0;
      l.dirty = true;
      schedule();
    };
    const seen = new IntersectionObserver(([entry]) => {
      onScreen = !!entry?.isIntersecting;
      if (onScreen) wake();
    });
    seen.observe(canvas);
    // Measured on the next frame, as CosmosOverview does, so no resize loop warning.
    const resize = new ResizeObserver(() =>
      requestAnimationFrame(() => {
        const legend = legendRef.current;
        const room = legend ? legend.offsetWidth + 16 : 0;
        // Beside the legend when there is room for both; otherwise the legend sits over the drawing.
        l.inset = legend && canvas.clientWidth - room >= 320 ? room : 0;
        wake();
      }),
    );
    resize.observe(canvas);
    if (legendRef.current) resize.observe(legendRef.current);
    document.addEventListener("visibilitychange", wake);
    const wheel = (ev: WheelEvent) => {
      ev.preventDefault();
      l.target.zoom = clamp(l.target.zoom * Math.exp(-ev.deltaY * 0.0015), ZOOM_MIN, ZOOM_MAX);
      wake();
    };
    canvas.addEventListener("wheel", wheel, { passive: false });
    // For the browser tests only: where an account is on screen. Never in a production build.
    if (import.meta.env.DEV) {
      (canvas as HTMLCanvasElement & { __toScreen?: (id: string) => number[] | null }).__toScreen = (id) => {
        const i = l.scene.index.get(id);
        return i === undefined || !l.proj[i] ? null : [l.proj[i]![0], l.proj[i]![1]];
      };
    }
    wake();
    return () => {
      if (raf) cancelAnimationFrame(raf);
      seen.disconnect();
      resize.disconnect();
      document.removeEventListener("visibilitychange", wake);
      canvas.removeEventListener("wheel", wheel);
    };
  }, [onFail]);

  const at = (e: React.PointerEvent) => {
    const r = canvasRef.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top] as const;
  };
  const isOn = (i: number) => focus === null || scene.nodes[i]?.rings.includes(focus) === true;
  const hit = (x: number, y: number) => pick(live.current.proj, x, y, 14, isOn);

  const reset = () => {
    const l = live.current;
    l.cam = { ...HOME, centre: [...HOME.centre] as Vec3, pan: [...HOME.pan] as [number, number] };
    setFocus(null);
    l.target = { zoom: 1, centre: [0, 0, 0] };
    l.dirty = true;
  };
  const zoomBy = (f: number) => {
    const l = live.current;
    l.target.zoom = clamp(l.target.zoom * f, ZOOM_MIN, ZOOM_MAX);
    l.dirty = true;
  };
  const rotate = (dy: number, dx: number) => {
    const c = live.current.cam;
    c.ry += dy;
    c.rx = clamp(c.rx + dx, -1.3, 1.3);
    live.current.dirty = true;
  };

  const hovered = hover ? scene.nodes[hover.i] : undefined;
  const muted = "text-fg-muted";
  const inNone = scene.nodes.filter((n) => n.rings.length === 0).length;
  const inSeveral = scene.nodes.filter((n) => n.rings.length > 1).length;
  const summary =
    `3D view of supplied candidate rings: ${scene.nodes.length} accounts, ${groups.rings.length} suspected candidate rings` +
    `${groups.snapshotId ? ` from snapshot ${groups.snapshotId}` : ""}, ${inSeveral} accounts in more than one ring, ${inNone} in none. ` +
    "Use the list view to select with the keyboard.";

  return (
    <div className="flex h-full flex-col" data-testid="ring-3d" data-ready={ready} data-snapshot={groups.snapshotId ?? ""}>
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-md bg-[var(--ring3d-bg-2)]">
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={summary}
          title={HINT}
          tabIndex={0}
          className={cn("block h-full w-full touch-none outline-none focus-visible:ring-2 focus-visible:ring-accent", live.current.drag ? "cursor-grabbing" : "cursor-grab")}
          onPointerDown={(e) => {
            const [x, y] = at(e);
            live.current.drag = { x, y, sx: x, sy: y, pan: e.button === 2 || e.shiftKey, moved: false };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            const [x, y] = at(e);
            const l = live.current;
            const d = l.drag;
            if (d) {
              if (Math.hypot(x - d.sx, y - d.sy) > 4) d.moved = true;
              if (d.moved) {
                if (d.pan) l.cam.pan = [l.cam.pan[0] + x - d.x, l.cam.pan[1] + y - d.y];
                else rotate((x - d.x) * 0.008, -(y - d.y) * 0.008);
                setHover(null);
              }
              d.x = x;
              d.y = y;
              l.dirty = true;
              return;
            }
            const i = hit(x, y);
            setHover((h) => (i < 0 ? null : h?.i === i && Math.abs(h.x - x) < 2 && Math.abs(h.y - y) < 2 ? h : { i, x, y }));
          }}
          onPointerUp={(e) => {
            const d = live.current.drag;
            live.current.drag = null;
            if (d && !d.moved && e.button === 0) {
              const [x, y] = at(e);
              const i = hit(x, y);
              const node = scene.nodes[i];
              if (node) useInvestigation.getState().select({ kind: "account", id: node.id });
            }
          }}
          onPointerCancel={() => (live.current.drag = null)}
          onPointerLeave={() => !live.current.drag && setHover(null)}
          onContextMenu={(e) => e.preventDefault()}
          onKeyDown={(e) => {
            const step = 0.12;
            const keys: Record<string, () => void> = {
              ArrowLeft: () => rotate(-step, 0),
              ArrowRight: () => rotate(step, 0),
              ArrowUp: () => rotate(0, -step),
              ArrowDown: () => rotate(0, step),
              "+": () => zoomBy(1.25),
              "=": () => zoomBy(1.25),
              "-": () => zoomBy(1 / 1.25),
              "0": reset,
              Escape: () => setFocus(null),
            };
            const run = keys[e.key];
            if (run) {
              e.preventDefault();
              run();
            }
          }}
        />
        <div className="absolute top-2 right-2 flex gap-1.5">
          <Button size="sm" variant="outline" onClick={() => zoomBy(1.25)}>Zoom in</Button>
          <Button size="sm" variant="outline" onClick={() => zoomBy(1 / 1.25)}>Zoom out</Button>
          <Button size="sm" variant="outline" aria-pressed={!spin} onClick={() => setSpin((s) => !s)}>{spin ? "Pause" : "Spin"}</Button>
          <Button size="sm" variant="outline" onClick={reset}>Reset view</Button>
          <Button size="sm" variant="outline" aria-expanded={showLegend} onClick={() => setShowLegend((v) => !v)}>Legend</Button>
        </div>
        {groups.rings.length === 0 && (
          <p className={cn("pointer-events-none absolute top-2 left-2 rounded px-2 py-1 text-xs", "border border-border bg-surface/85 text-fg-muted")}>
            No candidate rings supplied at this replay time
          </p>
        )}
        {hovered && hover && (
          <div
            className={cn(
              "pointer-events-none absolute z-10 max-w-80 rounded-md border px-2.5 py-2 text-xs shadow-lg",
              "border-border bg-surface/95 text-fg",
            )}
            style={{ left: Math.min(hover.x + 14, (canvasRef.current?.clientWidth ?? 0) - 300), top: hover.y + 14 }}
            aria-hidden="true"
            data-testid="ring-3d-tooltip"
          >
            <div className="font-mono font-semibold">{hovered.id}</div>
            {ringsText(hovered.rings, groups)
              .split("; ")
              .map((line) => <div key={line}>{line}</div>)}
            <div className={muted}>
              {hovered.degree} {hovered.degree === 1 ? "link" : "links"} so far
              {hovered.firstSeen && ` · first seen ${hovered.firstSeen.slice(11, 19)} UTC`}
            </div>
            {hovered.hub && <div className={muted}>Most links in this ring so far (a count, not a judgment)</div>}
          </div>
        )}
      {showLegend && <div
        ref={legendRef}
        className={cn(
          "absolute bottom-2 left-2 flex max-h-[85%] max-w-[60%] flex-col gap-1 overflow-y-auto rounded-lg border p-2 text-[11px] backdrop-blur-sm",
          "border-border bg-surface/85 text-fg",
        )}
        role="group"
        aria-label="Candidate rings"
      >
        {groups.rings.map((r) => (
          <button
            key={r.ringId}
            type="button"
            data-ring={r.ringId}
            data-size={r.size}
            aria-pressed={focus === r.index}
            title={`${r.ringId}: ${focus === r.index ? "show every ring" : "focus this ring"}`}
            onClick={() => setFocus((f) => (f === r.index ? null : r.index))}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-md border px-1.5 py-0.5 text-left",
              focus === r.index ? "border-[#5aa9ff] bg-[#5aa9ff]/15" : "border-transparent hover:border-border",
            )}
          >
            <span className="inline-block size-2.5 shrink-0 rounded-full" style={{ background: css(ringRgb(r.index)), boxShadow: `0 0 6px ${css(ringRgb(r.index))}` }} />
            <span className="font-semibold">{ringLabel(r.index)}</span>
            <span className={cn("ml-auto pl-2 font-mono", muted)}>{r.size}</span>
          </button>
        ))}
        {inSeveral > 0 && (
          <span className="inline-flex items-center gap-1.5 px-1.5">
            <span className={cn("inline-block size-2.5 rounded-full ring-1", light ? "ring-fg" : "ring-white")} style={{ background: css(light ? MULTI_LIGHT : MULTI) }} />
            {MULTI_RING_LABEL}
          </span>
        )}
        <span className={cn("inline-flex items-center gap-1.5 px-1.5", muted)}>
          <span className="inline-block size-2.5 rounded-full" style={{ background: css(light ? GREY_LIGHT : GREY) }} />
          {NO_RING_LABEL}
        </span>
        <span className={cn("max-w-56 px-1.5", muted)}>Suspected, not proven. Colour tells the rings apart only, not risk.</span>
        <span className={cn("max-w-56 px-1.5", muted)}>{HINT}</span>
      </div>}
      </div>
    </div>
  );
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

const sprites = new Map<string, HTMLCanvasElement>();
/**
 * The reference's glowing dot: white core, then the colour, fading out. On a light background
 * a white core would look like a hole, so there the dot is the colour all through. Drawn once per colour.
 */
function sprite(c: Rgb, light: boolean): HTMLCanvasElement {
  const key = `${c.join()}${light ? "l" : "d"}`;
  let s = sprites.get(key);
  if (s) return s;
  s = document.createElement("canvas");
  s.width = s.height = 64;
  const g = s.getContext("2d")!;
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, light ? css(c, 1) : "rgba(255,255,255,1)");
  grad.addColorStop(light ? 0.2 : 0.16, css(c, 1));
  grad.addColorStop(light ? 0.36 : 0.34, css(c, light ? 0.25 : 0.35));
  grad.addColorStop(1, css(c, 0));
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  sprites.set(key, s);
  return s;
}

interface Live {
  inset: number;
  light: boolean;
  bg: [string, string];
  scene: Scene;
  cam: Camera;
  pos: Map<string, Vec3>;
  proj: Point[];
  focus: number | null;
  hover: number;
}

function draw(ctx: CanvasRenderingContext2D, canvas: HTMLCanvasElement, l: Live) {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const { scene, cam, focus, hover, light } = l;
  const bg = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, Math.max(w, h) * 0.7);
  bg.addColorStop(0, l.bg[0]);
  bg.addColorStop(1, l.bg[1]);
  ctx.globalCompositeOperation = "source-over";
  ctx.globalAlpha = 1;
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);
  if (w === 0 || h === 0) return;

  const inset = l.inset;
  const at = (p: Vec3): Point => {
    const q = project(p, cam, w - inset, h, scene.extent);
    return [q[0] + inset, q[1], q[2], q[3]];
  };
  const proj = scene.nodes.map((n) => at(l.pos.get(n.id) ?? n.p));
  l.proj = proj;
  const on = (rings: number[]) => focus === null || rings.includes(focus);
  // Adding light only glows on a dark background; on a light one it would wash out to white.
  ctx.globalCompositeOperation = light ? "source-over" : "lighter";

  // Bubbles: soft, brighter at the rim.
  const labels: { x: number; y: number; ring: number; color: Rgb }[] = [];
  for (const b of scene.bubbles) {
    const q = at(b.c);
    const r = b.r * 1.12 * q[2];
    const a = on([b.ring]) ? 1 : 0.2;
    const g = ctx.createRadialGradient(q[0], q[1], r * 0.1, q[0], q[1], r);
    g.addColorStop(0, css(b.color, (light ? 0.1 : 0.16) * a));
    g.addColorStop(0.85, css(b.color, (light ? 0.05 : 0.09) * a));
    g.addColorStop(1, css(b.color, (light ? 0.22 : 0.2) * a));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(q[0], q[1], r, 0, Math.PI * 2);
    ctx.fill();
    if (light) {
      // A thin rim, since a pale wash alone is faint on a light background.
      ctx.strokeStyle = css(b.color, 0.35 * a);
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    labels.push({ x: q[0], y: q[1] - r, ring: b.ring, color: b.color });
  }

  // Links grouped by style: inside a ring in its colour, the rest pale blue. Each link is its own
  // stroke: one long path of many crossing lines dropped to 15-19 fps at 1,000 accounts on this
  // laptop's Intel graphics, against 60 fps stroked one by one (docs/PERFORMANCE.md).
  const paths = new Map<string, { segments: number[]; style: string; width: number }>();
  const add = (key: string, style: string, width: number, a: Point, b: Point) => {
    let p = paths.get(key);
    if (!p) paths.set(key, (p = { segments: [], style, width }));
    p.segments.push(a[0], a[1], b[0], b[1]);
  };
  for (const link of scene.links) {
    const a = proj[link.a]!, b = proj[link.b]!;
    const na = scene.nodes[link.a]!, nb = scene.nodes[link.b]!;
    const hi = hover >= 0 && (link.a === hover || link.b === hover);
    const visible = on(na.rings) || on(nb.rings);
    const pale = light ? "70, 85, 110" : "165, 190, 230";
    if (hi) add("hi", link.ring === null ? `rgba(${pale}, 0.95)` : css(ringRgb(link.ring), 1), 1.8, a, b);
    else if (link.ring !== null) add(`r${link.ring}${visible}`, css(ringRgb(link.ring), visible ? (light ? 0.5 : 0.42) : light ? 0.08 : 0.07), 0.8, a, b);
    else add(`x${visible}`, `rgba(${pale}, ${visible ? (light ? 0.3 : 0.32) : light ? 0.06 : 0.05})`, 0.9, a, b);
  }
  for (const p of paths.values()) {
    ctx.strokeStyle = p.style;
    ctx.lineWidth = p.width;
    const s = p.segments;
    for (let i = 0; i < s.length; i += 4) {
      ctx.beginPath();
      ctx.moveTo(s[i]!, s[i + 1]!);
      ctx.lineTo(s[i + 2]!, s[i + 3]!);
      ctx.stroke();
    }
  }

  // Accounts, far to near.
  const order = scene.nodes.map((_, i) => i).sort((a, b) => proj[a]![3] - proj[b]![3]);
  const depthSpan = scene.extent * 1.33;
  for (const i of order) {
    const n = scene.nodes[i]!;
    const p = proj[i]!;
    const r = n.size * 3.1 * p[2] * (i === hover ? 1.5 : 1);
    ctx.globalAlpha = (on(n.rings) ? 1 : 0.15) * clamp(0.8 + p[3] / depthSpan, 0.5, 1);
    const c = !light ? n.color : n.color === GREY ? GREY_LIGHT : n.color === MULTI ? MULTI_LIGHT : n.color;
    ctx.drawImage(sprite(c, light), p[0] - r, p[1] - r, r * 2, r * 2);
    if (n.rings.length > 1) {
      // Several rings: a neutral dot with a ring round it, never one ring's colour.
      ctx.strokeStyle = light ? "rgba(20, 26, 38, 0.85)" : "rgba(240, 244, 250, 0.85)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(p[0], p[1], Math.max(4, r * 0.45), 0, Math.PI * 2);
      ctx.stroke();
    }
  }
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = "source-over";

  // Letters on the bubbles, so the colour is never the only way to tell rings apart.
  ctx.font = "600 12px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const t of labels) {
    const text = ringLetter(t.ring);
    const width = ctx.measureText(text).width + 12;
    const y = Math.max(48, t.y - 10); // below the button row
    ctx.globalAlpha = on([t.ring]) ? 1 : 0.35;
    ctx.fillStyle = light ? "rgba(255, 255, 255, 0.9)" : "rgba(5, 11, 22, 0.75)";
    ctx.beginPath();
    ctx.roundRect(t.x - width / 2, y - 9, width, 18, 9);
    ctx.fill();
    ctx.strokeStyle = css(t.color, 0.9);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = light ? "#111823" : "#e8eefb";
    ctx.fillText(text, t.x, y + 0.5);
  }
  ctx.globalAlpha = 1;
}
