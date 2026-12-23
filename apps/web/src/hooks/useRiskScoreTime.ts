/**
 * The time risk scores are asked for. Live: the replay time while a replay is
 * loaded (playing, paused, recovering or ended), "now" only when none is, and
 * nothing while a started replay has no time yet: asking for "now" then would
 * bring scores from after the replay. Fixture: no time; the fixture holds every
 * score and the views keep those at or before the cursor (scoresAsOf).
 */
import { useEffect, useRef, useState } from "react";
import { useSourceMode } from "@/api/client";
import type { SourceMode } from "@/api/source";
import { isReplaying, usePlayback, type PlaybackState } from "@/stores/playback";

/** `asOf` undefined: the latest score at or before now. */
export type ScoreTime = { ask: false } | { ask: true; asOf: string | undefined };

export function scoreTime(mode: SourceMode, playback: Pick<PlaybackState, "status" | "asOf">): ScoreTime {
  if (mode !== "live" || !isReplaying(playback)) return { ask: true, asOf: undefined };
  return playback.asOf ? { ask: true, asOf: playback.asOf } : { ask: false };
}

/**
 * A live stream moves the replay time with every event, and a reconnect replays
 * a burst of them. The time asked for follows it at most once a second, and the
 * last move always lands, so a paused replay is asked about at its own time.
 */
export const SCORE_TIME_STEP_MS = 1000;

export function useRiskScoreTime(): ScoreTime {
  const mode = useSourceMode();
  const status = usePlayback((s) => s.status);
  const asOf = usePlayback((s) => s.asOf);
  const generation = usePlayback((s) => s.generation);
  const target = scoreTime(mode, { status, asOf });
  const replayAt = target.ask ? (target.asOf ?? null) : null;
  const throttled = useThrottledTime(replayAt, `${mode}:${generation}`, SCORE_TIME_STEP_MS);
  return target.ask && target.asOf ? { ask: true, asOf: throttled ?? target.asOf } : target;
}

/**
 * `value`, changed at most once per `ms`. The first time after none, and any time
 * in a new epoch (source mode, replay generation), shows at once.
 */
function useThrottledTime(value: string | null, epoch: string, ms: number): string | null {
  const [shown, setShown] = useState({ value, epoch });
  const lastAt = useRef(0);
  const immediate = shown.epoch !== epoch || shown.value === null || value === null;
  useEffect(() => {
    if (shown.value === value && shown.epoch === epoch) return;
    const wait = immediate ? 0 : Math.max(0, lastAt.current + ms - Date.now());
    const id = setTimeout(() => {
      lastAt.current = Date.now();
      setShown({ value, epoch });
    }, wait);
    return () => clearTimeout(id);
  }, [value, epoch, shown, immediate, ms]);
  return immediate ? value : shown.value;
}
