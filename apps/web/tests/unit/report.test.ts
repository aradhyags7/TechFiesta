/** The report payload: the synthetic fixture, the fixture source, and the check before it is passed on. */
import { describe, expect, it } from "vitest";
import schema from "../../../../contracts/schemas/v1/investigation/report.schema.json";
import { mockSource } from "@/api/mockSource";
import * as fx from "@/mocks/fixtures/syntheticDemo";
import { checkReport, REPORT_FIELDS } from "@/utils/report";

const valid = {
  schema_version: "1.0.0",
  case_id: "CASE-T",
  evidence_ids: ["EV-1"],
  summary: "Test summary",
  generated_at: "2026-01-01T11:05:00Z",
};

describe("the synthetic report", () => {
  it("exists for CASE-001 only, follows the contract and says only that it is synthetic", async () => {
    expect(fx.reports).toHaveLength(1);
    const r = fx.reports[0]!;
    expect(checkReport(r, "CASE-001")).toEqual({ ok: true, report: r });
    expect(r.summary).toBe("SYNTHETIC fixture report, not produced by the report pipeline");
    expect(r.evidence_ids).toContain("SYN-EV-201");
    expect(await mockSource.getReport("CASE-001")).toEqual(r);
    expect(await mockSource.getReport("CASE-002")).toBeUndefined();
  });
});

describe("checking a report", () => {
  it("uses exactly the contract's fields", () => {
    expect([...REPORT_FIELDS].sort()).toEqual(Object.keys(schema.properties).sort());
    expect([...REPORT_FIELDS].sort()).toEqual([...schema.required].sort());
    expect(schema.additionalProperties).toBe(false);
  });

  it("names every problem and repairs nothing", () => {
    expect(checkReport(valid, "CASE-T").ok).toBe(true);
    expect(checkReport(null, "CASE-T")).toEqual({ ok: false, problems: ["not an object"] });
    const { summary: _s, ...noSummary } = valid;
    expect(checkReport(noSummary, "CASE-T")).toEqual({ ok: false, problems: ["summary is missing"] });
    expect(checkReport({ ...valid, summary: "" }, "CASE-T")).toEqual({ ok: false, problems: ["summary is empty"] });
    expect(checkReport({ ...valid, generated_at: "2026-01-01T11:05:00+05:30" }, "CASE-T")).toEqual({ ok: false, problems: ["generated_at is not a UTC time"] });
    expect(checkReport({ ...valid, evidence_ids: ["EV-1", "EV-1"] }, "CASE-T")).toEqual({ ok: false, problems: ["evidence_ids has duplicates"] });
    expect(checkReport({ ...valid, score: 0.9 }, "CASE-T")).toEqual({ ok: false, problems: ["score is not allowed"] });
    expect(checkReport(valid, "CASE-OTHER")).toEqual({ ok: false, problems: ["case_id is CASE-T, not CASE-OTHER"] });
    expect(checkReport({ ...valid, schema_version: "2.0.0", evidence_ids: "EV-1" }, "CASE-T")).toEqual({
      ok: false,
      problems: ["schema_version is not 1.0.0", "evidence_ids is not a list of IDs"],
    });
  });
});
