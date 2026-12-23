/** 3D candidate-ring view: the scene, the 250-account fixture, and agreement with the 2D colouring. */
import { describe, expect, it } from "vitest";
import candidateRingSchema from "../../../../contracts/schemas/v1/ml/candidate-ring.schema.json";
import scenarioSchema from "../../../../contracts/schemas/v1/simulation/scenario.schema.json";
import snapshotSchema from "../../../../contracts/schemas/v1/domain/snapshot.schema.json";
import transactionSchema from "../../../../contracts/schemas/v1/domain/transaction.schema.json";
import { createClustersSource, isClustersFixture } from "@/mocks/clustersSource";
import { syntheticClusters } from "@/mocks/fixtures/syntheticClusters";
import { candidateRings as demoRings, snapshots as demoSnapshots, transactions as demoTransactions } from "@/mocks/fixtures/syntheticDemo";
import { themes } from "@/styles/tokens";
import { nodeColor } from "@/visualization/graph/nodeStyle";
import { can3d, MAX_3D_ACCOUNTS } from "@/visualization/graph/ring3d/limits";
import { buildScene, GREY, HOME, length, MULTI, pick, project, ringRgb, type Vec3 } from "@/visualization/graph/ring3d/scene";
import { ringGroupsAt, ringLayout, type RingGroups } from "@/visualization/graph/ringGroups";
import { buildGraphVM } from "@/visualization/graph/viewModel";

function follows(record: object, schema: { required: string[]; properties: Record<string, unknown> }) {
  for (const key of schema.required) expect(record, key).toHaveProperty(key);
  for (const key of Object.keys(record)) expect(Object.keys(schema.properties), `extra field ${key}`).toContain(key);
}

const fx = syntheticClusters();
const paused = (asOf: string) => ({ status: "paused" as const, asOf });
const graphAt = (transactions: typeof fx.transactions, asOf: string) => buildGraphVM({ transactions: transactions.filter((t) => t.timestamp <= asOf), riskScores: [] });
const shift = (iso: string, ms: number) => new Date(Date.parse(iso) + ms).toISOString().replace(".000Z", "Z");
const dist = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

describe("synthetic-clusters fixture", () => {
  it("has 250 accounts in four candidate rings and six in none, all labelled synthetic", () => {
    const accounts = new Set(fx.transactions.flatMap((t) => [t.source_account_id, t.destination_account_id]));
    expect(accounts.size).toBe(250);
    expect([...accounts].every((a) => /^SYN-\d{4}$/.test(a))).toBe(true);
    const s3 = fx.candidateRings.filter((r) => r.snapshot_id === "S3");
    expect(s3.map((r) => [r.ring_id, r.account_ids.length])).toEqual([["SYN-G1", 52], ["SYN-G2", 59], ["SYN-G3", 62], ["SYN-G4", 73]]);
    const inRing = new Set(s3.flatMap((r) => r.account_ids));
    expect([...accounts].filter((a) => !inRing.has(a)).sort()).toEqual(["SYN-0245", "SYN-0246", "SYN-0247", "SYN-0248", "SYN-0249", "SYN-0250"]);
    expect(fx.scenario.synthetic).toBe(true);
    expect(fx.candidateRings.every((r) => r.ring_id.startsWith("SYN-"))).toBe(true);
    expect(fx.transactions.every((t) => t.transaction_id.startsWith("SYN-TX-") && Number.isInteger(t.amount_minor) && t.amount_minor > 0)).toBe(true);
  });

  it("follows the contracts and is the same on every run", () => {
    follows(fx.scenario, scenarioSchema);
    fx.snapshots.forEach((s) => follows(s, snapshotSchema));
    fx.transactions.forEach((t) => follows(t, transactionSchema));
    fx.candidateRings.forEach((r) => {
      follows(r, candidateRingSchema);
      expect(new Set(r.account_ids).size).toBe(r.account_ids.length);
    });
    expect(new Set(fx.transactions.map((t) => t.transaction_id)).size).toBe(fx.transactions.length);
    expect(fx.transactions.every((t, i) => i === 0 || fx.transactions[i - 1]!.timestamp <= t.timestamp)).toBe(true);
  });

  it("lists in a ring record only accounts that had a transfer by its snapshot", () => {
    const time = new Map(fx.snapshots.map((s) => [s.snapshot_id, s.as_of]));
    for (const r of fx.candidateRings) {
      const seen = new Set(graphAt(fx.transactions, time.get(r.snapshot_id)!).nodes.map((n) => n.id));
      expect(r.account_ids.filter((a) => !seen.has(a)), `${r.ring_id} ${r.snapshot_id}`).toEqual([]);
    }
  });

  it("is off unless asked for, and its source is labelled synthetic", async () => {
    expect(isClustersFixture("synthetic-clusters")).toBe(true);
    expect(isClustersFixture(undefined)).toBe(false);
    expect(isClustersFixture("synthetic-5000")).toBe(false);
    const source = createClustersSource();
    expect(source.label).toContain("Synthetic");
    expect((await source.listCandidateRings("S1")).map((r) => r.ring_id)).toEqual(["SYN-G1", "SYN-G2"]);
    expect(await source.listRiskScores(["SYN-0001"])).toEqual([]);
  });
});

