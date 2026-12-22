/**
 * Right-hand context inspector. Reads the shared selection and shows ONLY
 * supplied values, with explicit "Unavailable" for anything missing.
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { X } from "lucide-react";
import { useLocation } from "react-router";
import { useCounterfactuals } from "@/api/mutations";
import { useInvestigation } from "@/stores/investigation";
import { useAccountRoles, useAfceResult, useBystanders, useCase, useEvidence, useFlowAllocations, useRiskScores } from "@/api/queries";
import { formatMinor } from "@/utils/money";
import { isSelected } from "@/stores/investigation";
import { formatUtc } from "@/utils/time";
import { resolveRefs } from "@/utils/references";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { scoresAsOf } from "@/visualization/graph/viewModel";
import { Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { noRoleStyle, roleStyle } from "@/styles/tokens";
import { accountsWithRole, type RoleKey } from "@/utils/roleCounts";
import { EvidenceList } from "./EvidenceList";
import { Button } from "@/components/ui/button";
import { cn } from "@/utils/cn";

/** `title` lets the drawer supply its own (Radix) heading element. */
export function ContextInspector({ onClose, className, title }: { onClose: () => void; className?: string; title?: React.ReactNode }) {
  const selection = useInvestigation((s) => s.selection);
  return (
    <aside className={cn("flex h-full shrink-0 flex-col bg-surface", className)} aria-label="Context inspector">
      <header className="flex items-center justify-between border-b border-border px-3 py-2">
        {title ?? <h2 className="text-xs font-semibold uppercase tracking-wider text-fg-muted">Inspector</h2>}
        <Button variant="ghost" size="icon" aria-label="Close inspector" onClick={onClose}>
          <X />
        </Button>
      </header>
      <div className="min-h-0 flex-1 space-y-4 overflow-auto p-3 text-sm">
        <Context />
        {selection.kind === "none" && <p className="text-fg-muted">Select an account, transaction, allocation, role or case.</p>}
        {selection.kind === "account" && <AccountDetail id={selection.id} />}
        {selection.kind === "transaction" && <TransactionDetail id={selection.id} />}
        {selection.kind === "evidence" && <EvidenceDetail id={selection.id} />}
        {selection.kind === "allocation" && <AllocationDetail id={selection.id} />}
        {selection.kind === "case" && <CaseDetail id={selection.id} />}
        {selection.kind === "role" && <RoleDetail role={selection.id} />}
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

/** A record still on its way is not a missing one. */
const absent = (isLoading: boolean, what?: string) => <Missing what={isLoading ? "Loading…" : what} />;

/** Why a ring has no snapshot: not reached yet, or no snapshot times to tell. */
const noSnapshot = (ringId: string | null, snapshotsFailed: boolean) => (!ringId ? "None" : snapshotsFailed ? "Unavailable" : "Not reached yet");

function Context() {
  const { caseId, ringId, snapshotId, runId, runIsLater, snapshotsFailed } = useCaseAtCursor();
  return (
    <div className="rounded border border-border p-2 text-xs">
      <Row k="Ring" v={ringId ?? <Missing what="None" />} />
      <Row k="Snapshot" v={snapshotId ?? <span className="inline-flex items-center gap-2"><Missing what={noSnapshot(ringId, snapshotsFailed)} />{ringId && snapshotsFailed && <SnapshotsRetry />}</span>} />
      {/* Same rule as the top bar: an open case whose run is unknown shows Unavailable. */}
      <Row k="Run" v={runId ?? <Missing what={runIsLater ? "After the replay time" : caseId ? "Unavailable" : "None"} />} />
    </div>
  );
}

function AccountDetail({ id }: { id: string }) {
  const { ringId, snapshotId, runId, asOf, isLoading } = useCaseAtCursor();
  // The same rule as the graph: the latest score at the replay cursor, never a later one.
  const scores = useRiskScores([id]);
  const risk = scoresAsOf(scores.data, asOf)[0];
  const roles = useAccountRoles(ringId, snapshotId);
  const role = roles.data?.find((r) => r.account_id === id);
  const bystanders = useBystanders(runId);
  const bystander = bystanders.data?.find((b) => b.account_id === id);
  const noScore = absent(scores.isLoading);
  const noRole = absent(isLoading || roles.isLoading);
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">Account {id}</h3>
      <div>
        <Row k="Risk score" v={risk ? risk.score.toFixed(2) : noScore} />
        <Row k="Model" v={risk?.model_version ?? noScore} />
        <Row k="As of" v={risk ? formatUtc(risk.as_of) : noScore} />
      </div>
      <div>
        <div className="mb-1 flex items-center gap-2">
          <ProvenanceBadge kind="predicted">Predicted role</ProvenanceBadge>
        </div>
        <Row k="Role" v={role ? `${roleStyle[role.role].glyph} ${roleStyle[role.role].label}` : noRole} />
        <Row k="Confidence" v={role ? role.confidence.toFixed(2) : noRole} />
      </div>
      <ScenarioNote id={id} />
      {bystanders.isLoading && <Missing what="Loading bystander review…" />}
      {bystander && (
        <div className="rounded border border-bystander/40 p-2">
          <p className="mb-1 text-xs text-bystander">Aegis: review required</p>
          <Row k="Exposure" v={formatMinor(bystander.exposure_minor, bystander.currency)} />
          <EvidenceList ids={bystander.evidence_ids} />
          <p className="mt-1 text-[11px] text-fg-muted">Exposure is not involvement. It does not show that this account took part.</p>
        </div>
      )}
    </div>
  );
}

/**
 * Prism only: what the shown scenario's result says about this account. Only
 * for a result on the run the baseline shows, and only the supplied lists.
 */
function ScenarioNote({ id }: { id: string }) {
  const onPrism = useLocation().pathname === "/prism";
  const caseId = useInvestigation((s) => s.caseId);
  const scenarioId = useInvestigation((s) => s.scenarioId);
  const { runId } = useCaseAtCursor();
  const scenario = useCounterfactuals(caseId).find((s) => s.request.scenario_id === scenarioId);
  const outcome = scenario?.outcome;
  if (!onPrism || !scenario || outcome?.kind !== "result" || scenario.request.run_id !== runId) return null;
  const excluded = scenario.request.excluded_account_ids.includes(id);
  const affected = outcome.result.affected_account_ids.includes(id);
  return (
    <div className="space-y-1 rounded border border-dashed border-simulated p-2">
      <ProvenanceBadge kind="simulated">Hypothetical · simulated · synthetic</ProvenanceBadge>
      <Row k="Scenario" v={scenario.request.scenario_id} />
      <Row k="Simulated run" v={outcome.result.simulated_run_id} />
      <Row k="In this scenario" v={excluded ? (affected ? "Excluded, listed as affected" : "Excluded") : affected ? "Listed as affected" : "Not listed"} />
      <p className="text-[11px] text-fg-muted">The score and role above are the baseline's. The counterfactual result supplies none.</p>
    </div>
  );
}

function TransactionDetail({ id }: { id: string }) {
  const { runId, runIsLater } = useCaseAtCursor();
  const { query, visible } = useVisibleTransactions();
  const t = visible.find((x) => x.transaction_id === id);
  const allocations = useFlowAllocations(runId);
  const select = useInvestigation((s) => s.select);
  const named = allocations.data?.filter((a) => a.transaction_id === id) ?? [];
  const alloc = named.length === 1 && named[0]!.currency === t?.currency ? named[0] : undefined;
  if (!t) {
    if (query.isLoading) return absent(true);
    const isLater = query.data?.some((x) => x.transaction_id === id);
    return <Missing what={`Transaction ${id} ${isLater ? "is after the replay time" : "not loaded"}`} />;
  }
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
        {named.length > 1 ? (
          <>
            <p className="text-xs text-review">{named.length} allocations in run {runId}. They may be alternative hypotheses, so they are not added up.</p>
            <ul className="mt-1 space-y-0.5 font-mono text-xs">
              {named.map((a) => (
                <li key={a.allocation_id}>
                  <button type="button" className="flex w-full justify-between rounded px-1.5 py-0.5 hover:bg-surface-2" onClick={() => select({ kind: "allocation", id: a.allocation_id })}>
                    <span>{a.allocation_id}</span>
                    <span>{formatMinor(a.amount_minor, a.currency)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <>
            <Row
              k="Amount"
              v={alloc ? formatMinor(alloc.amount_minor, alloc.currency) : named.length === 1 ? <Missing what={`In ${named[0]!.currency}, not ${t.currency}`} /> : absent(allocations.isLoading, runId ? "No allocation in run" : runIsLater ? "Run is after the replay time" : "No run selected")}
            />
            <Row
              k="Allocation"
              v={named[0] ? <button type="button" className="underline decoration-dotted hover:text-accent" onClick={() => select({ kind: "allocation", id: named[0]!.allocation_id })}>{named[0].allocation_id}</button> : <Missing what="—" />}
            />
          </>
        )}
      </div>
    </div>
  );
}

/** One allocation of the run shown now, next to the transfer it is on, with the evidence that names that transfer. */
function AllocationDetail({ id }: { id: string }) {
  const select = useInvestigation((s) => s.select);
  const selection = useInvestigation((s) => s.selection);
  const { runId } = useCaseAtCursor();
  const allocations = useFlowAllocations(runId);
  const run = useAfceResult(runId).data;
  const runEvidence = useEvidence(run?.evidence_ids ?? []);
  const { query, visible } = useVisibleTransactions();
  const a = allocations.data?.find((x) => x.allocation_id === id);
  if (!a) return absent(allocations.isLoading, `Allocation ${id} is not in the run shown now${runId ? ` (${runId})` : ""}`);
  const t = visible.find((x) => x.transaction_id === a.transaction_id);
  const others = (allocations.data ?? []).filter((x) => x.transaction_id === a.transaction_id && x.allocation_id !== id);
  const naming = (runEvidence.data ?? []).filter((e) => e.transaction_ids.includes(a.transaction_id));
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">{a.allocation_id}</h3>
      <Row k="Run" v={a.run_id} />
      <Row
        k="Transfer"
        v={<button type="button" className="underline decoration-dotted hover:text-accent" onClick={() => select({ kind: "transaction", id: a.transaction_id })}>{a.transaction_id}</button>}
      />
      {t ? (
        <>
          <Row k="From → To" v={`${t.source_account_id} → ${t.destination_account_id}`} />
          <Row k="Time" v={formatUtc(t.timestamp, { withDate: true })} />
        </>
      ) : (
        absent(query.isLoading, `Transfer ${a.transaction_id} not loaded`)
      )}
      <div className="grid grid-cols-2 gap-2">
        <div className="rounded border border-border p-2">
          <div className="mb-1"><ProvenanceBadge kind="observed" /></div>
          <p className="font-mono">{t ? formatMinor(t.amount_minor, t.currency) : <Missing />}</p>
        </div>
        <div className="rounded border border-border p-2">
          <div className="mb-1"><ProvenanceBadge kind="attributed" /></div>
          <p className="font-mono">{formatMinor(a.amount_minor, a.currency)}</p>
        </div>
      </div>
      {t && a.currency !== t.currency && <p className="text-xs text-review">The allocation is in {a.currency}, the transfer in {t.currency}.</p>}
      {others.length > 0 && (
        <p className="text-xs text-review">
          Also on this transfer: {others.map((o) => o.allocation_id).join(", ")}. They may be alternative hypotheses, so they are not added up.
        </p>
      )}
      <div>
        <p className="mb-1 text-xs text-fg-muted">Evidence naming this transfer</p>
        {runEvidence.isLoading ? (
          absent(true)
        ) : naming.length === 0 ? (
          <Missing what="None in this run" />
        ) : (
          <ul className="space-y-1 font-mono text-xs">
            {naming.map((e) => (
              <li key={e.evidence_id}>
                <button
                  type="button"
                  aria-pressed={isSelected(selection, "evidence", e.evidence_id)}
                  className="w-full rounded px-1.5 py-0.5 text-left hover:bg-surface-2"
                  onClick={() => select({ kind: "evidence", id: e.evidence_id })}
                >
                  {e.evidence_id} · {e.transaction_ids.length} {e.transaction_ids.length === 1 ? "transfer" : "transfers"} · {formatUtc(e.observed_at)}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function EvidenceDetail({ id }: { id: string }) {
  const select = useInvestigation((s) => s.select);
  const evidence = useEvidence([id]);
  const e = evidence.data?.[0];
  const { query, visible, asOf } = useVisibleTransactions();
  if (!e) return absent(evidence.isLoading, `Evidence ${id} not loaded`);
  if (asOf && e.observed_at > asOf) return <Missing what={`Evidence ${id} is after the replay time`} />;
  const { resolved, missing } = resolveRefs(e.transaction_ids, visible, (t) => t.transaction_id);
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">{e.evidence_id}</h3>
      <Row k="Observed at" v={formatUtc(e.observed_at, { withDate: true })} />
      <Row k="Run" v={e.run_id} />
      <div>
        <p className="mb-1 text-xs text-fg-muted">Transfers</p>
        <ul className="space-y-1 font-mono text-xs">
          {resolved.map((t) => (
            <li key={t.transaction_id}>
              <button
                type="button"
                className="w-full rounded px-1.5 py-0.5 text-left hover:bg-surface-2"
                onClick={() => select({ kind: "transaction", id: t.transaction_id })}
              >
                {t.transaction_id} · {t.source_account_id} → {t.destination_account_id}
              </button>
            </li>
          ))}
          {!query.isLoading && missing.map((m) => <li key={m} className="px-1.5 text-review">{m} · unresolved reference</li>)}
        </ul>
      </div>
    </div>
  );
}

function RoleDetail({ role }: { role: RoleKey }) {
  const select = useInvestigation((s) => s.select);
  const { ringId, ring, snapshotId, isLoading, snapshotsFailed } = useCaseAtCursor();
  const roles = useAccountRoles(ringId, snapshotId);
  const style = role === "none" ? noRoleStyle : roleStyle[role];
  const records = new Map((roles.data ?? []).map((r) => [r.account_id, r]));
  const accounts = accountsWithRole(role, roles.data ?? [], ring?.account_ids);
  return (
    <div className="space-y-3">
      <h3 className="text-base"><span className="font-mono" aria-hidden="true">{style.glyph}</span> {style.label}</h3>
      <ProvenanceBadge kind="predicted">{role === "none" ? "No prediction" : "Predicted role"}</ProvenanceBadge>
      <div>
        <Row k="Ring" v={ringId ?? <Missing what="None" />} />
        <Row k="Snapshot" v={snapshotId ?? <span className="inline-flex items-center gap-2"><Missing what={noSnapshot(ringId, snapshotsFailed)} />{ringId && snapshotsFailed && <SnapshotsRetry />}</span>} />
      </div>
      {!snapshotId ? null : isLoading || roles.isLoading ? (
        <Missing what="Loading…" />
      ) : accounts.length === 0 ? (
        <p className="text-fg-muted">No account at this snapshot.</p>
      ) : (
        <ul className="space-y-1 font-mono text-xs">
          {accounts.map((a) => (
            <li key={a}>
              <button type="button" className="w-full rounded px-1.5 py-0.5 text-left hover:bg-surface-2" onClick={() => select({ kind: "account", id: a })}>
                Account {a}
                {records.get(a) ? ` · confidence ${records.get(a)!.confidence.toFixed(2)}` : ""}
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="text-[11px] text-fg-muted">
        {role === "unknown"
          ? "Unknown is a role the model supplied. It is not a missing record."
          : role === "none"
            ? "Ring members with no role record at this snapshot."
            : "A supplied role is a prediction, not a finding."}{" "}
        Confidence is as supplied, not a calibrated probability.
      </p>
    </div>
  );
}

function CaseDetail({ id }: { id: string }) {
  const query = useCase(id);
  const c = query.data;
  if (!c) return absent(query.isLoading, `Case ${id} not loaded`);
  return (
    <div className="space-y-3">
      <h3 className="font-mono text-base">{c.case_id}</h3>
      <Row k="Status" v={c.status} />
      <Row k="Rings" v={c.ring_ids.join(", ")} />
      <div>
        <p className="mb-1 text-xs text-fg-muted">Evidence</p>
        <EvidenceList ids={c.evidence_ids} />
      </div>
    </div>
  );
}
