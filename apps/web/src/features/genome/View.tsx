/**
 * M7 · Genome, fund-flow descriptors side by side. Each ring's newest
 * intelligence/fingerprint the replay has reached is drawn as supplied, on aligned
 * bars, against others with the same descriptor version and length. Nothing here
 * computes a similarity: supplied similarity links are listed as leads.
 */
import { useMemo, useState } from "react";
import type { BackendFingerprint as Fingerprint } from "@/api/backendContracts";
import { getSource } from "@/api/client";
import { useCases, useFingerprints, useNetworkLinks, useSnapshots } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useOpenCase } from "@/hooks/useOpenCase";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { linkStyle } from "@/styles/tokens";
import { assignSlot, featureGroups, fingerprintsAt, MAX_COMPARED, notComparable, suppliedDescriptors } from "@/utils/fingerprints";
import { useTokens } from "@/stores/theme";
import { formatUtc } from "@/utils/time";
import { AlignedBars } from "@/visualization/charts/AlignedBars";

export const SIMILARITY_NOTE = "A lead, not a common-operator probability. No similarity score is supplied and none is computed here.";
export const FEATURE_NOTE = "Feature names, units and scale: not supplied. Labels are positions only.";
export const NAMED_NOTE = "Feature names and units as supplied. Each unit has its own axis, so bars compare only within a unit.";
/** The worker writes 0 for a descriptor it could not measure (pipeline/intelligence_adapter.py), H-014. */
export const ZERO_NOTE = "A 0 can also mean not measured: the API does not tell the two apart yet (H-014).";
const UNIT: Record<string, string> = { count: "Counts", ratio: "Ratios", minor_units: "Amounts, in minor units", seconds: "Durations, in seconds" };

/** The open case's ring first, then the rest by ID, as many as there are colours. */
function defaultSlots(reached: Fingerprint[], openRing: string | null): Record<string, number> {
  const ids = reached.map((f) => f.ring_id);
  const order = openRing && ids.includes(openRing) ? [openRing, ...ids.filter((id) => id !== openRing)] : ids;
  return Object.fromEntries(order.slice(0, MAX_COMPARED).map((id, i) => [id, i]));
}

export function GenomeView() {
  const fps = useFingerprints();
  const snaps = useSnapshots();
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const openRing = useInvestigation((s) => s.ringId);
  const replaying = isReplaying({ status, asOf });
  const reached = useMemo(() => fingerprintsAt(fps.data ?? [], snaps.data ?? [], { status, asOf }), [fps.data, snaps.data, status, asOf]);
  const [picked, setPicked] = useState<Record<string, number> | null>(null);

  if (fps.isError) return <ErrorState what="fingerprints" onRetry={() => void fps.refetch()} error={fps.error} />;
  if (snaps.isError) return <ErrorState what="snapshots" onRetry={() => void snaps.refetch()} error={snaps.error} />;
  if (fps.isLoading || snaps.isLoading) return <LoadingState />;
  if (reached.length === 0)
    return (
      <EmptyState
        title={replaying ? `Unavailable: no fingerprint ${asOf ? `up to ${formatUtc(asOf)}` : "yet. No replay events received."}` : "No fingerprints supplied"}
        hint="Descriptors come from intelligence/fingerprint. None are made up here."
      />
    );

  const reachedIds = new Set(reached.map((f) => f.ring_id));
  const all = picked ?? defaultSlots(reached, openRing);
  const slots = Object.fromEntries(Object.entries(all).filter(([id]) => reachedIds.has(id)));
  const full = Object.keys(slots).length >= MAX_COMPARED;
  const toggle = (id: string) => {
    if (id in slots) {
      const rest = { ...slots };
      delete rest[id];
      setPicked(rest);
    } else {
      const next = assignSlot(slots, id);
      if (next) setPicked(next);
    }
  };

  return (
    <div className="grid h-full grid-cols-[260px_minmax(0,1fr)] gap-3 p-3">
      <Panel title={replaying ? `Fingerprints up to ${asOf ? formatUtc(asOf) : "—"}` : "Fingerprints"} className="min-h-0">
        <RingPicker reached={reached} slots={slots} full={full} onToggle={toggle} />
      </Panel>
      <div className="flex min-h-0 flex-col gap-3 overflow-auto">
        <Comparison reached={reached} slots={slots} openRing={openRing} />
        <SimilarityLeads reachedIds={reachedIds} />
      </div>
    </div>
  );
}