/** Each account's rings as each view would show them: 2D by its colour and layout, 3D by its scene. */
function viewsAt(transactions: typeof fx.transactions, rings: typeof fx.candidateRings, snapshots: typeof fx.snapshots, asOf: string) {
  const groups = ringGroupsAt(rings, snapshots, paused(asOf));
  const graph = graphAt(transactions, asOf);
  const scene = buildScene(graph, groups);
  const layout = ringLayout(groups, graph.nodes);
  return { groups, graph, scene, layout };
}

describe("2D and 3D show the same rings", () => {
  const cases = [
    { name: "synthetic-clusters", transactions: fx.transactions, rings: fx.candidateRings, snapshots: fx.snapshots },
    { name: "demo", transactions: demoTransactions, rings: demoRings, snapshots: demoSnapshots },
  ];
  for (const c of cases)
    it(`at every snapshot and just before it (${c.name})`, () => {
      for (const s of c.snapshots)
        for (const asOf of [shift(s.as_of, -1000), s.as_of, shift(s.as_of, 60_000)]) {
          const { groups, graph, scene, layout } = viewsAt(c.transactions, c.rings, c.snapshots, asOf);
          // Same rings in both legends.
          expect(scene.bubbles.map((b) => b.ringId)).toEqual(groups.rings.map((r) => r.ringId));
          expect(layout.discs.map((d) => d.ring)).toEqual(groups.rings.map((r) => r.index));
          for (const n of graph.nodes) {
            const rings = groups.of.get(n.id) ?? [];
            expect(scene.nodes[scene.index.get(n.id)!]!.rings).toEqual(rings);
            // One ring: the same colour in 2D and 3D. Several rings or none: each view's neutral and grey.
            const two = nodeColor(n, "cluster", themes.dark, rings);
            const three = scene.nodes[scene.index.get(n.id)!]!.color;
            if (rings.length === 0) expect([two, three]).toEqual([themes.dark.color.unknown, GREY]);
            else if (rings.length > 1) expect([two, three]).toEqual([themes.dark.color.fg, MULTI]);
            else {
              expect(three).toEqual(ringRgb(rings[0]!));
              expect(two).toBe(`#${three.map((v) => v.toString(16).padStart(2, "0")).join("")}`);
            }
          }
        }
    });
});

describe("no ring appears before its snapshot", () => {
  it("synthetic-clusters: rings G3 and G4 wait for S2 and S3", () => {
    const ids = (asOf: string) => viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, asOf).scene.bubbles.map((b) => b.ringId);
    const [s1, s2, s3] = fx.snapshots.map((s) => s.as_of) as [string, string, string];
    expect(ids(shift(s1, -1000))).toEqual([]);
    expect(ids(s1)).toEqual(["SYN-G1", "SYN-G2"]);
    expect(ids(shift(s2, -1000))).toEqual(["SYN-G1", "SYN-G2"]);
    expect(ids(s2)).toEqual(["SYN-G1", "SYN-G2", "SYN-G3"]);
    expect(ids(shift(s3, -1000))).toEqual(["SYN-G1", "SYN-G2", "SYN-G3"]);
    expect(ids(s3)).toEqual(["SYN-G1", "SYN-G2", "SYN-G3", "SYN-G4"]);
  });

  it("before the first snapshot every account is grey and outside every bubble", () => {
    const { scene } = viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, shift(fx.snapshots[0]!.as_of, -1000));
    expect(scene.nodes.length).toBeGreaterThan(50);
    expect(scene.nodes.every((n) => n.color === GREY && n.rings.length === 0)).toBe(true);
  });

  it("draws nothing later than the cursor", () => {
    const asOf = "2026-01-01T09:30:00Z";
    const { scene, graph } = viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, asOf);
    const allowed = new Set(fx.transactions.filter((t) => t.timestamp <= asOf).flatMap((t) => [t.source_account_id, t.destination_account_id]));
    expect(scene.nodes.every((n) => allowed.has(n.id) && (n.firstSeen ?? "") <= asOf)).toBe(true);
    expect(graph.edges.every((e) => e.timestamp <= asOf)).toBe(true);
  });
});

