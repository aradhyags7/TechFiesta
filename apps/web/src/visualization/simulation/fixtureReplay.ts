/**
 * Fixture replay driver: emits transactions.ingested envelopes in event-time
 * order at `speed` x real time (compressed). Stand-in for Shrikar's stream.
 * Replace with a WebSocket/SSE driver with the same start/stop contract.
 */
import type { EventEnvelope, Transaction } from "@/api/generated/contracts";
import { usePlayback } from "@/stores/playback";

export interface ReplayDriver {
  start: () => void;
  stop: () => void;
}

/** Wall-clock ms per simulated minute at speed 1. */
const MS_PER_SIM_MINUTE = 150;

export function toEnvelope(t: Transaction, runId = "fixture-replay"): EventEnvelope<Transaction> {
  return {
    event_id: `evt-${t.transaction_id}`,
    schema_version: "1.0.0",
    subject: "transactions.ingested",
    occurred_at: t.timestamp,
    run_id: runId,
    payload: t,
  };
}

export function createFixtureReplay(transactions: Transaction[]): ReplayDriver {
  const ordered = [...transactions].sort((a, b) => a.timestamp.localeCompare(b.timestamp));
  let timer: ReturnType<typeof setTimeout> | null = null;

  const stop = () => {
    if (timer) clearTimeout(timer);
    timer = null;
  };

  const start = () => {
    stop();
    const pb = usePlayback.getState();
    const generation = pb.generation;
    const from = pb.asOf;
    const queue = ordered.filter((t) => !from || t.timestamp > from);

    const step = () => {
      const state = usePlayback.getState();
      if (state.generation !== generation || state.status !== "playing") return stop();
      const next = queue.shift();
      if (!next) {
        state.setStatus("ended");
        return stop();
      }
      state.apply(generation, toEnvelope(next));
      const following = queue[0];
      if (!following) {
        timer = setTimeout(step, 50);
        return;
      }
      const gapMin = (Date.parse(following.timestamp) - Date.parse(next.timestamp)) / 60_000;
      timer = setTimeout(step, Math.max(30, (gapMin * MS_PER_SIM_MINUTE) / state.speed));
    };
    timer = setTimeout(step, 0);
  };

  return { start, stop };
}