function RingPicker({ reached, slots, full, onToggle }: { reached: Fingerprint[]; slots: Record<string, number>; full: boolean; onToggle: (id: string) => void }) {
  const { seriesPalette } = useTokens();
  const cases = useCases();
  const openCase = useOpenCase();
  return (
    <div className="flex h-full flex-col overflow-auto">
      <ul className="divide-y divide-border text-xs">
        {reached.map((f) => {
          const on = f.ring_id in slots;
          const naming = (cases.data ?? []).filter((c) => c.ring_ids.includes(f.ring_id));
          return (
            <li key={f.ring_id} className="space-y-1 px-3 py-2">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={on} disabled={!on && full} onChange={() => onToggle(f.ring_id)} aria-label={`Compare ${f.ring_id}`} />
                {on && <span aria-hidden className="inline-block size-2.5 rounded-sm" style={{ background: seriesPalette[slots[f.ring_id]!] }} />}
                <span className="font-mono text-fg">{f.ring_id}</span>
              </label>
              <p className="pl-5 text-fg-muted">
                {f.snapshot_id} · {f.descriptor_version} · {f.vector.length} values
              </p>
              <div className="pl-4">
                {cases.isLoading ? (
                  <Missing what="Loading cases…" />
                ) : cases.isError ? (
                  <Missing what="Cases unavailable" />
                ) : naming.length === 0 ? (
                  <Missing what="No case names this ring" />
                ) : (
                  naming.map((c) => (
                    <Button key={c.case_id} size="sm" variant="ghost" className="h-6 px-1.5 text-[11px]" onClick={() => openCase(c.case_id, "/explorer")}>
                      Open {c.case_id} in Network Explorer
                    </Button>
                  ))
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="mt-auto border-t border-border px-3 py-2 text-[11px] text-fg-muted">Up to {MAX_COMPARED} rings at once. Each keeps its colour while picked.</p>
    </div>
  );
}

function Comparison({ reached, slots, openRing }: { reached: Fingerprint[]; slots: Record<string, number>; openRing: string | null }) {
  const { seriesPalette } = useTokens();
  const chosen = reached.filter((f) => f.ring_id in slots).sort((a, b) => slots[a.ring_id]! - slots[b.ring_id]!);
  const ref = chosen.find((f) => f.ring_id === openRing) ?? chosen[0];
  if (!ref)
    return (
      <Panel title="Descriptor values">
        <EmptyState title="No ring picked" hint="Pick a ring on the left to see its descriptor values." />
      </Panel>
    );

  const drawn = chosen.filter((f) => !notComparable(ref, f));
  const apart = chosen.filter((f) => notComparable(ref, f));
  const synthetic = chosen.every((f) => f.ring_id.startsWith("SYN-"));
  const descriptors = suppliedDescriptors(drawn);
  return (
    <Panel
      className="shrink-0"
      title={`Descriptor values · ${ref.descriptor_version}`}
      actions={
        <>
          <ProvenanceBadge kind="inferred">Descriptor as supplied</ProvenanceBadge>
          {synthetic && <ProvenanceBadge kind="synthetic" />}
        </>
      }
    >
      <p className="px-3 pt-2 text-[11px] text-fg-muted">
        {descriptors ? NAMED_NOTE : FEATURE_NOTE}
        {getSource().mode === "live" && ` ${ZERO_NOTE}`}
      </p>
      {featureGroups(ref.vector.length, descriptors).map((g) => (
        <section key={g.unit ?? "all"} className="border-t border-border first-of-type:border-t-0">
          {g.unit && <h3 className="px-3 pt-2 text-xs font-bold text-fg">{UNIT[g.unit] ?? g.unit}</h3>}
          <AlignedBars
            label={`Descriptor values, ${ref.descriptor_version}${g.unit ? `, ${g.unit}` : ""}`}
            labels={g.labels}
            series={drawn.map((f) => ({ id: f.ring_id, color: seriesPalette[slots[f.ring_id]!]!, values: g.positions.map((i) => f.vector[i]!) }))}
          />
        </section>
      ))}
      {apart.length > 0 && (
        <div className="border-t border-border px-3 py-2 text-xs">
          <p className="text-fg-muted">Not comparable with {ref.ring_id}, so not drawn:</p>
          <ul className="list-disc pl-4">
            {apart.map((f) => (
              <li key={f.ring_id}>
                <span className="font-mono">{f.ring_id}</span>: {notComparable(ref, f)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

function SimilarityLeads({ reachedIds }: { reachedIds: Set<string> }) {
  const links = useNetworkLinks();
  const leads = (links.data ?? []).filter((l) => l.kind === "similarity" && reachedIds.has(l.source_ring_id) && reachedIds.has(l.target_ring_id));
  return (
    <Panel title="Supplied similarity leads" className="shrink-0" actions={<ProvenanceBadge kind="inferred" />}>
      <div className="space-y-2 px-3 py-2 text-xs">
        <p className="text-fg-muted">{SIMILARITY_NOTE}</p>
        {links.isError ? (
          <ErrorState what="network links" onRetry={() => void links.refetch()} error={links.error} />
        ) : links.isLoading ? (
          <LoadingState />
        ) : leads.length === 0 ? (
          <p>No similarity link supplied between the rings shown.</p>
        ) : (
          <ul className="space-y-1">
            {leads.map((l) => (
              <li key={`${l.source_ring_id}/${l.target_ring_id}`}>
                <span className="font-mono">
                  {l.source_ring_id} → {l.target_ring_id}
                </span>{" "}
                · {linkStyle.similarity.label} · Evidence:{" "}
                {l.evidence_ids.length ? <span className="font-mono">{l.evidence_ids.join(", ")}</span> : <Missing what="none supplied" />}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}
