/**
 * M7 · Telemetry. Two kinds, never mixed: what this browser measured while the
 * view is open (frame rate, long tasks, JS heap, the replay display buffer), and
 * what the API measured about itself (GET /telemetry, live only; no schema in
 * contracts/ yet, H-015). One measure per chart.
 */
import { useMemo } from "react";
import { getSource } from "@/api/client";
import { useEngineTelemetry } from "@/api/queries";
import { isUnavailable } from "@/api/http";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Badge } from "@/components/ui/badge";
import { Panel } from "@/components/ui/panel";
import { useBrowserTelemetry, WINDOW_SAMPLES, type TelemetrySample } from "@/hooks/useBrowserTelemetry";
import { streamLabel, useStreamState } from "@/hooks/useStreamState";
import { usePlayback } from "@/stores/playback";
import { formatUtc } from "@/utils/time";
import type { Point } from "@/visualization/charts/series";
import { TimeSeriesChart } from "@/visualization/charts/TimeSeriesChart";

/** The fixture has no engine to measure. */
export const ENGINE_NOTE = "Engine telemetry: Unavailable: the synthetic fixture has no engine; switch to the live API.";
export const ENGINE_SCOPE = "Measured by the API about itself. Request time covers its JSON answers, not the event stream. The count is its event log, not events delivered to this browser.";
export const NO_LATENCY = "Unavailable: none measured yet";
export const NOT_SUPPORTED = "Unavailable in this browser";

const series = (samples: TelemetrySample[], pick: (s: TelemetrySample) => number | null): Point[] =>
  samples.flatMap((s) => {
    const v = pick(s);
    return v === null ? [] : [[s.t, v] as Point];
  });

const Measured = () => <ProvenanceBadge kind="observed">Measured</ProvenanceBadge>;

export function TelemetryView() {
  const t = useBrowserTelemetry();
  const stream = useStreamState();
  const bufferLimit = usePlayback((s) => s.bufferLimit);
  const fps = useMemo(() => series(t.samples, (s) => s.fps), [t.samples]);
  const longTasks = useMemo(() => series(t.samples, (s) => s.longTaskMs), [t.samples]);
  const heap = useMemo(() => series(t.samples, (s) => s.heapMb), [t.samples]);
  const buffer = useMemo(() => series(t.samples, (s) => s.buffer), [t.samples]);
  const applied = useMemo(() => series(t.samples, (s) => s.applied), [t.samples]);
  const waiting = t.samples.length === 0;

  const chart = (data: Point[], kind: "bar" | "line", label: string, unit: string) =>
    waiting ? <EmptyState title={t.sampling ? "First sample in a second…" : "Paused while the tab is hidden"} /> : <TimeSeriesChart data={data} kind={kind} label={label} unit={unit} />;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-auto p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs" role="status">
        <Badge>Event stream: {streamLabel[stream]}</Badge>
        <ProvenanceBadge kind="observed">Measured in this browser</ProvenanceBadge>
        <span className="text-fg-muted">
          {t.sampling ? `Sampling once a second while this view is open, last ${WINDOW_SAMPLES} s.` : "Paused while the tab is hidden."} Nothing here is sent anywhere.
        </span>
      </div>
      <div className="grid min-h-[560px] flex-1 grid-cols-3 grid-rows-2 gap-3">
        <Panel title="Frame rate" actions={<Measured />}>
          {chart(fps, "line", "Frame rate, measured", "frames per second")}
        </Panel>
        <Panel title="Long tasks" actions={t.longTasks ? <Measured /> : <ProvenanceBadge kind="unavailable" />}>
          {t.longTasks ? chart(longTasks, "bar", "Long-task time per second, measured", "ms in long tasks") : <EmptyState title={NOT_SUPPORTED} hint="Long tasks are reported by Chromium-based browsers only." />}
        </Panel>
        <Panel title="JS heap" actions={t.memory ? <Measured /> : <ProvenanceBadge kind="unavailable" />}>
          {t.memory ? chart(heap, "line", "Used JS heap, measured", "MB") : <EmptyState title={NOT_SUPPORTED} hint="performance.memory is reported by Chromium-based browsers only." />}
        </Panel>
        <Panel title={`Replay buffer (limit ${bufferLimit})`} actions={<Measured />}>
          {chart(buffer, "line", "Events in the replay display buffer", "events")}
        </Panel>
        <Panel title="Replay events applied" actions={<Measured />}>
          {chart(applied, "bar", "Replay events applied per second in this browser", "events per second")}
        </Panel>
        <EnginePanel />
      </div>
    </div>
  );
}

/** GET /telemetry as supplied. A latency the API did not send is Unavailable, never 0. */
function EnginePanel() {
  const q = useEngineTelemetry();
  const t = q.data;
  const ms = (v: number | undefined) => (v === undefined ? <Missing what={NO_LATENCY} /> : <span className="font-mono">{v.toLocaleString("en-IN")} ms</span>);
  return (
    <Panel title="Engine API" actions={t && !q.isError ? <ProvenanceBadge kind="observed">Measured by the API</ProvenanceBadge> : <ProvenanceBadge kind="unavailable" />}>
      {getSource().mode === "fixture" && q.isError ? (
        <p className="p-3 text-xs"><Missing what={ENGINE_NOTE} /></p>
      ) : q.isError ? (
        isUnavailable(q.error) && !q.error.retryable ? (
          <p className="p-3 text-xs"><Missing what={`Engine telemetry: Unavailable: ${q.error.reason}.`} /></p>
        ) : (
          <ErrorState what="API telemetry" onRetry={() => void q.refetch()} error={q.error} />
        )
      ) : !t ? (
        <LoadingState />
      ) : (
        <div className="space-y-2 overflow-auto p-3 text-xs">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1" aria-label="API telemetry">
            <dt className="text-fg-muted">Request time, median</dt>
            <dd>{ms(t.latency_ms_p50)}</dd>
            <dt className="text-fg-muted">Request time, 95th percentile</dt>
            <dd>{ms(t.latency_ms_p95)}</dd>
            <dt className="text-fg-muted">Events logged</dt>
            <dd className="font-mono">{t.events_sent.toLocaleString("en-IN")}</dd>
            <dt className="text-fg-muted">First to last event</dt>
            <dd>{formatUtc(t.window_start)} to {formatUtc(t.window_end)}</dd>
            <dt className="text-fg-muted">Measured by</dt>
            <dd className="font-mono">{t.measured_by}</dd>
          </dl>
          <p className="text-[11px] text-fg-muted">{ENGINE_SCOPE}</p>
        </div>
      )}
    </Panel>
  );
}
