/** Bottom strip: play / pause / seek / speed / as-of. Drives the replay driver. */
import { useEffect, useRef } from "react";
import { Pause, Play, RotateCcw, SkipBack } from "lucide-react";
import { usePlayback } from "@/stores/playback";
import { useTransactions } from "@/api/queries";
import { useSeek } from "@/hooks/useSeek";
import { createFixtureReplay } from "@/visualization/simulation/fixtureReplay";
import { watchReplay } from "@/visualization/simulation/replayWatch";
import { useInvestigation } from "@/stores/investigation";
import { formatUtc } from "@/utils/time";
import { Button } from "@/components/ui/button";

export function PlaybackBar() {
  const { status, speed, asOf, events, play, pause, setSpeed, reset, generation } = usePlayback();
  const setSnapshot = useInvestigation((s) => s.setSnapshot);
  const transactions = useTransactions().data;
  const { snapshots: sorted, seek } = useSeek();
  // One driver per (data, status, generation, speed). Restarting resumes from the
  // current as-of cursor, and cleanup guarantees a single render loop.
  const endAt = sorted.at(-1)?.as_of;
  useEffect(() => {
    if (!transactions || status !== "playing") return;
    const driver = createFixtureReplay(transactions, { endAt });
    driver.start();
    return () => driver.stop();
  }, [transactions, status, generation, speed, endAt]);

  // Separate from the driver on purpose: it has to notice when the driver never runs.
  const loaded = useRef(transactions);
  useEffect(() => {
    loaded.current = transactions;
  }, [transactions]);
  useEffect(
    () => watchReplay((from) => loaded.current?.filter((t) => !from || t.timestamp > from).length ?? null),
    [],
  );

  return (
    <footer className="flex h-12 shrink-0 items-center gap-3 border-t border-border bg-surface px-3 text-xs" aria-label="Playback controls">
      {/* "buffering": a seek is loading its snapshot and will resume. */}
      {status === "playing" || status === "buffering" ? (
        <Button size="icon" variant="outline" aria-label="Pause" onClick={pause}><Pause /></Button>
      ) : (
        <Button size="icon" variant="outline" aria-label="Play" onClick={play} disabled={status === "ended"}><Play /></Button>
      )}
      <Button size="icon" variant="ghost" aria-label="Reset replay" onClick={() => { reset(); setSnapshot(null); }}><RotateCcw /></Button>

      <label className="flex items-center gap-1 text-fg-muted">
        Speed
        <select className="rounded border border-border bg-surface-2 px-1 py-0.5 text-fg" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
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

      <div className="ml-auto flex shrink-0 items-center gap-4 font-mono text-fg-muted">
        <span>status: <span className="text-fg">{status}</span></span>
        <span>gen: {generation}</span>
        <span>events: {events.length}</span>
        <span>as-of: <span className="text-fg">{asOf ? formatUtc(asOf) : "—"}</span></span>
      </div>
    </footer>
  );
}
