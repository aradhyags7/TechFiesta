/**
 * Aegis: one card per bystander assessment of the run, with exactly the
 * supplied fields (exposure, run, evidence, review_required). Exposure is not
 * involvement, and every card says so.
 */
import type { BystanderAssessment } from "@/api/generated/contracts";
import { Missing } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { cn } from "@/utils/cn";
import { formatMinor } from "@/utils/money";
import { EvidenceList } from "./EvidenceList";

export const EXPOSURE_IS_NOT_INVOLVEMENT = "Exposure is not involvement. It does not show that this account took part.";

export function ExposurePanel({ assessments }: { assessments: BystanderAssessment[] }) {
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  return (
    <ul className="space-y-2" aria-label="Bystander assessments">
      {assessments.map((b) => {
        const selected = isSelected(selection, "account", b.account_id);
        return (
          <li key={`${b.run_id}/${b.account_id}`} className={cn("rounded border p-2 text-xs", selected ? "border-accent" : "border-bystander/40")}>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <button
                type="button"
                aria-pressed={selected}
                className="rounded px-1 font-mono text-sm hover:bg-surface-2"
                onClick={() => select({ kind: "account", id: b.account_id })}
              >
                Account {b.account_id}
              </button>
              {b.review_required && <span className="rounded border border-bystander/60 px-1.5 py-0.5 text-[11px] text-bystander">Review required</span>}
            </div>
            <dl className="grid grid-cols-[88px_1fr] gap-x-2 gap-y-0.5">
              <dt className="text-fg-muted">Exposure</dt>
              <dd className="font-mono">{formatMinor(b.exposure_minor, b.currency)}</dd>
              <dt className="text-fg-muted">Run</dt>
              <dd className="font-mono">{b.run_id}</dd>
              <dt className="text-fg-muted">Reasons</dt>
              <dd><Missing what="None supplied (awaiting Mayur, H-011)" /></dd>
            </dl>
            <p className="mt-1.5 mb-1 text-fg-muted">Evidence</p>
            <EvidenceList ids={b.evidence_ids} />
            <p className="mt-1.5 font-medium text-fg">{EXPOSURE_IS_NOT_INVOLVEMENT}</p>
          </li>
        );
      })}
    </ul>
  );
}
