/**
 * Evidence of a case. Clicking an ID selects it, which highlights its transfers
 * wherever they are shown. IDs that do not resolve stay in the list and say so.
 */
import { useEvidence } from "@/api/queries";
import { Missing } from "@/components/feedback/Provenance";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { cn } from "@/utils/cn";
import { resolveRefs } from "@/utils/references";
import { formatUtc } from "@/utils/time";

export function EvidenceList({ ids }: { ids: string[] }) {
  const evidence = useEvidence(ids);
  const asOf = useReplayCursor();
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  if (ids.length === 0) return <p className="text-xs"><Missing what="No evidence listed" /></p>;
  if (evidence.isLoading) return <p className="text-xs text-fg-muted">Loading evidence…</p>;
  const { resolved } = resolveRefs(ids, evidence.data, (e) => e.evidence_id);
  const byId = new Map(resolved.map((e) => [e.evidence_id, e]));
  return (
    <ul className="space-y-1 font-mono text-xs" aria-label="Evidence">
      {ids.map((id) => {
        const e = byId.get(id);
        if (!e) return <li key={id} className="px-1.5 py-0.5 text-review">{id} · {evidence.isError ? "could not be loaded" : "unresolved reference"}</li>;
        if (asOf && e.observed_at > asOf) return <li key={id} className="px-1.5 py-0.5 text-fg-muted">{id} · after the replay time</li>;
        const selected = isSelected(selection, "evidence", id);
        return (
          <li key={id}>
            <button
              type="button"
              aria-pressed={selected}
              onClick={() => select(selected ? { kind: "none" } : { kind: "evidence", id })}
              className={cn("w-full rounded px-1.5 py-0.5 text-left hover:bg-surface-2", selected && "bg-accent/10 text-accent")}
            >
              {id} · {e.transaction_ids.length} {e.transaction_ids.length === 1 ? "transfer" : "transfers"} · {formatUtc(e.observed_at)}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
