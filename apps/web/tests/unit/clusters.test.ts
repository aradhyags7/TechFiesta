/** Clusters drawn in cluster mode: found from the loaded transfers, for colour only. */
import { describe, expect, it } from "vitest";
import { clusterLayout, clusterName, findClusters, MIN_CLUSTER } from "@/visualization/graph/clusters";
import { themes } from "@/styles/tokens";

/** Small deterministic PRNG, so the generated graphs are the same on every run. */
function prng(seed: number) {
  return () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32);
}

/** `groups` dense groups of `size` accounts with a few transfers between groups. */
function planted(groups: number, size: number, pIn: number, pOut: number, seed = 7) {
  const rand = prng(seed);
  const nodes = Array.from({ length: groups * size }, (_, i) => ({ id: `A${String(i).padStart(6, "0")}`, degree: 0 }));
  const edges: { id: string; source: string; target: string }[] = [];
  for (let i = 0; i < nodes.length; i++)
    for (let j = i + 1; j < nodes.length; j++) {
      const same = Math.floor(i / size) === Math.floor(j / size);
      if (rand() < (same ? pIn : pOut)) edges.push({ id: `T${edges.length}`, source: nodes[i]!.id, target: nodes[j]!.id });
    }
  return { nodes, edges, groupOf: (id: string) => Math.floor(Number(id.slice(1)) / size) };
}

describe("clusters", () => {
  it("finds planted groups, numbered by size, the same on every run", () => {
    const g = planted(6, 40, 0.25, 0.003);
    const a = findClusters(g as never);
    expect(findClusters(g as never)).toEqual(a);
    expect(a.sizes.length).toBe(6);
    for (let k = 1; k < a.sizes.length; k++) expect(a.sizes[k]!).toBeLessThanOrEqual(a.sizes[k - 1]!);
    // Each planted group lands in one cluster.
    for (let grp = 0; grp < 6; grp++) {
      const found = new Set(g.nodes.filter((n) => g.groupOf(n.id) === grp).map((n) => a.of.get(n.id)));
      expect(found.size).toBe(1);
    }
  });

  it("leaves groups under the minimum size out, so they are drawn neutral", () => {
    const nodes = ["A", "B", "C", "D", "E"].map((id) => ({ id, degree: 0 }));
    const edges = [
      { id: "1", source: "A", target: "B" },
      { id: "2", source: "B", target: "C" },
      { id: "3", source: "C", target: "A" },
      { id: "4", source: "D", target: "E" },
    ];
    const c = findClusters({ nodes, edges } as never);
    expect(c.sizes).toEqual([3]);
    expect(c.of.get("D")).toBeUndefined();
    expect(MIN_CLUSTER).toBe(3);
    expect(themes.dark.clusterColor(undefined)).toBe(themes.dark.color.unknown);
  });

  it("gives every cluster its own colour, also past the eight palette slots", () => {
    for (const t of Object.values(themes)) {
      const colours = Array.from({ length: 30 }, (_, k) => t.clusterColor(k));
      expect(new Set(colours).size).toBe(30);
      expect(colours.slice(0, 8)).toEqual([...t.categoricalPalette]);
      for (const c of colours) expect(c).toMatch(/^#[0-9a-f]{6}$/);
    }
  });

  it("handles a large graph in reasonable time", () => {
    const rand = prng(11);
    const n = 20_000;
    const nodes = Array.from({ length: n }, (_, i) => ({ id: `N${i}`, degree: 0 }));
    const edges = Array.from({ length: 80_000 }, (_, i) => {
      const a = Math.floor(rand() * n);
      // Mostly within a block of 200 accounts, some anywhere.
      const b = rand() < 0.9 ? Math.floor(a / 200) * 200 + Math.floor(rand() * 200) : Math.floor(rand() * n);
      return { id: `T${i}`, source: `N${a}`, target: `N${b}` };
    });
    const started = performance.now();
    const c = findClusters({ nodes, edges } as never);
    const ms = performance.now() - started;
    expect(c.sizes.length).toBeGreaterThan(20);
    expect(ms).toBeLessThan(5000);
  });
});

describe("cluster layout", () => {
  it("names clusters A..Z, then AA", () => {
    expect([0, 1, 25, 26, 27, 701, 702].map(clusterName)).toEqual(["A", "B", "Z", "AA", "AB", "ZZ", "AAA"]);
  });

  it("places every account, puts each hub at its disc's centre and keeps discs apart", () => {
    const g = planted(5, 30, 0.3, 0.004);
    const nodes = g.nodes.map((n) => ({ ...n, degree: g.edges.filter((e) => e.source === n.id || e.target === n.id).length }));
    const c = findClusters(g as never);
    const { positions, discs } = clusterLayout(c, nodes);
    expect(positions.size).toBe(nodes.length);
    expect(discs.length).toBe(c.sizes.length);
    for (const d of discs) expect(positions.get(d.hub)).toEqual([d.x, d.y]);
    for (let i = 0; i < discs.length; i++)
      for (let j = i + 1; j < discs.length; j++) {
        const a = discs[i]!, b = discs[j]!;
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(a.r + b.r);
      }
    expect(clusterLayout(c, nodes)).toEqual({ positions, discs });
  });
});
