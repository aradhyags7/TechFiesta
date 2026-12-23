/** Bottom strip: play / pause / seek / speed / as-of. Drives the replay driver. */
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Pause, RotateCcw, SkipBack } from "lucide-react";
import { showsPause, usePlayback } from "@/stores/playback";
import { useTransactions } from "@/api/queries";
import { getSource, useSourceMode } from "@/api/client";
import { useSeek } from "@/hooks/useSeek";
import { createFixtureReplay } from "@/visualization/simulation/fixtureReplay";
import { watchReplay } from "@/visualization/simulation/replayWatch";
import { createLiveReplay } from "@/visualization/simulation/liveReplay";
import { liveConfig } from "@/api/liveConfig";
import { useInvestigation } from "@/stores/investigation";
import { formatUtc } from "@/utils/time";
import { Button } from "@/components/ui/button";

/** Live: reconnecting and stale are still running, so the driver keeps its retry loop. */
const LIVE_RUNNING = new Set(["playing", "reconnecting", "stale"]);

export function PlaybackBar() {
  const { status, speed, asOf, events, play, pause, setSpeed, reset, generation, dropped } = usePlayback();
  const live = useSourceMode() === "live";
  const qc = useQueryClient();
  const setSnapshot = useInvestigation((s) => s.setSnapshot);
  const transactions = useTransactions().data;
  const { snapshots: sorted, seek } = useSeek();
  // One driver per (data, status, generation, speed). Restarting resumes from the
  // current as-of cursor, and cleanup guarantees a single render loop.
  const endAt = sorted.at(-1)?.as_of;
  useEffect(() => {
    if (live || !transactions || status !== "playing") return;
    const driver = createFixtureReplay(transactions, { endAt });
    driver.start();
    return () => driver.stop();
  }, [live, transactions, status, generation, speed, endAt]);

  // Live: one driver per generation while running. A seek or reset (new
  // generation) replaces it; pausing stops it, and Play resumes from the cursor.
  const liveRunning = live && LIVE_RUNNING.has(status);
  useEffect(() => {
    if (!liveRunning) return;
    let refresh: ReturnType<typeof setTimeout> | null = null;
    // A reconnect or a restarted stream also asks again for answers the source
    // keeps (live: /snapshots, even a failed one), then reloads the records shown.
    const reload = () => {
      getSource().refresh?.();
      void qc.invalidateQueries();
    };
    const driver = createLiveReplay({
      serverGeneration: liveConfig.serverGeneration,
      // The server could not resume: the stream restarted, so reload the records shown.
      onReplaced: reload,
      onReconnected: reload,
      // Cases, rings or results changed on the server: reload, at most once a second.
      onEvent: () => {
        refresh ??= setTimeout(() => {
          refresh = null;
          void qc.invalidateQueries();
        }, 1000);
      },
    });
    driver.start();
    return () => {
      driver.stop();
      if (refresh) clearTimeout(refresh);
    };
  }, [liveRunning, generation, qc]);

  // Separate from the driver on purpose: it has to notice when the driver never runs.
  const loaded = useRef(transactions);
  useEffect(() => {
    loaded.current = transactions;
  }, [transactions]);
  // Fixture only: a quiet live stream is not a fault.
  useEffect(
    () => (live ? undefined : watchReplay((from) => loaded.current?.filter((t) => !from || t.timestamp > from).length ?? null)),
    [live],
  );

  return (
    <footer className="flex h-12 shrink-0 items-center gap-3 border-t border-border bg-surface px-3 text-xs" aria-label="Playback controls">
      {/* "buffering": a seek is loading its snapshot and will resume. */}
      {showsPause(status) ? (
        <Button size="icon" variant="outline" aria-label="Pause" onClick={pause}><Pause /></Button>
      ) : (
        <Button size="sm" variant="outline" className="font-semibold tracking-wide uppercase" onClick={play} disabled={status === "ended"}>Run live demo</Button>
      )}
      <Button size="icon" variant="ghost" aria-label="Reset replay" onClick={() => { reset(); setSnapshot(null); }}><RotateCcw /></Button>

      {live ? (
        <span className="text-fg-muted">Speed and seek: Unavailable in live mode (no seek route yet, H-018)</span>
      ) : (
        <>
          <label className="flex items-center gap-1 text-fg-muted">
            Speed
            <select className="rounded border border-control bg-surface-2 px-1 py-0.5 text-fg" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
              {[0.5, 1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}×</option>)}
            </select>
          </label>

          <div className="flex min-w-0 items-center gap-1 overflow-x-auto" role="group" aria-label="Seek to snapshot">
            <SkipBack className="size-3.5 text-fg-muted" />
            {sorted.map((s) => (
              <Button key={s.snapshot_id} size="sm" variant="ghost" onClick={() => void seek(s)}>
                {s.snapshot_id} · {formatUtc(s.as_of)}
              </Button>
            ))}
          </div>
        </>
      )}

      <div className="ml-auto flex shrink-0 items-center gap-4 font-mono text-fg-muted">
        {/* Announced politely when it changes; the event count and time are not, to keep it quiet. */}
        <span role="status" aria-live="polite" aria-atomic="true">status: <span className="text-fg">{status}</span></span>
        <span>gen: {generation}</span>
        <span>events: {events.length}</span>
        {live && dropped.outsideContract > 0 && (
          <span title="Live events outside the contract, not applied. Display-only count.">not applied: {dropped.outsideContract} outside contract</span>
        )}
        <span>as-of: <span className="text-fg">{asOf ? formatUtc(asOf) : "—"}</span></span>
      </div>
    </footer>
  );
}
