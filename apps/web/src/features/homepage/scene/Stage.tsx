/**
 * The 3D stage: a react-three-fiber canvas around the site model, the camera path,
 * hover and selection, and the leader notes. Loaded on its own after the page text.
 * Selection is local to the homepage: nothing here touches the workstation stores.
 */
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { FOCUS, NOTES, type Key } from "../content";
import { accountById, inr, observed, roleLabel, scoreLabel } from "../data";
import type { Focus } from "../sections/Sections";
import { buildSite, type Site } from "./site";
import { blackFrame, clamp, ease, finite, frameDelta, keyAt, lerp, sceneProgress, type PageMetrics } from "./motion";

export interface StageProps {
  active: boolean;
  focus: Focus;
  selected: string | null;
  metrics: () => PageMetrics;
  onPick: (id: string | null) => void;
  onLive: () => void;
  onFail: () => void;
  onLight: (night: number, sceneColour: string) => void;
}

const GL = { antialias: true, powerPreference: "high-performance" as const, toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 0.95 };
const SHADOWS = { enabled: true, type: THREE.PCFShadowMap, autoUpdate: false };
const CAMERA = { fov: 24, near: 1, far: 140, position: [0, 27, 0] as [number, number, number] };
const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

interface Overlay { tags: HTMLDivElement | null; leaders: SVGSVGElement | null; tip: HTMLDivElement | null; stage: HTMLElement | null }

