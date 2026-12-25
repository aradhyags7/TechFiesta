/** Bottom strip: play / pause / seek / speed / as-of. Drives the replay driver. */
import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Pause, RotateCcw, SkipBack } from "lucide-react";
import { showsPause, usePlayback } from "@/stores/playback";
import { useTransactions } from "@/api/queries";
import { getSource, useSourceMode } from "@/api/client";
import { createRun, getRunStatus, type RunStatus } from "@/api/httpSource";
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
const POLL_INTERVAL_MS = 1500;
const MAX_POLL_ATTEMPTS = 60;

interface ActiveLiveRun {
  runId: string;
  snapshotId: string;
  caseId: string;
  status: RunStatus;
  lastEvent: string | null;
  error: string | null;
}

function makeIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `live-demo-${crypto.randomUUID()}`;
  }
  return `live-demo-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function PlaybackBar() {
  const { status, speed, asOf, events, play, pause, setSpeed, reset, generation, dropped } = usePlayback();
  const live = useSourceMode() === "live";
  const qc = useQueryClient();
  const setSnapshot = useInvestigation((s) => s.setSnapshot);
  const openCase = useInvestigation((s) => s.openCase);
  const transactions = useTransactions().data;
  const { snapshots: sorted, seek } = useSeek();

  const [activeRun, setActiveRun] = useState<ActiveLiveRun | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const activeRunIdRef = useRef<string | null>(null);
  const mountedRef = useRef(true);
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearPoll = useCallback(() => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearPoll();
    };
  }, [clearPoll]);

  const isRunInFlight = submitting || activeRun?.status === "queued" || activeRun?.status === "running";

  const handleRunCompletion = useCallback(
    (completed: ActiveLiveRun) => {
      clearPoll();
      activeRunIdRef.current = null;
      getSource().refresh?.();
      void qc.invalidateQueries();
      openCase({
        caseId: completed.caseId,
        ringId: null,
        runId: completed.runId,
        snapshotId: completed.snapshotId,
      });
    },
    [clearPoll, openCase, qc],
  );

  const startStatusPolling = useCallback(
    (initial: ActiveLiveRun) => {
      clearPoll();
      let attempts = 0;

      const poll = async () => {
        if (!mountedRef.current || activeRunIdRef.current !== initial.runId) return;
        attempts++;
        try {
          const st = await getRunStatus(initial.runId);
          if (!mountedRef.current || activeRunIdRef.current !== initial.runId) return;
          const next: ActiveLiveRun = {
            runId: st.run_id,
            snapshotId: st.snapshot_id,
            caseId: st.case_id ?? initial.caseId,
            status: st.status,
            lastEvent: null,
            error: null,
          };
          setActiveRun((prev) =>
            prev && prev.runId === initial.runId
              ? { ...next, lastEvent: prev.lastEvent }
              : next,
          );
          if (st.status === "completed") {
            handleRunCompletion(next);
            return;
          }
          if (st.status === "failed") {
            clearPoll();
            activeRunIdRef.current = null;
            setActiveRun((prev) =>
              prev && prev.runId === initial.runId
                ? { ...prev, status: "failed", error: "Live run failed" }
                : prev,
            );
            return;
          }
        } catch (err) {
          if (!mountedRef.current || activeRunIdRef.current !== initial.runId) return;
          clearPoll();
          activeRunIdRef.current = null;
          setActiveRun((prev) =>
            prev && prev.runId === initial.runId
              ? { ...prev, status: "failed", error: err instanceof Error ? err.message : "Failed to poll run status" }
              : prev,
          );
          return;
        }
        if (attempts >= MAX_POLL_ATTEMPTS) {
          clearPoll();
          activeRunIdRef.current = null;
          setActiveRun((prev) =>
            prev && prev.runId === initial.runId
              ? { ...prev, status: "failed", error: "Live run status polling timed out" }
              : prev,
          );
          return;
        }
        pollTimerRef.current = setTimeout(() => void poll(), POLL_INTERVAL_MS);
      };

      pollTimerRef.current = setTimeout(() => void poll(), POLL_INTERVAL_MS);
    },
    [clearPoll, handleRunCompletion],
  );

  const handleRunLiveDemo = useCallback(async () => {
    if (!live) {
      play();
      return;
    }
    if (isRunInFlight) return;
    setSubmitting(true);
    setActiveRun(null);
    try {
      const created = await createRun({
        dataset_id: "sim-live-demo",
        currency: "USD",
        idempotency_key: makeIdempotencyKey(),
      });
      if (!mountedRef.current) return;
      const run: ActiveLiveRun = {
        runId: created.run_id,
        snapshotId: created.snapshot_id,
        caseId: created.case_id,
        status: created.status,
        lastEvent: null,
        error: null,
      };
      activeRunIdRef.current = created.run_id;
      setActiveRun(run);
      play();
      if (created.status === "completed") {
        handleRunCompletion(run);
      } else if (created.status !== "failed") {
        startStatusPolling(run);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setActiveRun({
        runId: "",
        snapshotId: "",
        caseId: "",
        status: "failed",
        lastEvent: null,
        error: err instanceof Error ? err.message : "Failed to start live run",
      });
    } finally {
      if (mountedRef.current) setSubmitting(false);
    }
  }, [handleRunCompletion, isRunInFlight, live, play, startStatusPolling]);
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
      onEvent: (eventType, runId) => {
        if (activeRunIdRef.current && runId === activeRunIdRef.current) {
          setActiveRun((prev) =>
            prev && prev.runId === runId ? { ...prev, lastEvent: eventType } : prev,
          );
        }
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
        <Button
          size="sm"
          variant="outline"
          className="font-semibold tracking-wide uppercase"
          onClick={() => void handleRunLiveDemo()}
          disabled={status === "ended" || (live && isRunInFlight)}
        >
          {live && isRunInFlight ? "Running..." : "Run live demo"}
        </Button>
      )}
      <Button size="icon" variant="ghost" aria-label="Reset replay" onClick={() => { clearPoll(); activeRunIdRef.current = null; setActiveRun(null); reset(); setSnapshot(null); }}><RotateCcw /></Button>

      {live ? (
        <span className="text-fg-muted">
          {activeRun
            ? activeRun.error
              ? `Live run error: ${activeRun.error}`
              : `Live run ${activeRun.status}${activeRun.runId ? ` (${activeRun.runId})` : ""}${activeRun.lastEvent ? ` · ${activeRun.lastEvent}` : ""}`
            : "Speed and seek: Unavailable in live mode (no seek route yet, H-018)"}
        </span>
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
