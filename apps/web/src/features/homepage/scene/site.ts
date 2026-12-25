/**
 * The carved site model, built once. Hill levels follow the money moved inside each
 * hill; each core band is one transfer; copper arcs are traced transfers into the
 * candidate ring. Geometries and materials are shared where shapes repeat, pins are
 * instanced, and dispose() frees everything.
 */
import * as THREE from "three";
import { accountById, accounts, transfers, transfersOf, type Kind } from "../data";
import { BACKGROUND_LEVELS, DAY, HILL_SHAPE, NIGHT, PLAN, hillLevels, type HillId } from "../content";
import { backgroundSite } from "./background";
import { clamp, lerp, nightAt, coreRiseAt } from "./motion";

type Mat = { q: THREE.MeshStandardMaterial; c: THREE.Color; com: string; kd: string; n: number };
export interface SiteNode { id: string; x: number; z: number; y: number; com: string; h: number; core: THREE.Group | null; bg: boolean }
export interface SiteEdge { from: string; to: string; mesh: THREE.Mesh; mat: THREE.Material }

const PAL = { bg: "#a7ab9b", ghost: "#a3a797", ivory: "#f2eee3", copper: "#94553a", bronze: "#6b5a47", sage: "#66765e", steel: "#4d5249", hi: "#111111" };
const BASE: Record<string, [number, number]> = { ivory: [0.78, 0], copper: [0.4, 0.5], bronze: [0.46, 0.5], sage: [0.7, 0.1], steel: [0.4, 0.75], plate: [0.88, 0], ground: [0.88, 0] };
const STEP = 0.17;
const wid = (a: number) => 0.011 + 0.034 * clamp((Math.log10(a) - 3) / 2.7);

/** Soft studio light for reflections: a few bright cards around the model. */
function studio(renderer: THREE.WebGLRenderer) {
  const s = new THREE.Scene();
  s.background = new THREE.Color("#8d8a85");
  const g = new THREE.PlaneGeometry(1, 1);
  const parts: THREE.Material[] = [];
  const card = (x: number, y: number, z: number, w: number, h: number, i: number) => {
    const m = new THREE.MeshBasicMaterial({ color: new THREE.Color(i, i * 0.97, i * 0.92), side: THREE.DoubleSide });
    parts.push(m);
    const o = new THREE.Mesh(g, m);
    o.scale.set(w, h, 1);
    o.position.set(x, y, z);
    o.lookAt(0, 0, 0);
    s.add(o);
  };
  card(-8, 6, 4, 7, 9, 7);
  card(9, 3, -2, 3, 10, 4);
  card(0, 10, 0, 9, 5, 3);
  card(2, 1, 10, 12, 2, 1.6);
  const p = new THREE.PMREMGenerator(renderer);
  const tex = p.fromScene(s, 0.03).texture;
  p.dispose();
  g.dispose();
  parts.forEach((m) => m.dispose());
  return tex;
}

