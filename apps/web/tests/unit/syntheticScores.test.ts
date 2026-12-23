import { describe, expect, it } from "vitest";
import schema from "../../../../contracts/schemas/v1/ml/risk-score.schema.json";
import { riskScores, transactions } from "@/mocks/fixtures/syntheticDemo";
import { generateSyntheticNetwork } from "@/mocks/fixtures/syntheticNetwork";
import { scoresAsOf } from "@/visualization/graph/viewModel";

const at = (time: string) =>
  Object.fromEntries(scoresAsOf(riskScores, `2026-01-01T${time}:00Z`).map((s) => [s.account_id, s.score]));

describe("synthetic risk scores", () => {
  it("follow the risk-score contract", () => {
    for (const s of [...riskScores, ...generateSyntheticNetwork(60).riskScores]) {
      // The schema is closed and every field is required, so the keys must match exactly.
      expect(Object.keys(s).sort()).toEqual([...schema.required].sort());
      expect(s.schema_version).toBe(schema.properties.schema_version.const);
      expect(s.score).toBeGreaterThanOrEqual(schema.properties.score.minimum);
      expect(s.score).toBeLessThanOrEqual(schema.properties.score.maximum);
      expect(s.as_of).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
    }
    expect(new Set(riskScores.map((s) => s.score_id)).size).toBe(riskScores.length);
  });

  it("say they are synthetic in the ID and the model version", () => {
    for (const s of [...riskScores, ...generateSyntheticNetwork(60).riskScores]) {
      expect(s.score_id).toMatch(/^SYN-/);
      expect(s.model_version).toMatch(/^synthetic-/);
    }
  });

  it("never score an account before its first transaction", () => {
    for (const s of riskScores) {
      const active = transactions.some(
        (t) => t.timestamp <= s.as_of && [t.source_account_id, t.destination_account_id].includes(s.account_id),
      );
      expect(active, `${s.account_id} at ${s.as_of}`).toBe(true);
    }
  });

  it("change during a replay and go back when seeking backwards", () => {
    expect(at("10:00")).toEqual({});
    expect(at("10:20")).toEqual({ B: 0.55, C: 0.3, D: 0.32 });
    expect(at("10:58")).toMatchObject({ B: 0.88, E: 0.84, M: 0.26 });
    expect(at("11:00")).toMatchObject({ B: 0.91, E: 0.88, M: 0.22 });
  });
});
