/**
 * M7 · Nexus, the network of rings. Rings and the links between them are drawn
 * only as supplied (ml/candidate-ring, intelligence/network-link). Similarity is
 * a lead; observed transfers and shared identifiers are drawn solid. Picking a
 * ring lists its links, the operations that name it (intelligence/operation, as
 * supplied) and their evidence, and opens its case in Network Explorer.
 */
import { useMemo, useState } from "react";
import type { NetworkLink, Operation } from "@/api/generated/contracts";
import { isApiProblem, isUnavailable } from "@/api/http";
import { useCandidateRings, useCases, useNetworkLinks, useOperations, useSnapshots } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { EvidenceList } from "@/components/panels/EvidenceList";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useOpenCase } from "@/hooks/useOpenCase";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { linkStyle } from "@/styles/tokens";
import { LINK_KINDS, linkKey, metaGraph, operationsShown, type MetaGraph, type OperationsShown } from "@/utils/nexus";
import { formatUtc } from "@/utils/time";
import { LinkSwatch, NexusGraph } from "@/visualization/graph/NexusGraph";

export const LINK_TIME_NOTE = "Links carry no time, so a link shows once both its rings have a record at the replay time.";
export const OPERATIONS_NOTE = "Operations are listed only as intelligence/operation supplies them. Rings are never grouped here.";
export const LEAD_NOTE = "Similarity is a lead, not a common-operator probability.";

/** Operations at the cursor, or why they cannot be listed. They never stop the rings from showing. */
interface OperationsView extends OperationsShown {
  loading: boolean;
  /** As the source or the API gave it; null when the answer was usable. */
  problem: string | null;
  /** Unavailable answers that cannot change (not served, outside the contract, none in the fixture) offer no retry. */
  retry: (() => void) | null;
  /** Every supplied operation, shown or waiting. */
  total: number;
}

export function operationsProblem(error: unknown): string {
  if (isUnavailable(error)) return `Unavailable: ${error.reason}`;
  if (isApiProblem(error)) return `couldn't load (${error.message})`;
  return "couldn't load";
}

/** "Operations: 2 supplied, 1 waits for a ring." Counts only what was supplied. */
export function operationsSummary(ops: Pick<OperationsView, "loading" | "problem" | "total" | "waiting">): string {
  if (ops.loading) return "Operations: loading…";
  if (ops.problem) return `Operations: ${ops.problem}.`;
  if (ops.total === 0) return "Operations: none supplied.";
  return `Operations: ${ops.total} supplied${ops.waiting ? `, ${ops.waiting} ${ops.waiting === 1 ? "waits" : "wait"} for a ring` : ""}.`;
}

export function NexusView() {
  const rings = useCandidateRings();
  const snaps = useSnapshots();
  const links = useNetworkLinks();
  const operations = useOperations();
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const openRing = useInvestigation((s) => s.ringId);
  const replaying = isReplaying({ status, asOf });
  const graph = useMemo(
    () => metaGraph(rings.data ?? [], snaps.data ?? [], links.data ?? [], { status, asOf }),
    [rings.data, snaps.data, links.data, status, asOf],
  );
  const shownOps = useMemo(() => operationsShown(operations.data ?? [], graph), [operations.data, graph]);
  const ops: OperationsView = {
    ...shownOps,
    loading: operations.isLoading,
    problem: operations.isError ? operationsProblem(operations.error) : null,
    retry: operations.isError && !(isUnavailable(operations.error) && !operations.error.retryable) ? () => void operations.refetch() : null,
    total: operations.data?.length ?? 0,
  };
  const [picked, setPicked] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);

  const failed = rings.isError ? rings : snaps.isError ? snaps : links.isError ? links : null;
  if (failed) return <ErrorState what={failed === rings ? "rings" : failed === snaps ? "snapshots" : "network links"} onRetry={() => void failed.refetch()} error={failed.error} />;
  if (rings.isLoading || snaps.isLoading || links.isLoading) return <LoadingState />;
  if (graph.rings.length === 0)
    return (
      <EmptyState
        title={replaying ? `Unavailable: no ring record ${asOf ? `up to ${formatUtc(asOf)}` : "yet. No replay events received."}` : "No rings supplied"}
        hint={`Rings come from ml/candidate-ring. None are made up here. ${operationsSummary(ops)}`}
      />
    );

  const shown = new Set(graph.rings.map((r) => r.id));
  const focus = picked && shown.has(picked) ? picked : openRing && shown.has(openRing) ? openRing : null;

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_320px] gap-3 p-3">
      <Panel
        title={replaying ? `Ring network up to ${asOf ? formatUtc(asOf) : "—"}` : "Ring network"}
        actions={
          <Button size="sm" variant="ghost" className="h-6 px-2 text-[11px]" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
            {asTable ? "Show graph" : "Show table"}
          </Button>
        }
        className="min-h-0"
      >
        <div className="flex h-full min-h-0 flex-col">
          <div className="min-h-0 flex-1">
            {asTable ? <LinkTable graph={graph} ops={ops} onPick={setPicked} /> : <NexusGraph graph={graph} focus={focus} openRing={openRing} onPick={setPicked} />}
          </div>
          <NexusKey graph={graph} ops={ops} />
        </div>
      </Panel>
      <Panel title={focus ? `Ring ${focus}` : "Ring"} className="min-h-0">
        {focus ? <RingDetail id={focus} graph={graph} ops={ops} onPick={setPicked} /> : <EmptyState title="No ring picked" hint="Pick a ring in the graph or the table." />}
      </Panel>
    </div>
  );
}

