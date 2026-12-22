/**
 * Step back, play or pause, and step forward through the snapshots, with the
 * replay time. Drives the one playback store through useSeek, so it behaves
 * exactly like the bottom bar. Shared by Chronos and the Lab.
 */
import { Pause, Play, StepBack, StepForward } from "lucide-react";
import { Button } from "@/components/ui/button";
import { stepTarget, useSeek } from "@/hooks/useSeek";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { isReplaying, usePlayback } from "@/stores/playback";
import { formatUtc } from "@/utils/time";

export function ReplayControls({ disabled = false }: { disabled?: boolean }) {
  const { status, play, pause } = usePlayback();
  const cursor = useReplayCursor();
  const replaying = isReplaying({ status, asOf: cursor });
  const { snapshots, seek } = useSeek();
  const back = stepTarget(snapshots, replaying ? cursor : null, -1);
  const next = stepTarget(snapshots, replaying ? cursor : null, 1);
  const running = status === "playing" || status === "buffering";

  return (
    <>
      <div className="flex items-center gap-1" role="group" aria-label="Replay controls">
        <Button
          size="icon"
          variant="outline"
          aria-label={back ? `Step back to ${back.snapshot_id}` : "Step back"}
          disabled={disabled || !back}
          onClick={() => back && void seek(back)}
        >
          <StepBack />
        </Button>
        {running ? (
          <Button size="icon" variant="outline" aria-label="Pause replay" disabled={disabled} onClick={pause}><Pause /></Button>
        ) : (
          <Button size="icon" variant="outline" aria-label="Play replay" disabled={disabled || status === "ended"} onClick={play}><Play /></Button>
        )}
        <Button
          size="icon"
          variant="outline"
          aria-label={next ? `Step forward to ${next.snapshot_id}` : "Step forward"}
          disabled={disabled || !next}
          onClick={() => next && void seek(next)}
        >
          <StepForward />
        </Button>
      </div>
      <span className="font-mono text-xs text-fg-muted" aria-live="polite">
        {status === "buffering" ? "Loading snapshot…" : replaying ? `Cursor ${formatUtc(cursor)}` : "No replay running"}
      </span>
    </>
  );
}
