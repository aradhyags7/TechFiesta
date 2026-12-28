/**
 * M5 · Chronos, the network time machine. A timeline of snapshots with the
 * ring's estimated emergence and its detection, controls wired to the playback
 * store, and the case graph of the snapshot reached.
 *
 * The graph changes once per snapshot: it shows the transfers, ring members,
 * roles and run of the newest snapshot the replay has reached. Network Explorer
 * is the view that follows every transfer.
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Transaction } from "@/api/generated/contracts";
import { transactionsQuery, useCandidateRings, useEmergence, useSnapshots, useTimeline, useTransactions } from "@/api/queries";
import { newestRun, useCaseContext } from "@/api/queries/caseContext";
import { ReplayControls } from "@/components/controls/ReplayControls";
import { EmptyState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { NoRing } from "@/components/feedback/NoRing";
import { Legend } from "@/components/panels/Legend";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useCaseGraph } from "@/hooks/useCaseGraph";
import { useSeek } from "@/hooks/useSeek";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { formatUtc } from "@/utils/time";
import { CaseGraph } from "@/visualization/graph/CaseGraph";
import { ChronosTimeline } from "@/visualization/timeline/ChronosTimeline";
import { shownSnapshot, timelineModel, type TimelineModel } from "@/visualization/timeline/timelineModel";

const NO_TRANSFERS: Transaction[] = [];

export function ChronosView() {
  const caseId = useInvestigation((s) => s.caseId);
  const ringId = useInvestigation((s) => s.ringId);
  const openSnapshotId = useInvestigation((s) => s.snapshotId);
  const mode = useInvestigation((s) => s.mode);
  const setExpanded = useInvestigation((s) => s.setExpanded);
  const status = usePlayback((s) => s.status);
  const cursor = useReplayCursor();
  const replaying = isReplaying({ status, asOf: cursor });
  const { snapshots, seek } = useSeek();
  const [timelineTable, setTimelineTable] = useState(false);
  const [graphTable, setGraphTable] = useState(false);

  const shown = shownSnapshot(snapshots, { replaying, cursor, openSnapshotId });
  const all = useTransactions().data;
  const emergenceQuery = useEmergence(ringId);
  // An emergence the API cannot give is Unavailable, not "still loading" and not "no record".
  const emergence = emergenceQuery.isError ? (emergenceQuery.error as Error).message : emergenceQuery.data;
  const ringTimeline = useTimeline(ringId).data;
  const model = useMemo(
    () => timelineModel({ snapshots, transactions: all ?? [], emergence, ringTimeline, cursor, replaying }),
    [snapshots, all, emergence, ringTimeline, cursor, replaying],
  );

  // The snapshot's own transfers: the cache entry the seek loads.
  const snapshotTransfers = useQuery({ ...transactionsQuery(shown?.as_of), enabled: !!shown });
  const ringRecord = useCandidateRings().data?.find((r) => r.ring_id === ringId && r.snapshot_id === shown?.snapshot_id);
  const context = useCaseContext(caseId).data;
  const runs = context?.runs;
  const runId = shown && runs ? newestRun(runs, shown.as_of) : null;
  const snapshotsQuery = useSnapshots();
  const snapshotsFailed = snapshotsQuery.isError;
  const { graph, around, ringSet, forcePositions } = useCaseGraph({
    transactions: (ringRecord && snapshotTransfers.data) || NO_TRANSFERS,
    ringId,
    ringAccounts: ringRecord?.account_ids,
    snapshotId: shown?.snapshot_id ?? null,
    runId,
    asOf: shown?.as_of ?? null,
  });
  const shownTransfers = useMemo(() => new Set(graph.edges.map((e) => e.id)), [graph]);
  const rows = useMemo(
    () => (snapshotTransfers.data ?? []).filter((t) => shownTransfers.has(t.transaction_id)),
    [snapshotTransfers.data, shownTransfers],
  );

  if (!caseId || !ringId) return <NoRing caseId={caseId} />;

  const seekById = (id: string) => {
    const s = snapshots.find((x) => x.snapshot_id === id);
    if (s) void seek(s);
  };

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)] gap-3 p-3">
      <Panel
        title="Timeline"
        actions={
          <>
            <ReplayControls />
            <Button size="sm" variant="outline" onClick={() => setTimelineTable((v) => !v)}>{timelineTable ? "Timeline" : "Table"}</Button>
          </>
        }
      >
        <div className="px-3 py-2">
          {timelineTable ? (
            <TimelineTable model={model} ringId={ringId} />
          ) : (
            <ChronosTimeline model={model} ringId={ringId} shownId={shown?.snapshot_id ?? null} onSeek={seekById} />
          )}
        </div>
      </Panel>

      <Panel
        title={shown ? `Snapshot ${shown.snapshot_id} · ${formatUtc(shown.as_of)} · ring ${ringId}` : `Ring ${ringId}`}
        className="min-h-0"
        actions={
          <>
            <ProvenanceBadge kind="incomplete">Incomplete: loaded data only</ProvenanceBadge>
            <span className="font-mono text-xs text-fg-muted">{runId ? `run ${runId}` : context?.runsUnavailable ? "AFCE run: Unavailable" : "No AFCE run at this snapshot"}</span>
            <SnapshotsRetry />
            <Button size="sm" variant="outline" onClick={() => setGraphTable((v) => !v)}>{graphTable ? "Graph" : "Table"}</Button>
          </>
        }
      >
        {!shown ? (
          <EmptyState
            title={snapshotsFailed ? "Unavailable: snapshot" : "No snapshot reached yet"}
            hint={
              snapshots[0]
                ? `The first is ${snapshots[0].snapshot_id} at ${formatUtc(snapshots[0].as_of)}.`
                : snapshotsFailed
                  ? `${snapshotsQuery.error.message}`
                  : "No snapshots are loaded."
            }
            action={<SnapshotsRetry />}
          />
        ) : snapshotTransfers.isLoading ? (
          <LoadingState label={`Loading snapshot ${shown.snapshot_id}…`} />
        ) : !ringRecord ? (
          <EmptyState
            title={`Ring ${ringId} has no record at snapshot ${shown.snapshot_id}`}
            hint="Its graph appears from the first snapshot with a candidate-ring record."
          />
        ) : (
          <div className="flex h-full flex-col">
            <div className="relative min-h-0 flex-1">
              {graphTable ? (
                <TransactionTable rows={rows} />
              ) : (
                <CaseGraph
                  graph={graph}
                  positions={forcePositions}
                  mode={mode}
                  highlight={null}
                  ringAccounts={ringSet}
                  hidden={around.hidden}
                  fitKey={`chronos/${ringId}/${shown.snapshot_id}`}
                  onToggleExpand={(id) => setExpanded(id, !around.expanded.has(id))}
                  label={`Ring ${ringId} at snapshot ${shown.snapshot_id}`}
                  edgeLabels="selected"
                />
              )}
            </div>
            {!graphTable && <Legend inline />}
            <p className="px-3 pb-1.5 text-[11px] text-fg-muted">
              The graph shows the newest snapshot reached and changes once per snapshot. Select a transfer to see its ID. Network Explorer follows every transfer.
            </p>
          </div>
        )}
      </Panel>
    </div>
  );
}

/** The timeline's content as a table: the fallback for the drawing. */
function TimelineTable({ model, ringId }: { model: TimelineModel; ringId: string }) {
  const e = model.emergence;
  return (
    <table className="w-full text-xs" aria-label="Timeline">
      <thead className="text-left text-fg-muted">
        <tr>
          <th className="py-1 font-bold">Mark</th>
          <th className="font-bold">Time (UTC)</th>
          <th className="font-bold">State</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {model.snapshots.map((s) => (
          <tr key={s.id} className="border-t border-border">
            <td className="py-1">Snapshot {s.id}</td>
            <td>{formatUtc(s.at)}</td>
            <td>
              {s.reached ? "Reached" : "Not reached yet"}
              {s.inRing === null ? " · no ring timeline record" : s.inRing ? ` · listed in ring ${ringId}'s timeline` : ""}
            </td>
          </tr>
        ))}
        {e.state === "shown" ? (
          <>
            <tr className="border-t border-border">
              <td className="py-1">Estimated emergence</td>
              <td>{formatUtc(e.estimatedAt)}</td>
              <td>Inferred</td>
            </tr>
            <tr className="border-t border-border">
              <td className="py-1">Detected</td>
              <td>{formatUtc(e.detectedAt)}</td>
              <td>{e.lagMinutes} min after the estimate (display only)</td>
            </tr>
          </>
        ) : (
          <tr className="border-t border-border">
            <td className="py-1">Emergence</td>
            <td>Unavailable</td>
            <td>{e.state === "later" ? "Not yet detected at the cursor" : e.state === "none" ? "No emergence record" : e.state === "unavailable" ? `Unavailable: ${e.reason}` : "Loading…"}</td>
          </tr>
        )}
        <tr className="border-t border-border">
          <td className="py-1">Transfers shown</td>
          <td colSpan={2}>{model.transfers.length} (display-only count, up to the cursor)</td>
        </tr>
      </tbody>
    </table>
  );
}