function NexusKey({ graph, ops }: { graph: MetaGraph; ops: OperationsView }) {
  return (
    <div className="space-y-1 border-t border-border px-3 py-1.5 text-[11px]">
      <ul className="flex flex-wrap items-center gap-x-4 gap-y-0.5" aria-label="Link legend">
        {LINK_KINDS.map((k) => (
          <li key={k} className="flex items-center gap-1.5">
            <LinkSwatch kind={k} />
            {linkStyle[k].label}
            {linkStyle[k].dashed ? " · dashed" : " · solid"}
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <ProvenanceBadge kind="inferred">Similarity: lead</ProvenanceBadge>
        </li>
      </ul>
      <p className="text-fg-muted">
        {LINK_TIME_NOTE}
        {graph.hiddenLinks > 0 && ` ${graph.hiddenLinks} supplied ${graph.hiddenLinks === 1 ? "link waits" : "links wait"} for a ring.`}
      </p>
      <p className="flex flex-wrap items-center gap-x-2 text-fg-muted">
        <span role="status" aria-label="Operations">{operationsSummary(ops)}</span>
        <span>{OPERATIONS_NOTE}</span>
        {ops.retry && (
          <Button size="sm" variant="ghost" className="h-5 px-1.5 text-[11px]" onClick={ops.retry}>
            Try again
          </Button>
        )}
      </p>
    </div>
  );
}

function LinkTable({ graph, ops, onPick }: { graph: MetaGraph; ops: OperationsView; onPick: (id: string) => void }) {
  return (
    <div className="h-full overflow-auto p-3 text-xs">
      <table className="w-full" aria-label="Supplied ring links">
        <thead className="text-left text-fg-muted">
          <tr>
            <th className="font-bold">From</th>
            <th className="font-bold">To</th>
            <th className="font-bold">Kind</th>
            <th className="font-bold">Evidence</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {graph.links.map((l) => (
            <tr key={linkKey(l)}>
              <td><RingButton id={l.source_ring_id} onPick={onPick} /></td>
              <td><RingButton id={l.target_ring_id} onPick={onPick} /></td>
              <td className="font-serif">{linkStyle[l.kind].label}</td>
              <td>{l.evidence_ids.length ? l.evidence_ids.join(", ") : <Missing what="none supplied" />}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {graph.links.length === 0 && <p className="pt-2">No supplied link between the rings shown.</p>}
      {ops.shown.length > 0 && (
        <table className="mt-4 w-full" aria-label="Supplied operations">
          <thead className="text-left text-fg-muted">
            <tr>
              <th className="font-bold">Operation</th>
              <th className="font-bold">Rings</th>
              <th className="font-bold">Evidence</th>
              <th className="font-bold">Run</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {ops.shown.map((o) => (
              <tr key={o.operation_id}>
                <td>{o.operation_id}</td>
                <td><RingButtons ids={o.ring_ids} onPick={onPick} /></td>
                <td>{o.evidence_ids.length ? o.evidence_ids.join(", ") : <Missing what="none supplied" />}</td>
                <td>{o.run_id ?? <Missing what="not supplied" />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="pt-2 text-fg-muted">{operationsSummary(ops)}</p>
      <p className="pt-3 text-fg-muted">Rings shown: {graph.rings.map((r) => r.id).join(", ")}</p>
    </div>
  );
}

const RingButton = ({ id, onPick }: { id: string; onPick: (id: string) => void }) => (
  <button type="button" className="hover:text-accent" aria-label={`Pick ring ${id}`} onClick={() => onPick(id)}>
    {id}
  </button>
);

const RingButtons = ({ ids, onPick }: { ids: string[]; onPick: (id: string) => void }) =>
  ids.length === 0 ? (
    <Missing what="none supplied" />
  ) : (
    <>
      {ids.map((id, i) => (
        <span key={id}>
          {i > 0 && ", "}
          <RingButton id={id} onPick={onPick} />
        </span>
      ))}
    </>
  );

function RingDetail({ id, graph, ops, onPick }: { id: string; graph: MetaGraph; ops: OperationsView; onPick: (id: string) => void }) {
  const cases = useCases();
  const openCase = useOpenCase();
  const ring = graph.rings.find((r) => r.id === id)!;
  const own = graph.links.filter((l) => l.source_ring_id === id || l.target_ring_id === id);
  const naming = (cases.data ?? []).filter((c) => c.ring_ids.includes(id));
  const inOps = ops.shown.filter((o) => o.ring_ids.includes(id));
  return (
    <div className="h-full space-y-3 overflow-auto p-3 text-xs">
      <dl className="grid grid-cols-[110px_1fr] gap-y-1">
        <dt className="text-fg-muted">Record</dt>
        <dd className="font-mono">{ring.record.snapshot_id}</dd>
        <dt className="text-fg-muted">Accounts</dt>
        <dd>{ring.record.account_ids.length} in the ring record <span className="text-fg-muted">(display count)</span></dd>
      </dl>
      <section className="space-y-1">
        <h3 className="font-bold text-fg-muted">Open</h3>
        {cases.isLoading ? (
          <Missing what="Loading cases…" />
        ) : cases.isError ? (
          <Missing what="Cases unavailable" />
        ) : naming.length === 0 ? (
          <p><Missing what="No case names this ring" /></p>
        ) : (
          naming.map((c) => (
            <Button key={c.case_id} size="sm" className="mr-1" onClick={() => openCase(c.case_id, "/explorer")}>
              Open {c.case_id} in Network Explorer
            </Button>
          ))
        )}
      </section>
      <section className="space-y-2">
        <h3 className="font-bold text-fg-muted">Supplied links</h3>
        {own.length === 0 ? <p>No supplied link to a ring shown.</p> : own.map((l) => <LinkItem key={linkKey(l)} link={l} />)}
        <p className="text-fg-muted">{LEAD_NOTE}</p>
      </section>
      <section className="space-y-2" aria-label="Supplied operations naming this ring">
        <h3 className="font-bold text-fg-muted">Supplied operations</h3>
        {ops.loading ? (
          <Missing what="Loading operations…" />
        ) : ops.problem ? (
          <p><Missing what={operationsSummary(ops)} /></p>
        ) : inOps.length === 0 ? (
          <p>No supplied operation names this ring.</p>
        ) : (
          inOps.map((o) => <OperationItem key={o.operation_id} op={o} onPick={onPick} />)
        )}
      </section>
    </div>
  );
}

function OperationItem({ op, onPick }: { op: Operation; onPick: (id: string) => void }) {
  const lineage = [op.snapshot_id && `snapshot ${op.snapshot_id}`, op.run_id && `run ${op.run_id}`].filter(Boolean).join(" · ");
  return (
    <div className="space-y-1 rounded border border-border p-2" aria-label={`Operation ${op.operation_id}`}>
      <p className="font-mono">{op.operation_id}</p>
      <p>
        Rings: <span className="font-mono"><RingButtons ids={op.ring_ids} onPick={onPick} /></span>
      </p>
      {lineage && <p className="font-mono text-fg-muted">{lineage}</p>}
      <EvidenceList ids={op.evidence_ids} />
    </div>
  );
}

function LinkItem({ link }: { link: NetworkLink }) {
  return (
    <div className="space-y-1 rounded border border-border p-2" aria-label={`${link.source_ring_id} to ${link.target_ring_id}, ${linkStyle[link.kind].label}`}>
      <p className="flex items-center gap-2">
        <LinkSwatch kind={link.kind} />
        <span className="font-mono">{link.source_ring_id} → {link.target_ring_id}</span>
      </p>
      <p>
        {linkStyle[link.kind].label} <ProvenanceBadge kind={link.kind === "similarity" ? "inferred" : "observed"} />
      </p>
      <EvidenceList ids={link.evidence_ids} />
    </div>
  );
}
