/**
 * Reports a replay that is playing but delivers nothing. Seen once during
 * performance runs, cause unknown (docs/PERFORMANCE.md). It watches the store,
 * not the driver, so it also notices a driver that never started.
 *
 * Every message starts with "[replay]" and holds only counts and playback state.
 */
import { usePlayback } from "@/stores/playback";

/** The fixture driver sends its first event at once, so 3 s of nothing is a fault, not a quiet period. */
export const STALL_MS = 3000;

/** `remaining` returns how many loaded events lie after the cursor, or null while none are loaded. */
export function watchReplay(remaining: (asOf: string | null) => number | null): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let seenAtPlay = 0;

  const disarm = () => {
    if (timer) clearTimeout(timer);
    timer = null;
  };
  const report = () => {
    disarm();
    const { status, generation, asOf, speed } = usePlayback.getState();
    const left = remaining(asOf);
    if (left === 0) return; // nothing after the cursor, so an empty replay is correct
    console.warn(
      `[replay] No events applied since play was pressed. ${JSON.stringify({ status, generation, asOf, speed, remaining: left ?? "transactions not loaded" })}`,
    );
  };
  const arm = () => {
    disarm();
    seenAtPlay = usePlayback.getState().seen.size;
    timer = setTimeout(report, STALL_MS);
  };

  if (usePlayback.getState().status === "playing") arm();
  const unsubscribe = usePlayback.subscribe((s, prev) => {
    const changed = s.status !== prev.status || s.generation !== prev.generation;
    if (changed) {
      console.debug(`[replay] ${prev.status} -> ${s.status}, generation ${s.generation}, as of ${s.asOf ?? "start"}`);
      if (s.status === "playing") return arm();
    }
    if (!timer) return;
    if (s.seen.size > seenAtPlay) disarm();
    else if (s.status === "ended") report();
    else if (s.status !== "playing") disarm();
  });

  return () => {
    unsubscribe();
    disarm();
  };
}
