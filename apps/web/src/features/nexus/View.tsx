/**
 * M7 · Nexus, the network of rings. Rings and the links between them are drawn
 * only as supplied (ml/candidate-ring, intelligence/network-link). Similarity is
 * a lead; observed transfers and shared identifiers are drawn solid. Picking a
 * ring lists its links and evidence and opens its case in Network Explorer.
 */
import { useMemo, useState } from "react";
import type { NetworkLink } from "@/api/generated/contracts";
import { useCandidateRings, useCases, useNetworkLinks, useSnapshots } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { EvidenceList } from "@/components/panels/EvidenceList";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useOpenCase } from "@/hooks/useOpenCase";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { linkStyle } from "@/styles/tokens";
import { LINK_KINDS, linkKey, metaGraph, type MetaGraph } from "@/utils/nexus";
import { formatUtc } from "@/utils/time";
import { LinkSwatch, NexusGraph } from "@/visualization/graph/NexusGraph";

export const LINK_TIME_NOTE = "Links carry no time, so a link shows once both its rings have a record at the replay time.";
export const OPERATIONS_NOTE = "Operations (intelligence/operation): Unavailable (awaiting Mayur, H-014). Rings are never grouped here.";
export const LEAD_NOTE = "Similarity is a lead, not a common-operator probability.";

export function NexusView() {
  const rings = useCandidateRings();
  const snaps = useSnapshots();
  const links = useNetworkLinks();
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const openRing = useInvestigation((s) => s.ringId);
  const replaying = isReplaying({ status, asOf });
  const graph = useMemo(
    () => metaGraph(rings.data ?? [], snaps.data ?? [], links.data ?? [], { status, asOf }),
    [rings.data, snaps.data, links.data, status, asOf],
  );
  const [picked, setPicked] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);

  const failed = rings.isError ? rings : snaps.isError ? snaps : links.isError ? links : null;
  if (failed) return <ErrorState what={failed === rings ? "rings" : failed === snaps ? "snapshots" : "network links"} onRetry={() => void failed.refetch()} error={failed.error} />;
  if (rings.isLoading || snaps.isLoading || links.isLoading) return <LoadingState />;
  if (graph.rings.length === 0)
    return (
      <EmptyState
        title={replaying ? `Unavailable: no ring record ${asOf ? `up to ${formatUtc(asOf)}` : "yet. No replay events received."}` : "No rings supplied"}
        hint="Rings come from ml/candidate-ring. None are made up here."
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
            {asTable ? <LinkTable graph={graph} onPick={setPicked} /> : <NexusGraph graph={graph} focus={focus} openRing={openRing} onPick={setPicked} />}
          </div>
          <NexusKey graph={graph} />
        </div>
      </Panel>
      <Panel title={focus ? `Ring ${focus}` : "Ring"} className="min-h-0">
        {focus ? <RingDetail id={focus} graph={graph} /> : <EmptyState title="No ring picked" hint="Pick a ring in the graph or the table." />}
      </Panel>
    </div>
  );
}

function NexusKey({ graph }: { graph: MetaGraph }) {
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
        {graph.hiddenLinks > 0 && ` ${graph.hiddenLinks} supplied ${graph.hiddenLinks === 1 ? "link waits" : "links wait"} for a ring.`} {OPERATIONS_NOTE}
      </p>
    </div>
  );
}

function LinkTable({ graph, onPick }: { graph: MetaGraph; onPick: (id: string) => void }) {
  return (
    <div className="h-full overflow-auto p-3 text-xs">
      <table className="w-full" aria-label="Supplied ring links">
        <thead className="text-left text-fg-muted">
          <tr>
            <th className="font-medium">From</th>
            <th className="font-medium">To</th>
            <th className="font-medium">Kind</th>
            <th className="font-medium">Evidence</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {graph.links.map((l) => (
            <tr key={linkKey(l)}>
              <td><RingButton id={l.source_ring_id} onPick={onPick} /></td>
              <td><RingButton id={l.target_ring_id} onPick={onPick} /></td>
              <td className="font-sans">{linkStyle[l.kind].label}</td>
              <td>{l.evidence_ids.length ? l.evidence_ids.join(", ") : <Missing what="none supplied" />}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {graph.links.length === 0 && <p className="pt-2">No supplied link between the rings shown.</p>}
      <p className="pt-3 text-fg-muted">Rings shown: {graph.rings.map((r) => r.id).join(", ")}</p>
    </div>
  );
}

const RingButton = ({ id, onPick }: { id: string; onPick: (id: string) => void }) => (
  <button type="button" className="hover:text-accent" aria-label={`Pick ring ${id}`} onClick={() => onPick(id)}>
    {id}
  </button>
);

function RingDetail({ id, graph }: { id: string; graph: MetaGraph }) {
  const cases = useCases();
  const openCase = useOpenCase();
  const ring = graph.rings.find((r) => r.id === id)!;
  const own = graph.links.filter((l) => l.source_ring_id === id || l.target_ring_id === id);
  const naming = (cases.data ?? []).filter((c) => c.ring_ids.includes(id));
  return (
    <div className="h-full space-y-3 overflow-auto p-3 text-xs">
      <dl className="grid grid-cols-[110px_1fr] gap-y-1">
        <dt className="text-fg-muted">Record</dt>
        <dd className="font-mono">{ring.record.snapshot_id}</dd>
        <dt className="text-fg-muted">Accounts</dt>
        <dd>{ring.record.account_ids.length} in the ring record <span className="text-fg-muted">(display count)</span></dd>
      </dl>
      <section className="space-y-1">
        <h3 className="font-semibold text-fg-muted">Open</h3>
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
        <h3 className="font-semibold text-fg-muted">Supplied links</h3>
        {own.length === 0 ? <p>No supplied link to a ring shown.</p> : own.map((l) => <LinkItem key={linkKey(l)} link={l} />)}
        <p className="text-fg-muted">{LEAD_NOTE}</p>
      </section>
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
