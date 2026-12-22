/**
 * M7 · Telemetry. Two kinds, never mixed: what this browser measured while the
 * view is open (frame rate, long tasks, JS heap, the replay display buffer), and
 * what the engine would supply (stream latency and throughput), which has no
 * contract yet and so is Unavailable. One measure per chart.
 */
import { useMemo } from "react";
import { EmptyState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Badge } from "@/components/ui/badge";
import { Panel } from "@/components/ui/panel";
import { useBrowserTelemetry, WINDOW_SAMPLES, type TelemetrySample } from "@/hooks/useBrowserTelemetry";
import { streamLabel, useStreamState } from "@/hooks/useStreamState";
import { usePlayback } from "@/stores/playback";
import type { Point } from "@/visualization/charts/series";
import { TimeSeriesChart } from "@/visualization/charts/TimeSeriesChart";

export const ENGINE_NOTE = "Engine stream latency and throughput: Unavailable (awaiting Shrikar, H-015).";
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
        <Panel title="Engine stream" actions={<ProvenanceBadge kind="unavailable" />}>
          <p className="p-3 text-xs"><Missing what={ENGINE_NOTE} /></p>
        </Panel>
      </div>
    </div>
  );
}