function Driver({ props, overlay }: { props: StageProps; overlay: React.RefObject<Overlay> }) {
  const { gl, camera, size, setDpr } = useThree();
  const site = useRef<Site | null>(null);
  const live = useRef(props);
  live.current = props;
  const m = useRef({ first: true, qs: 0, last: 0, slow: 0, dpr: Math.min(window.devicePixelRatio || 1, 1.5), C: [0, 0, 0, 0, 0, 0, 0, 0] as Key, dragX: 0, dragV: 0, down: null as null | { x: number; x0: number; moved: boolean }, hover: null as string | null, mouse: null as null | [number, number], frames: 0, errors: 0, dark: 0, px: new Uint8Array(12), tagKey: "", tagWidths: [] as number[], focusKey: {} as Record<string, number[]> });

  useEffect(() => {
    const s = buildSite(gl);
    site.current = s;
    const lost = (e: Event) => {
      e.preventDefault();
      live.current.onFail();
    };
    gl.domElement.addEventListener("webglcontextlost", lost);
    return () => {
      gl.domElement.removeEventListener("webglcontextlost", lost);
      site.current = null;
      s.dispose();
    };
  }, [gl]);

  // Hover, drag to turn, click to select. Ignores the page's own controls and solid sections.
  useEffect(() => {
    const st = m.current;
    const inert = (e: PointerEvent) => (e.target as Element | null)?.closest?.("button,a,.sh-solid,.sh-card");
    const screen = (id: string): [number, number] => {
      const s = site.current!, n = s.nodes[id]!;
      const v = new THREE.Vector3(n.x, n.y + n.h * (n.core ? n.core.scale.y : 1) * 0.9, n.z).project(camera);
      return [((v.x + 1) / 2) * window.innerWidth, ((1 - v.y) / 2) * window.innerHeight];
    };
    const pick = (x: number, y: number) => {
      if (!site.current) return null;
      let best = 22, hit: string | null = null;
      for (const id in site.current.nodes) {
        const [px, py] = screen(id);
        const d = Math.hypot(px - x, py - y) + (site.current.nodes[id]!.bg ? 6 : 0);
        if (d < best) [best, hit] = [d, id];
      }
      return hit;
    };
    const tip = () => {
      const t = overlay.current.tip;
      if (!t) return;
      const id = st.hover;
      if (!id || !st.mouse || id === live.current.selected) {
        t.hidden = true;
        return;
      }
      const a = accountById[id];
      t.textContent = a
        ? `Account ${id}, ${roleLabel(a).toLowerCase()}. Supplied score ${scoreLabel(a).toLowerCase()}. ${inr(observed(id, "in") + observed(id, "out"))} in and out.`
        : "Background account, illustrative";
      t.hidden = false;
      t.style.transform = `translate(${Math.min(st.mouse[0] + 16, window.innerWidth - 250)}px,${Math.max(8, st.mouse[1] - 58)}px)`;
    };
    const move = (e: PointerEvent) => {
      st.mouse = [e.clientX, e.clientY];
      if (st.down) {
        const dx = e.clientX - st.down.x;
        if (Math.abs(e.clientX - st.down.x0) > 5) st.down.moved = true;
        if (st.down.moved) {
          st.dragX -= dx * 0.004;
          st.dragV = -dx * 0.0012;
        }
        st.down.x = e.clientX;
      }
      const h = inert(e) || e.pointerType === "touch" || !live.current.active ? null : pick(e.clientX, e.clientY);
      if (h !== st.hover) {
        st.hover = h;
        document.body.style.cursor = h ? "pointer" : "";
      }
      tip();
    };
    const down = (e: PointerEvent) => {
      if (!inert(e) && e.button === 0) st.down = { x: e.clientX, x0: e.clientX, moved: false };
    };
    const up = (e: PointerEvent) => {
      const d = st.down;
      st.down = null;
      if (!d || d.moved || !live.current.active) return;
      live.current.onPick(pick(e.clientX, e.clientY));
    };
    const cancel = () => (st.down = null);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerdown", down);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerdown", down);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      document.body.style.cursor = "";
    };
  }, [camera, overlay]);

  // A frame that throws is retried from a clean camera; if frames keep failing, or keep
  // coming out black, the page swaps to the still image rather than show an empty scene.
  useFrame(() => {
    const st = m.current;
    try {
      frame();
      st.errors = 0;
    } catch (err) {
      st.first = true;
      if (++st.errors === 4) {
        console.warn("3D scene failed repeatedly, showing the still image.", err);
        live.current.onFail();
      }
    }
  }, 1);

  /** Samples three pixels of the frame just drawn, every few seconds (a read stalls the GPU); two black samples in a row end the scene. */
  function checkBlack(W: number, H: number) {
    const st = m.current, c = gl.getContext(), b = gl.domElement;
    const w = b.width, h = b.height;
    if (!w || !h || !W || !H) return;
    [[2, 2], [w >> 1, h >> 1], [w - 3, h - 3]].forEach(([x, y], i) => c.readPixels(x!, y!, 1, 1, c.RGBA, c.UNSIGNED_BYTE, st.px.subarray(i * 4, i * 4 + 4)));
    st.dark = blackFrame(st.px) ? st.dark + 1 : 0;
    if (st.dark === 2) {
      console.warn("3D scene drew black frames, showing the still image.");
      live.current.onFail();
    }
  }

  function frame() {
    const s = site.current, st = m.current, p = live.current;
    if (!s) return;
    // The page clock, not the renderer's: the renderer restarts its clock from 0 whenever the scene pauses.
    const now = performance.now();
    // Easing follows real time, so a slow machine reaches each stop as quickly as a fast one.
    const dt = frameDelta(now, st.last);
    if (st.last && now - st.last > 30 && ++st.slow > 40 && st.dpr > 0.75) {
      st.dpr = Math.max(0.75, st.dpr - 0.25);
      st.slow = 0;
      setDpr(st.dpr);
    } else if (now - st.last < 22 && st.slow) st.slow -= 0.5;
    st.last = now;
    const still = reduced();
    const q = sceneProgress(p.metrics());
    if ((q === 5 && st.qs < 4.5) || (q <= 4 && st.qs > 4.5)) st.first = true;
    st.qs = st.first || still || !Number.isFinite(st.qs) ? q : lerp(st.qs, q, ease(dt, 150));
    s.pose(st.qs);
    p.onLight(s.state.night, "#" + (s.scene.background as THREE.Color).getHexString());

    const W = size.width, H = size.height, narrow = W < 760;
    const g: Key = [...keyAt(st.qs)];
    const focus = p.focus;
    if (focus) {
      let f: [number, number, number, number, number, number] | undefined = FOCUS[focus as keyof typeof FOCUS];
      if (!f) {
        const n = Object.values(s.nodes).find((x) => x.com === focus);
        f = n ? [0.5, 0.42, 11, n.x, 1.4, n.z] : undefined;
      }
      if (f) [g[0], g[1], g[2], g[3], g[4], g[5], g[6], g[7]] = [...f, narrow ? 0 : -0.12, 0];
    }
    const sel = p.selected && s.nodes[p.selected];
    if (sel) {
      g[3] = lerp(g[3], sel.x, 0.75);
      g[4] = lerp(g[4], sel.y, 0.6);
      g[5] = lerp(g[5], sel.z, 0.75);
      g[2] *= 0.86;
      if (!narrow) g[6] = 0;
    }
    if (narrow) {
      g[2] *= focus ? 1.5 : 1.62;
      g[6] = 0;
      g[7] = st.qs < 0.6 || st.qs > 4.5 ? -0.12 : -0.2;
    } else g[2] *= Math.max(1, 1.5 / (W / H));
    if (!st.down) {
      st.dragX += st.dragV;
      st.dragV *= 0.93;
      if (!focus) st.dragX *= 0.995;
    }
    st.dragX = finite(st.dragX, 0);
    st.dragV = finite(st.dragV, 0);
    const e = still || st.first || !st.C.every(Number.isFinite) ? 1 : ease(dt, 260);
    for (let j = 0; j < 8; j++) st.C[j] = finite(lerp(st.C[j]!, g[j]!, e), g[j]!);
    st.first = false;
    const C = st.C;
    const az = finite(C[0] + st.dragX + (still ? 0 : Math.sin(now / 9000) * 0.07), C[0]), el = C[1], d = C[2];
    const cam = camera as THREE.PerspectiveCamera;
    cam.position.set(C[3] + Math.sin(az) * Math.cos(el) * d, C[4] + Math.sin(el) * d, C[5] + Math.cos(az) * Math.cos(el) * d);
    cam.lookAt(C[3], C[4], C[5]);
    cam.setViewOffset(W, H, -C[6] * W, -C[7] * H, W, H);
    cam.updateMatrixWorld();

    s.emphasise(focus, st.hover || p.selected, still ? 1 : ease(dt, 220));
    if (s.state.bake > 0) {
      gl.shadowMap.needsUpdate = true;
      s.state.bake--;
    }
    gl.render(s.scene, cam);
    st.frames++;
    if (st.frames % 240 === 30) checkBlack(W, H);
    if (st.frames === 2) p.onLive();
    const stage = overlay.current.stage;
    if (stage) {
      stage.dataset.frames = String(st.frames);
      stage.dataset.azimuth = az.toFixed(5);
    }
    notes(s, st, cam, W, H, narrow, !!(focus || p.selected));
  }

  /** Leader notes for the nearest scroll stop, fading between stops. */
  function notes(s: Site, st: typeof m.current, cam: THREE.Camera, W: number, H: number, narrow: boolean, quiet: boolean) {
    const { tags, leaders } = overlay.current;
    if (!tags || !leaders) return;
    const i = Math.round(st.qs), near = 1 - clamp((Math.abs(st.qs - i) - 0.12) / 0.2);
    const ns = quiet ? [] : NOTES[Math.min(5, i)] ?? [];
    const key = `${i}-${ns.length}-${narrow}`;
    if (key !== st.tagKey) {
      st.tagKey = key;
      tags.replaceChildren(...ns.map((n) => {
        const el = document.createElement("div");
        el.textContent = narrow ? n[1].split("\n")[0] ?? n[1] : n[1];
        if (n[2] < 0) el.className = "r";
        return el;
      }));
      leaders.innerHTML = ns.map(() => "<line/><circle r='3'/>").join("");
      st.tagWidths = Array.from(tags.children, (c) => (c as HTMLElement).offsetWidth + 12);
    }
    const op = ns.length ? near : 0;
    tags.style.opacity = leaders.style.opacity = String(op);
    if (!op) return;
    ns.forEach((n, j) => {
      const node = s.nodes[n[0]]!;
      const v = new THREE.Vector3(node.x, node.y + node.h * (node.core ? node.core.scale.y : 1) * 0.9, node.z).project(cam);
      const x = ((v.x + 1) / 2) * W, y = ((1 - v.y) / 2) * H;
      const k = narrow ? 0.5 : 1, X = x + n[2] * k, Y = y + n[3] * k;
      const el = tags.children[j] as HTMLElement, w = st.tagWidths[j] ?? 0;
      const Z = n[2] < 0 ? Math.max(w, X) : Math.min(W - w, X);
      const l = leaders.children[j * 2]!, c = leaders.children[j * 2 + 1]!;
      l.setAttribute("x1", String(x));
      l.setAttribute("y1", String(y));
      l.setAttribute("x2", String(Z));
      l.setAttribute("y2", String(Y));
      c.setAttribute("cx", String(x));
      c.setAttribute("cy", String(y));
      el.style.transform = `translate(${Z + (n[2] < 0 ? -6 : 6)}px,${Y}px) translate(${n[2] < 0 ? "-100%" : "0"},-50%)`;
    });
  }
  return null;
}

export default function Stage(props: StageProps) {
  const overlay = useRef<Overlay>({ tags: null, leaders: null, tip: null, stage: null });
  return (
    <>
      <Canvas
        frameloop={props.active ? "always" : "never"}
        dpr={[1, 1.5]}
        gl={GL}
        shadows={SHADOWS}
        camera={CAMERA}
        style={{ position: "absolute", inset: 0 }}
        onCreated={({ gl }) => {
          overlay.current.stage = gl.domElement.closest(".sh-stage");
          overlay.current.tip = document.getElementById("sh-tip") as HTMLDivElement | null;
        }}
      >
        <Driver props={props} overlay={overlay} />
      </Canvas>
      <svg className="sh-leaders" ref={(el) => void (overlay.current.leaders = el)} />
      <div className="sh-tags" ref={(el) => void (overlay.current.tags = el)} />
    </>
  );
}

