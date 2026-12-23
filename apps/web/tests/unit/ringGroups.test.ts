/** Ring colouring: supplied candidate rings at the replay cursor, never worked out in the browser. */
import { describe, expect, it } from "vitest";
import type { CandidateRing, Snapshot } from "@/api/generated/contracts";
import { candidateRings, snapshots } from "@/mocks/fixtures/syntheticDemo";
import { themes } from "@/styles/tokens";
import { ringColor } from "@/visualization/graph/nodeStyle";
import { ringHex, ringRgb } from "@/visualization/graph/ringPalette";
import { NO_RING_LABEL, ringGroupsAt, ringKey, ringLabel, ringLayout, ringLetter, ringsText } from "@/visualization/graph/ringGroups";

const V = "1.0.0" as const;
const at = (asOf: string | null) => ({ status: "paused" as const, asOf });
const IDLE = { status: "idle" as const, asOf: null };
const snap = (snapshot_id: string, as_of: string): Snapshot => ({ schema_version: V, snapshot_id, graph_id: "G", as_of });
const ring = (ring_id: string, snapshot_id: string, account_ids: string[]): CandidateRing => ({ schema_version: V, ring_id, snapshot_id, account_ids, score: 0.5 });

describe("ringGroupsAt (demo fixture)", () => {
  it("shows no ring before its snapshot is reached", () => {
    for (const t of ["2026-01-01T09:00:00Z", "2026-01-01T10:15:00Z", "2026-01-01T10:39:59Z"]) {
      const g = ringGroupsAt(candidateRings, snapshots, at(t));
      expect(g.snapshotId).toBeNull();
      expect(g.rings).toEqual([]);
      expect(g.of.size).toBe(0);
    }
  });

  it("reads the newest snapshot at or before the cursor", () => {
    const s2 = ringGroupsAt(candidateRings, snapshots, at("2026-01-01T10:40:00Z"));
    expect(s2.snapshotId).toBe("S2");
    expect(s2.of.get("B")).toEqual([0]);
    expect(s2.of.has("F")).toBe(false); // F joins SYN-C1 only in S3
    expect(s2.of.get("Y1")).toEqual([1]);
    const s3 = ringGroupsAt(candidateRings, snapshots, at("2026-01-01T11:30:00Z"));
    expect(s3.snapshotId).toBe("S3");
    expect(s3.of.get("F")).toEqual([0]);
    expect(s3.rings.map((r) => [r.ringId, r.index, r.size])).toEqual([["SYN-C1", 0, 5], ["SYN-C2", 1, 3]]);
  });

  it("with no replay running reads the newest snapshot; a replay with no time yet reaches none", () => {
    expect(ringGroupsAt(candidateRings, snapshots, IDLE).snapshotId).toBe("S3");
    expect(ringGroupsAt(candidateRings, snapshots, { status: "playing", asOf: null }).snapshotId).toBeNull();
  });
});

describe("ringGroupsAt (rules)", () => {
  const snaps = [snap("S1", "2026-01-01T10:00:00Z"), snap("S2", "2026-01-01T11:00:00Z")];

  it("keeps a ring's number, so its letter and colour, for the whole replay", () => {
    // R-B is only in S1, R-A only in S2: numbers come from every record, not from those reached.
    const rings = [ring("R-B", "S1", ["x", "y", "z"]), ring("R-A", "S2", ["p", "q", "r"]), ring("R-C", "S2", ["x", "y", "z"])];
    const early = ringGroupsAt(rings, snaps, at("2026-01-01T10:30:00Z"));
    const late = ringGroupsAt(rings, snaps, at("2026-01-01T11:30:00Z"));
    expect(early.rings).toEqual([{ ringId: "R-B", index: 1, size: 3 }]);
    expect(late.rings.map((r) => [r.ringId, r.index])).toEqual([["R-A", 0], ["R-C", 2]]);
  });

  it("orders ring IDs by number, so SYN-G10 comes after SYN-G9", () => {
    const rings = ["SYN-G10", "SYN-G9", "SYN-G1"].map((id) => ring(id, "S1", [id]));
    expect(ringGroupsAt(rings, snaps, IDLE).rings.map((r) => r.ringId)).toEqual(["SYN-G1", "SYN-G9", "SYN-G10"]);
  });

  it("keeps every ring of an account in several, and lists them all on hover", () => {
    const g = ringGroupsAt([ring("R1", "S1", ["a", "b", "both"]), ring("R2", "S1", ["both", "c"])], snaps, IDLE);
    expect(g.of.get("both")).toEqual([0, 1]);
    expect(ringKey(g.of.get("both"))).toBe("multi");
    expect(ringKey(g.of.get("a"))).toBe(0);
    expect(ringKey(g.of.get("nobody"))).toBeUndefined();
    expect(ringsText(g.of.get("both"), g)).toBe("Candidate ring A (suspected) · R1; Candidate ring B (suspected) · R2");
    expect(ringsText(undefined, g)).toBe(NO_RING_LABEL);
  });

  it("never guesses at a snapshot whose time is unknown", () => {
    expect(ringGroupsAt([ring("R1", "S9", ["a"])], snaps, IDLE).snapshotId).toBeNull();
  });
});

