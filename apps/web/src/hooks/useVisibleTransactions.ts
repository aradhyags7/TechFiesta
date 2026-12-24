/**
 * Loaded transactions up to the replay cursor. Display-only: in live mode the
 * authoritative snapshot must be fetched on seek instead.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useTransactions } from "@/api/queries";
import { usePlayback } from "@/stores/playback";

/** While playing, views catch up with the cursor this often instead of on every event. */
const REFRESH_MS = 200;

export function useVisibleTransactions(txCursor?: string) {
  const query = useTransactions(undefined, txCursor);
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const visible = useMemo(() => {
    const all = query.data ?? [];
    if (asOf) return all.filter((t) => t.timestamp <= asOf);
    return status === "idle" ? all : [];
  }, [query.data, asOf, status]);
  return { query, visible, asOf };
}

/** The store's cursor, refreshed at most every REFRESH_MS while playing. */
export function useReplayCursor(): string | null {
  const [cursor, setCursor] = useState(() => usePlayback.getState().asOf);
  const generation = useRef(usePlayback.getState().generation);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      setCursor(usePlayback.getState().asOf);
    };
    const onChange = () => {
      const s = usePlayback.getState();
      // Seeks, resets and pauses show at once, so nothing from the future lingers.
      if (s.generation !== generation.current || s.status !== "playing") {
        generation.current = s.generation;
        flush();
      } else {
        timer ??= setTimeout(flush, REFRESH_MS);
      }
    };
    onChange();
    const unsubscribe = usePlayback.subscribe(onChange);
    return () => {
      unsubscribe();
      if (timer) clearTimeout(timer);
    };
  }, []);
  return cursor;
}
