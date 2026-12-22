/**
 * Fixture replay driver: emits transactions.ingested envelopes in event-time
 * order at `speed` x real time (compressed), then runs the clock on to `endAt`.
 * Stand-in for Shrikar's stream.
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

export interface ReplayOptions {
  /**
   * When to stop: the last snapshot's time. If it is later than the last
   * transfer, the clock runs on to it with no event, so what was analysed at
   * that snapshot appears before the replay ends.
   */
  endAt?: string;
}

const minutesBetween = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 60_000;

export function createFixtureReplay(transactions: Transaction[], { endAt }: ReplayOptions = {}): ReplayDriver {
  const ordered = [...transactions].sort((a, b) => a.timestamp.localeCompare(b.timestamp));
  let timer: ReturnType<typeof setTimeout> | null = null;
  const endsLater = (at: string | null) => !!endAt && (!at || Date.parse(endAt) > Date.parse(at));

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

    const wait = (a: string, b: string) => Math.max(30, (minutesBetween(a, b) * MS_PER_SIM_MINUTE) / usePlayback.getState().speed);

    const step = () => {
      const state = usePlayback.getState();
      if (state.generation !== generation || state.status !== "playing") return stop();
      const next = queue.shift();
      if (!next) {
        // Only the clock moves here. No event is made up for the gap.
        if (endsLater(state.asOf)) state.advanceClock(generation, endAt!);
        state.setStatus("ended");
        return stop();
      }
      state.apply(generation, toEnvelope(next));
      const following = queue[0]?.timestamp ?? (endsLater(next.timestamp) ? endAt! : null);
      timer = setTimeout(step, following ? wait(next.timestamp, following) : 50);
    };
    // Started after the last transfer: the clock still runs on to `endAt` at the replay speed.
    timer = setTimeout(step, queue.length === 0 && from && endsLater(from) ? wait(from, endAt!) : 0);
  };

  return { start, stop };
}
