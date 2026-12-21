/**
 * Right-hand context inspector. Reads the shared selection and shows ONLY
 * supplied values, with explicit "Unavailable" for anything missing.
 */
import { X } from "lucide-react";
import { useInvestigation } from "@/stores/investigation";
import {
  useAccountRoles,
  useBystanders,
  useCase,
  useEvidence,
  useFlowAllocations,
  useRiskScores,
  useTransactions,
} from "@/api/queries";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import { resolveRefs } from "@/utils/references";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { scoresAsOf } from "@/visualization/graph/viewModel";
import { Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { roleStyle } from "@/styles/tokens";
import { Button } from "@/components/ui/button";
import { cn } from "@/utils/cn";

/** `title` lets the drawer supply its own (Radix) heading element. */
export function ContextInspector({ onClose, className, title }: { onClose: () => void; className?: string; title?: React.ReactNode }) {
  const { selection, ringId, snapshotId, runId } = useInvestigation();
  return (
    <aside className={cn("flex h-full shrink-0 flex-col bg-surface", className)} aria-label="Context inspector">
      <header className="flex items-center justify-between border-b border-border px-3 py-2">
        {title ?? <h2 className="text-xs font-semibold uppercase tracking-wider text-fg-muted">Inspector</h2>}
        <Button variant="ghost" size="icon" aria-label="Close inspector" onClick={onClose}>
          <X />
        </Button>
      </header>
      <div className="min-h-0 flex-1 space-y-4 overflow-auto p-3 text-sm">
        <Context ringId={ringId} snapshotId={snapshotId} runId={runId} />
        {selection.kind === "none" && <p className="text-fg-muted">Select an account, transaction or case.</p>}
        {selection.kind === "account" && <AccountDetail id={selection.id} />}
        {selection.kind === "transaction" && <TransactionDetail id={selection.id} />}
        {selection.kind === "case" && <CaseDetail id={selection.id} />}
      </div>
    </aside>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 py-0.5">
      <span className="text-fg-muted">{k}</span>
      <span className="text-right font-mono">{v}</span>
    </div>
  );
}

function Context({ ringId, snapshotId, runId }: { ringId: string | null; snapshotId: string | null; runId: string | null }) {
  return (
    <div className="rounded border border-border p-2 text-xs">
      <Row k="Ring" v={ringId ?? <Missing what="None" />} />
      <Row k="Snapshot" v={snapshotId ?? <Missing what="None" />} />
      <Row k="Run" v={runId ?? <Missing what="None" />} />
    </div>
  );
}

function AccountDetail({ id }: { id: string }) {
  const { ringId, snapshotId, runId } = useInvestigation();
  // The same rule as the graph: the latest score at the replay cursor, never a later one.
  const risk = scoresAsOf(useRiskScores([id]).data, useReplayCursor())[0];
  const role = useAccountRoles(ringId, snapshotId).data?.find((r) => r.account_id === id);
  const bystander = useBystanders(runId).data?.find((b) => b.account_id === id);
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">Account {id}</h3>
      <div>
        <Row k="Risk score" v={risk ? risk.score.toFixed(2) : <Missing />} />
        <Row k="Model" v={risk?.model_version ?? <Missing />} />
        <Row k="As of" v={risk ? formatUtc(risk.as_of) : <Missing />} />
      </div>
      <div>
        <div className="mb-1 flex items-center gap-2">
          <ProvenanceBadge kind="predicted">Predicted role</ProvenanceBadge>
        </div>
        <Row k="Role" v={role ? `${roleStyle[role.role].glyph} ${roleStyle[role.role].label}` : <Missing />} />
        <Row k="Confidence" v={role ? role.confidence.toFixed(2) : <Missing />} />
      </div>
      {bystander && (
        <div className="rounded border border-bystander/40 p-2">
          <p className="mb-1 text-xs text-bystander">Aegis: review required</p>
          <Row k="Exposure" v={formatMinor(bystander.exposure_minor, bystander.currency)} />
          <Row k="Evidence" v={bystander.evidence_ids.join(", ")} />
          <p className="mt-1 text-[11px] text-fg-muted">Exposure is not a score of involvement.</p>
        </div>
      )}
    </div>
  );
}

function TransactionDetail({ id }: { id: string }) {
  const { runId } = useInvestigation();
  const t = useTransactions().data?.find((x) => x.transaction_id === id);
  const alloc = useFlowAllocations(runId).data?.find((a) => a.transaction_id === id);
  if (!t) return <Missing what={`Transaction ${id} not loaded`} />;
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">{t.transaction_id}</h3>
      <Row k="From → To" v={`${t.source_account_id} → ${t.destination_account_id}`} />
      <Row k="Time" v={formatUtc(t.timestamp, { withDate: true })} />
      <Row k="Channel" v={t.channel ?? <Missing />} />
      <div className="rounded border border-border p-2">
        <div className="mb-1"><ProvenanceBadge kind="observed" /></div>
        <Row k="Amount" v={formatMinor(t.amount_minor, t.currency)} />
      </div>
      <div className="rounded border border-border p-2">
        <div className="mb-1"><ProvenanceBadge kind="attributed" /></div>
        <Row k="Amount" v={alloc ? formatMinor(alloc.amount_minor, alloc.currency) : <Missing what={runId ? "No allocation in run" : "No run selected"} />} />
        <Row k="Allocation" v={alloc?.allocation_id ?? <Missing what="—" />} />
      </div>
    </div>
  );
}

function CaseDetail({ id }: { id: string }) {
  const c = useCase(id).data;
  const ev = useEvidence(c?.evidence_ids ?? []);
  const { resolved, missing } = resolveRefs(c?.evidence_ids ?? [], ev.data, (e) => e.evidence_id);
  if (!c) return <Missing what={`Case ${id} not loaded`} />;
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">{c.case_id}</h3>
      <Row k="Status" v={c.status} />
      <Row k="Rings" v={c.ring_ids.join(", ")} />
      <div>
        <p className="mb-1 text-xs text-fg-muted">Evidence</p>
        <ul className="space-y-1 font-mono text-xs">
          {resolved.map((e) => (
            <li key={e.evidence_id}>{e.evidence_id} · {e.transaction_ids.length} tx · {formatUtc(e.observed_at)}</li>
          ))}
          {missing.map((m) => (
            <li key={m} className="text-review">{m} · unresolved reference</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
