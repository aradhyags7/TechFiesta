/** Display-only counts over what this browser has loaded. Not backend aggregates. */
import type { Transaction } from "@/api/generated/contracts";
import { ARRIVAL_WINDOW_S, type ArrivalBucket } from "@/stores/playback";

/** [time in ms, count] */
export type Point = [number, number];

const MINUTE = 60_000;
/** Longest span charted by minute. Older minutes are left out, never merged. */
export const MAX_MINUTES = 24 * 60;

/** Transactions per minute of event time. Minutes without any are a real 0 for the loaded events. */
export function transactionsPerMinute(transactions: Transaction[]): Point[] {
  const counts = new Map<number, number>();
  let first = Infinity;
  let last = -Infinity;
  for (const t of transactions) {
    const minute = Math.floor(Date.parse(t.timestamp) / MINUTE);
    counts.set(minute, (counts.get(minute) ?? 0) + 1);
    first = Math.min(first, minute);
    last = Math.max(last, minute);
  }
  const points: Point[] = [];
  for (let m = Math.max(first, last - MAX_MINUTES + 1); m <= last; m++) points.push([m * MINUTE, counts.get(m) ?? 0]);
  return points;
}

/** Events applied in each of the last 60 full seconds of wall-clock time. */
export function eventsPerSecond(arrivals: ArrivalBucket[], nowSecond: number): Point[] {
  const counts = new Map(arrivals.map((a) => [a.second, a.count]));
  return Array.from({ length: ARRIVAL_WINDOW_S }, (_, i) => {
    const second = nowSecond - ARRIVAL_WINDOW_S + i;
    return [second * 1000, counts.get(second) ?? 0];
  });
}