describe("3D scene", () => {
  const { scene, groups } = viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, fx.snapshots[2]!.as_of);

  it("keeps accounts in no ring, and in several rings, outside every bubble", () => {
    for (const n of scene.nodes.filter((x) => x.rings.length !== 1))
      for (const b of scene.bubbles) expect(dist(n.p, b.c), `${n.id} vs ${b.ringId}`).toBeGreaterThan(b.r);
    expect(scene.nodes.filter((n) => n.rings.length > 1).map((n) => n.id)).toEqual(["SYN-0052", "SYN-0172"]);
  });

  it("puts each ring's accounts inside its bubble, the hub at the centre, and keeps bubbles apart", () => {
    for (const n of scene.nodes.filter((x) => x.rings.length === 1)) {
      const b = scene.bubbles.find((x) => x.ring === n.rings[0])!;
      expect(dist(n.p, b.c)).toBeLessThanOrEqual(b.r);
    }
    for (const b of scene.bubbles) expect(scene.nodes.filter((n) => n.hub && n.rings[0] === b.ring).map((n) => n.p)).toEqual([b.c]);
    for (let i = 0; i < scene.bubbles.length; i++)
      for (let j = i + 1; j < scene.bubbles.length; j++) {
        const a = scene.bubbles[i]!, b = scene.bubbles[j]!;
        expect(dist(a.c, b.c)).toBeGreaterThan(a.r + b.r);
      }
  });

  it("gives an account the same place while the snapshot stays the same, whatever else arrives", () => {
    const early = viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, fx.snapshots[1]!.as_of).scene;
    const later = viewsAt(fx.transactions, fx.candidateRings, fx.snapshots, shift(fx.snapshots[2]!.as_of, -60_000)).scene;
    expect(later.nodes.length).toBeGreaterThan(early.nodes.length);
    let compared = 0;
    for (const n of early.nodes) {
      const m = later.nodes[later.index.get(n.id)!]!;
      if (n.hub || m.hub) continue; // a ring's hub is the account with the most links so far, so it can change
      expect(m.p).toEqual(n.p);
      compared++;
    }
    expect(compared).toBeGreaterThan(100);
  });

  it("links inside one ring take its colour; every other link is neutral", () => {
    for (const l of scene.links) {
      const a = scene.nodes[l.a]!.rings, b = scene.nodes[l.b]!.rings;
      const same = a.length === 1 && b.length === 1 && a[0] === b[0];
      expect(l.ring).toBe(same ? a[0] : null);
    }
    expect(scene.links.some((l) => l.ring === null)).toBe(true);
  });

  it("never gives two rings the same colour and letter", () => {
    const many: RingGroups = { snapshotId: "S", total: 12, of: new Map(), rings: Array.from({ length: 12 }, (_, k) => ({ ringId: `R${k}`, index: k, size: 5 })) };
    const s = buildScene({ nodes: [], edges: [] }, many);
    const keys = s.bubbles.map((b) => `${b.color.join()}|${b.ring}`);
    expect(new Set(keys).size).toBe(12);
    expect(new Set(s.bubbles.slice(0, 4).map((b) => b.color.join())).size).toBe(4);
    for (let i = 0; i < s.bubbles.length; i++)
      for (let j = i + 1; j < s.bubbles.length; j++) expect(length([s.bubbles[i]!.c[0] - s.bubbles[j]!.c[0], s.bubbles[i]!.c[1] - s.bubbles[j]!.c[1], s.bubbles[i]!.c[2] - s.bubbles[j]!.c[2]])).toBeGreaterThan(s.bubbles[i]!.r + s.bubbles[j]!.r);
  });

  it("projects and picks the account under the pointer", () => {
    const w = 800, h = 500;
    const pts = scene.nodes.map((n) => project(n.p, HOME, w, h, scene.extent));
    const target = scene.nodes.findIndex((n) => n.hub);
    const [x, y] = pts[target]!;
    expect(pick(pts, x + 2, y - 1)).toBe(target);
    expect(pick(pts, -100, -100)).toBe(-1);
    // A focused ring: accounts outside it cannot be picked.
    const ring = scene.nodes[target]!.rings[0]!;
    expect(pick(pts, x, y, 14, (i) => !scene.nodes[i]!.rings.includes(ring))).not.toBe(target);
    expect(groups.rings.length).toBe(4);
  });

  it("is drawn in 3D only up to the account limit", () => {
    expect(MAX_3D_ACCOUNTS).toBe(1000);
    expect(can3d(250)).toBe(true);
    expect(can3d(1000)).toBe(true);
    expect(can3d(1001)).toBe(false);
  });
});
