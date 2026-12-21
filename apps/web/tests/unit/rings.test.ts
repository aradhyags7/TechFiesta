import { describe, expect, it } from "vitest";
import schema from "../../../../contracts/schemas/v1/ml/candidate-ring.schema.json";
import { accountRoles, candidateRings, cases, snapshots, timelines, transactions } from "@/mocks/fixtures/syntheticDemo";
import { LATEST, ringAsOf } from "@/utils/rings";

const at = (time: string, id = "SYN-C1", rings = candidateRings) =>
  ringAsOf([id], rings, snapshots, { status: "paused", asOf: `2026-01-01T${time}Z` })?.score;

describe("ringAsOf", () => {
  it("shows nothing before the first record, then the newest one reached", () => {
    expect(at("10:15:00")).toBeUndefined();
    expect(at("10:39:59")).toBeUndefined();
    expect(at("10:40:00")).toBe(0.64);
    expect(at("10:59:59")).toBe(0.64);
    expect(at("11:00:00")).toBe(0.87);
    expect(at("10:40:00", "SYN-C2")).toBe(0.46);
  });

  it("shows the latest record with no replay, but not once play is pressed", () => {
    expect(ringAsOf(["SYN-C1"], candidateRings, snapshots, LATEST)?.snapshot_id).toBe("S3");
    expect(ringAsOf(["SYN-C1"], candidateRings, snapshots, { status: "playing", asOf: null })).toBeUndefined();
  });

  it("does not guess when snapshot times are unknown", () => {
    expect(at("11:00:00", "SYN-C1", [{ ...candidateRings[0]!, snapshot_id: "S9" }])).toBeUndefined();
    expect(ringAsOf(["SYN-C1"], candidateRings, [], LATEST)).toBeUndefined();
    expect(ringAsOf(["SYN-C1"], [candidateRings[0]!], [], LATEST)?.snapshot_id).toBe("S2"); // the only one there is
  });
});

describe("synthetic rings", () => {
  it("follow the contract and say they are synthetic", () => {
    for (const r of candidateRings) {
      expect(Object.keys(r).sort()).toEqual([...schema.required].sort());
      expect(r.ring_id).toMatch(/^SYN-/);
      expect(r.score).toBeGreaterThanOrEqual(0);
      expect(r.score).toBeLessThanOrEqual(1);
    }
    expect(new Set(candidateRings.map((r) => `${r.ring_id}@${r.snapshot_id}`)).size).toBe(candidateRings.length);
  });

  it("have earlier records with lower scores, and only accounts already active", () => {
    for (const id of ["SYN-C1", "SYN-C2"]) expect(at("10:40:00", id)!).toBeLessThan(at("11:00:00", id)!);
    const time = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
    for (const r of candidateRings) {
      const active = new Set(
        transactions
          .filter((t) => t.timestamp <= time.get(r.snapshot_id)!)
          .flatMap((t) => [t.source_account_id, t.destination_account_id]),
      );
      expect(r.account_ids.filter((a) => !active.has(a)), `${r.ring_id}@${r.snapshot_id}`).toEqual([]);
    }
  });

  it("are what cases, roles and timelines point to", () => {
    const known = new Set(candidateRings.map((r) => r.ring_id));
    const used = [...cases.flatMap((c) => c.ring_ids), ...accountRoles.map((r) => r.ring_id), ...timelines.map((t) => t.ring_id)];
    expect(used.filter((id) => !known.has(id))).toEqual([]);
  });
});
