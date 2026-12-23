/**
 * M2 · Live Intelligence. Activity charts counted in this browser from loaded
 * events. Backend aggregates replace them once published (HANDOFFS.md, H-003).
 */
import { useEffect, useMemo, useState } from "react";
import { getSource } from "@/api/client";
import { EmptyState, ErrorState, LoadingState, ProvenanceBadge, StreamNotice } from "@/components/feedback/Provenance";
import { Panel } from "@/components/ui/panel";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { usePlayback } from "@/stores/playback";
import { eventsPerSecond, MAX_MINUTES, transactionsPerMinute } from "@/visualization/charts/series";
import { TimeSeriesChart } from "@/visualization/charts/TimeSeriesChart";

const Badges = () => (
  <>
    {getSource().mode === "fixture" && <ProvenanceBadge kind="synthetic" />}
    <ProvenanceBadge kind="incomplete">display-only (loaded events)</ProvenanceBadge>
  </>
);

export function LiveIntelligenceView() {
  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <StreamNotice />
      <TransactionsPerMinute />
      <EventRate />
    </div>
  );
}

function TransactionsPerMinute() {
  const { query, visible } = useVisibleTransactions();
  const data = useMemo(() => transactionsPerMinute(visible), [visible]);
  return (
    <Panel title="Transactions per minute, by event time" className="flex-1" actions={<Badges />}>
      {query.isLoading ? (
        <LoadingState />
      ) : query.isError ? (
        <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />
      ) : data.length === 0 ? (
        <EmptyState title="No transactions up to this point" hint="Press Run live demo in the bottom bar to start the replay." />
      ) : (
        <div className="flex h-full flex-col">
          {data.length === MAX_MINUTES && <p className="px-3 pt-2 text-xs text-fg-muted">Showing the last 24 hours of event time.</p>}
          <div className="min-h-0 flex-1">
            <TimeSeriesChart data={data} kind="bar" label="Transactions per minute, by event time" unit="transactions" />
          </div>
        </div>
      )}
    </Panel>
  );
}

function EventRate() {
  const arrivals = usePlayback((s) => s.arrivals);
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const timer = setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  const data = useMemo(() => eventsPerSecond(arrivals, now), [arrivals, now]);
  return (
    <Panel title="Event rate, by arrival time (last 60 s)" className="flex-1" actions={<Badges />}>
      {arrivals.length === 0 ? (
        <EmptyState title="No events received yet" hint="Press Run live demo in the bottom bar to start the replay." />
      ) : (
        <TimeSeriesChart data={data} kind="line" label="Event rate, by arrival time" unit="events per second" />
      )}
    </Panel>
  );
}