export function buildSite(renderer: THREE.WebGLRenderer) {
  const scene = new THREE.Scene();
  const root = new THREE.Group();
  scene.add(root);
  scene.background = new THREE.Color(PAL.bg);
  scene.fog = new THREE.Fog(PAL.bg, 30, 62);
  const env = studio(renderer);
  scene.environment = env;
  scene.environmentIntensity = 0.6;

  const geos: THREE.BufferGeometry[] = [];
  const keep = <G extends THREE.BufferGeometry>(g: G) => (geos.push(g), g);
  const mats: Mat[] = [];
  const cache: Record<string, THREE.MeshStandardMaterial> = {};
  const mat = (kd: string, com: string, col?: string) => {
    const id = kd + "|" + com + "|" + (col ?? "");
    if (cache[id]) return cache[id];
    const [r, m] = BASE[kd] ?? [0.8, 0];
    const c = new THREE.Color(col ?? PAL[kd as keyof typeof PAL]);
    const q = new THREE.MeshStandardMaterial({ color: c.clone(), roughness: r, metalness: m });
    mats.push({ q, c, com, kd, n: 0 });
    return (cache[id] = q);
  };
  const ghost = new THREE.Color(PAL.ghost);
  const hi = new THREE.MeshStandardMaterial({ color: PAL.hi, roughness: 0.5 });
  const add = (g: THREE.BufferGeometry, m: THREE.Material, parent: THREE.Object3D, x = 0, y = 0, z = 0) => {
    const o = new THREE.Mesh(g, m);
    o.position.set(x, y, z);
    o.castShadow = o.receiveShadow = true;
    parent.add(o);
    return o;
  };

  const sun = new THREE.DirectionalLight("#fffaf3", 3.5);
  sun.position.set(-13, 9.5, -7);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.radius = 5;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.03;
  Object.assign(sun.shadow.camera, { left: -13, right: 13, top: 13, bottom: -13, near: 1, far: 50 });
  root.add(sun);

  const floorMat = new THREE.MeshStandardMaterial({ color: "#9da191", roughness: 0.95 });
  const floor = new THREE.Mesh(keep(new THREE.PlaneGeometry(220, 220)), floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -1;
  floor.receiveShadow = true;
  root.add(floor);

  // Hills: the named ones from the fixture's money, the background ones illustrative.
  const land = mat("ground", "", "#b9bbab");
  const cen: [string, number, number, number, number, number][] = (Object.keys(HILL_SHAPE) as HillId[]).map((h) => [h, HILL_SHAPE[h][0], HILL_SHAPE[h][1], HILL_SHAPE[h][2], hillLevels(h), HILL_SHAPE[h][3]]);
  const bgCentres: [number, number][] = [[-4.5, 3.1], [0.3, 4.1], [4.7, 2.5], [-0.9, -4.5], [7.3, 0.3], [-7.6, 1.4]];
  bgCentres.forEach((c, i) => cen.push([`g${i}`, c[0], c[1], 2.1, BACKGROUND_LEVELS[i] ?? 3, 0.82]));
  const hills: { x: number; z: number; r: number; sq: number; ph: number; y: number }[] = [];
  cen.forEach(([, x, z, r, n, sq], si) => {
    const ph = si * 1.7;
    for (let i = 0; i < n; i++) hills.push({ x, z, r: r * (1 - (0.86 * i) / n), sq, ph: ph + i * 0.13, y: (i + 1) * STEP });
  });
  const rad = (h: (typeof hills)[number], a: number) => h.r * (1 + 0.1 * Math.sin(2 * a + h.ph) + 0.06 * Math.sin(3 * a - h.ph * 2) + 0.03 * Math.sin(5 * a + h.ph));
  const height = (x: number, z: number) =>
    hills.reduce((m, h) => {
      const dx = x - h.x, dz = (z - h.z) / h.sq;
      return Math.hypot(dx, dz) < rad(h, Math.atan2(dz, dx)) ? Math.max(m, h.y) : m;
    }, 0);
  add(keep(new THREE.BoxGeometry(23, 1, 14.5)), land, root, 0, -0.5, 0);
  hills.forEach((h) => {
    const sh = new THREE.Shape(Array.from({ length: 120 }, (_, i) => {
      const a = (i / 120) * Math.PI * 2, r = rad(h, a);
      return new THREE.Vector2(h.x + Math.cos(a) * r, -(h.z + Math.sin(a) * r * h.sq));
    }));
    const g = keep(new THREE.ExtrudeGeometry(sh, { depth: STEP, bevelEnabled: false, curveSegments: 1 }));
    g.rotateX(-Math.PI / 2);
    add(g, land, root, 0, h.y - STEP, 0);
  });

  // Accounts: named ones from the fixture, then the seeded background.
  const named = accounts.filter((a) => PLAN[a.id]);
  const bg = backgroundSite(named.map((a) => ({ x: PLAN[a.id]![0], z: PLAN[a.id]![1] })));
  const nodes: Record<string, SiteNode> = {};
  const pinGeo = keep(new THREE.CylinderGeometry(1, 1, 1, 20));
  const bandGeo = keep(new THREE.CylinderGeometry(1, 1, 1, 36));
  const discGeo = keep(new THREE.CylinderGeometry(1, 1, 1, 28));
  const pins: Record<string, { x: number; y: number; z: number; r: number }[]> = {};
  const cores: THREE.Group[] = [];
  const LIGHTER: Record<Exclude<Kind, "ivory">, string> = { copper: "#b5795d", sage: "#76846d", bronze: "#8d765a" };

  named.forEach((a) => {
    const [x, z, com] = PLAN[a.id]!;
    const y = height(x, z);
    if (a.kind === "ivory") {
      (pins[com] ??= []).push({ x, y, z, r: 0.13 });
      nodes[a.id] = { id: a.id, x, z, y, com, h: 0.2, core: null, bg: false };
      return;
    }
    const g = new THREE.Group();
    g.position.set(x, y, z);
    root.add(g);
    const r = a.kind === "sage" ? 0.17 : a.kind === "copper" ? 0.27 : 0.21;
    let yy = 0;
    const own = transfersOf(a.id);
    own.forEach((t, i) => {
      const h = 0.12 + Math.sqrt(t.rupees / 500000) * 0.85;
      const band = add(bandGeo, i % 2 ? mat(a.kind, com, LIGHTER[a.kind as Exclude<Kind, "ivory">]) : mat(a.kind, com), g, 0, yy + h / 2, 0);
      band.scale.set(r, h - 0.035, r);
      if (i < own.length - 1) add(discGeo, mat("plate", com, "#e6e1d3"), g, 0, yy + h, 0).scale.set(r * 0.9, 0.04, r * 0.9);
      yy += h;
    });
    cores.push(g);
    nodes[a.id] = { id: a.id, x, z, y, com, h: yy, core: g, bg: false };
  });
  bg.nodes.forEach((n) => {
    const y = height(n.x, n.z), com = `g${n.group}`;
    (pins[com] ??= []).push({ x: n.x, y, z: n.z, r: 0.09 });
    nodes[n.id] = { id: n.id, x: n.x, z: n.z, y, com, h: 0.2, core: null, bg: true };
  });
  const m4 = new THREE.Matrix4();
  for (const [com, list] of Object.entries(pins)) {
    const inst = new THREE.InstancedMesh(pinGeo, mat("ivory", com), list.length);
    list.forEach((p, i) => inst.setMatrixAt(i, m4.compose(new THREE.Vector3(p.x, p.y + 0.1, p.z), new THREE.Quaternion(), new THREE.Vector3(p.r, 0.2, p.r))));
    inst.castShadow = inst.receiveShadow = true;
    root.add(inst);
  }

  // Arcs: one per transfer. Copper only for traced transfers into the candidate ring.
  const edges: SiteEdge[] = [];
  const arc = (from: string, to: string, radius: number, m: THREE.Material) => {
    const a = nodes[from]!, b = nodes[to]!;
    const d = Math.hypot(a.x - b.x, a.z - b.z), k = 0.35 + d * 0.13;
    const pts = Array.from({ length: 17 }, (_, i) => {
      const t = i / 16;
      return new THREE.Vector3(lerp(a.x, b.x, t), lerp(a.y, b.y, t) + 0.1 + Math.sin(Math.PI * t) * k, lerp(a.z, b.z, t));
    });
    const mesh = add(keep(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 24, radius, 6)), m, root);
    edges.push({ from, to, mesh, mat: m });
  };
  transfers.forEach((t) => arc(t.from, t.to, t.tracedIntoRing ? wid(t.rupees) * 0.95 : 0.016, t.tracedIntoRing ? mat("copper", "c1") : mat("steel", nodes[t.from]!.com)));
  bg.links.forEach((l) => arc(l.from, l.to, 0.009, mat("steel", nodes[l.from]!.com)));

  const day = DAY.map((c) => new THREE.Color(c)), night = NIGHT.map((c) => new THREE.Color(c));
  const state = { night: -1, rise: -1, bake: 3 };
  /** Sets light and core height for a scene position; returns true when shadows must be redrawn. */
  const pose = (q: number) => {
    const d = nightAt(q);
    if (d !== state.night) {
      state.night = d;
      const mix = (o: THREE.Color, i: number) => o.lerpColors(day[i]!, night[i]!, d);
      mix(scene.background as THREE.Color, 0);
      (scene.fog as THREE.Fog).color.copy(scene.background as THREE.Color);
      mix(floorMat.color, 1);
      mix(ghost, 2);
      mats.forEach((m) => (m.kd === "ground" ? mix(m.c, 3) : m.kd === "steel" && mix(m.c, 4)));
      sun.intensity = lerp(3.5, 2.5, d);
      scene.environmentIntensity = lerp(0.6, 0.42, d);
      hi.color.set(d > 0.5 ? "#ffffff" : "#111111");
    }
    const v = coreRiseAt(q);
    if (v !== state.rise) {
      state.rise = v;
      cores.forEach((c) => (c.scale.y = v));
      state.bake = 2;
    }
  };

  let active: string | null | undefined;
  /** Fades other communities toward stone and marks the active account's arcs. */
  const emphasise = (focus: string, act: string | null, ease: number) => {
    const t = Number.isFinite(ease) ? clamp(ease) : 1;
    mats.forEach((m) => {
      const w = m.com && focus && m.com !== focus ? 0.86 : 0;
      // A material that ever went non-finite would stay black for good: snap it back.
      m.n = Number.isFinite(m.n) ? lerp(m.n, w, t) : w;
      m.q.color.lerpColors(m.c, ghost, m.n);
    });
    if (act !== active) {
      active = act;
      edges.forEach((e) => (e.mesh.material = act && (e.from === act || e.to === act) ? hi : e.mat));
    }
  };

  const dispose = () => {
    geos.forEach((g) => g.dispose());
    mats.forEach((m) => m.q.dispose());
    floorMat.dispose();
    hi.dispose();
    env.dispose();
    root.traverse((o) => o instanceof THREE.InstancedMesh && o.dispose());
    scene.clear();
  };

  return { scene, nodes, pose, emphasise, dispose, state, isNamed: (id: string) => !!accountById[id] };
}
export type Site = ReturnType<typeof buildSite>;
