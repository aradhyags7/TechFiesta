/**
 * Checks an investigation/report payload before the workstation passes it to
 * the report view. Mirrors contracts/schemas/v1/investigation/report.schema.json
 * (tests/unit/report.test.tsx compares them). Says what is wrong; never repairs.
 */
import type { Report } from "@/api/generated/contracts";

export type CheckedReport = { ok: true; report: Report } | { ok: false; problems: string[] };

const FIELDS = ["schema_version", "case_id", "evidence_ids", "summary", "generated_at"] as const;
export const REPORT_FIELDS: readonly string[] = FIELDS;

const nonEmpty = (v: unknown): v is string => typeof v === "string" && v.length > 0;

export function checkReport(payload: unknown, caseId: string): CheckedReport {
  if (typeof payload !== "object" || payload === null || Array.isArray(payload)) return { ok: false, problems: ["not an object"] };
  const r = payload as Record<string, unknown>;
  const problems: string[] = [];
  for (const k of FIELDS) if (!(k in r)) problems.push(`${k} is missing`);
  for (const k of Object.keys(r)) if (!(FIELDS as readonly string[]).includes(k)) problems.push(`${k} is not allowed`);
  if ("schema_version" in r && r.schema_version !== "1.0.0") problems.push("schema_version is not 1.0.0");
  if ("case_id" in r) {
    if (!nonEmpty(r.case_id)) problems.push("case_id is empty");
    else if (r.case_id !== caseId) problems.push(`case_id is ${r.case_id}, not ${caseId}`);
  }
  if ("evidence_ids" in r) {
    const ids = r.evidence_ids;
    if (!Array.isArray(ids) || !ids.every(nonEmpty)) problems.push("evidence_ids is not a list of IDs");
    else if (new Set(ids).size !== ids.length) problems.push("evidence_ids has duplicates");
  }
  if ("summary" in r && !nonEmpty(r.summary)) problems.push("summary is empty");
  if ("generated_at" in r) {
    const t = r.generated_at;
    if (typeof t !== "string" || !t.endsWith("Z") || Number.isNaN(Date.parse(t))) problems.push("generated_at is not a UTC time");
  }
  return problems.length > 0 ? { ok: false, problems } : { ok: true, report: payload as Report };
}