describe("ring names and colours", () => {
  it("letters never repeat, so a reused colour always comes with another letter", () => {
    expect([0, 1, 25, 26, 27, 701, 702].map(ringLetter)).toEqual(["A", "B", "Z", "AA", "AB", "ZZ", "AAA"]);
    const letters = Array.from({ length: 1000 }, (_, k) => ringLetter(k));
    expect(new Set(letters).size).toBe(1000);
    expect(ringLabel(0)).toBe("Candidate ring A (suspected)");
  });

  it("several rings get a neutral colour, none gets grey, one gets its ring's colour", () => {
    for (const t of [themes.light, themes.dark]) {
      expect(ringColor(t, [0, 2])).toBe(t.color.fg);
      expect(ringColor(t, undefined)).toBe(t.color.unknown);
      expect(ringColor(t, [])).toBe(t.color.unknown);
      expect(ringColor(t, [3])).toBe(ringHex(3));
      expect(t.color.fg).not.toBe(t.color.unknown);
    }
  });

  it("a ring has the 3D view's colour in 2D, in both themes", () => {
    const hex = (c: readonly number[]) => `#${c.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
    // The look reference's four colours (cluster-3d-reference.html), in order.
    expect([0, 1, 2, 3].map((k) => ringColor(themes.dark, [k]))).toEqual(["#28b4ff", "#b45aff", "#ff8c32", "#3cdc6e"]);
    for (let k = 0; k < 12; k++)
      for (const t of [themes.light, themes.dark]) expect(ringColor(t, [k])).toBe(hex(ringRgb(k)));
  });
});

describe("ringLayout", () => {
  const snaps = [snap("S1", "2026-01-01T10:00:00Z")];
  const rings = Array.from({ length: 5 }, (_, k) => ring(`R${k}`, "S1", Array.from({ length: 20 + k * 3 }, (_, i) => `R${k}-${i}`)));
  rings[0]!.account_ids.push("R1-0"); // one account in two rings
  const groups = ringGroupsAt(rings, snaps, IDLE);
  const nodes = [...new Set(rings.flatMap((r) => r.account_ids)), "loner-1", "loner-2"].map((id, i) => ({ id, degree: i % 7 }));

  it("places every account, puts each hub at its disc's centre and keeps discs apart", () => {
    const { positions, discs } = ringLayout(groups, nodes);
    expect(positions.size).toBe(nodes.length);
    expect(discs.map((d) => d.ring)).toEqual([0, 1, 2, 3, 4]); // accounts in several rings or none get no halo
    for (const d of discs) expect(positions.get(d.hub)).toEqual([d.x, d.y]);
    for (let i = 0; i < discs.length; i++)
      for (let j = i + 1; j < discs.length; j++) {
        const a = discs[i]!, b = discs[j]!;
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(a.r + b.r);
      }
    expect(ringLayout(groups, nodes)).toEqual({ positions, discs });
  });

  it("keeps accounts in no ring and in several rings out of every halo", () => {
    const { positions, discs } = ringLayout(groups, nodes);
    for (const id of ["loner-1", "loner-2", "R1-0"]) {
      const [x, y] = positions.get(id)!;
      for (const d of discs) expect(Math.hypot(x - d.x, y - d.y)).toBeGreaterThan(d.r);
    }
  });
});
