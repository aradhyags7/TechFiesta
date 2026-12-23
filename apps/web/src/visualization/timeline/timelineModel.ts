/**
 * What the Chronos timeline shows at the replay cursor. Pure, so the rules about
 * time are tested apart from the drawing:
 *
 * - transfers after the cursor are not drawn;
 * - an emergence record says when a ring was detected, so it cannot have
 *   existed before `detected_at`. Until the cursor reaches that time, neither
 *   its estimated nor its detected mark is drawn;
 * - snapshots are drawn at all times. They are seek targets, listed in the
 *   bottom bar too, and say nothing about what they will contain.
 */
import type { Emergence, Snapshot, Timeline, Transaction } from "@/api/generated/contracts";

export interface TimelineInput {
  snapshots: Snapshot[];
  transactions: Transaction[];
  /** null: the ring has no emergence record. undefined: still loading. A string: Unavailable, with the reason. */
  emergence: Emergence | null | undefined | string;
  /** The ring's intelligence/timeline record. null: none. undefined: still loading. */
  ringTimeline: Timeline | null | undefined;
  /** The replay cursor. Ignored when no replay is running. */
  cursor: string | null;
  replaying: boolean;
}

export interface SnapshotMark {
  id: string;
  at: string;
  t: number;
  reached: boolean;
  /** Listed in the ring's timeline record. null when there is no record. */
  inRing: boolean | null;
}

export type EmergenceMarks =
  | { state: "loading" }
  | { state: "unavailable"; reason: string }
  | { state: "none" }
  /** A record may exist, but not yet at the cursor. */
  | { state: "later" }
  | {
      state: "shown";
      estimatedAt: string;
      detectedAt: string;
      estimatedT: number;
      detectedT: number;
      /** Display only: detected_at minus estimated_at. */
      lagMinutes: number;
    };

export interface TimelineModel {
  /** Milliseconds, padded on both sides. */
  domain: [number, number];
  snapshots: SnapshotMark[];
  transfers: { id: string; t: number }[];
  emergence: EmergenceMarks;
  /** null when no replay is running: everything known is shown. */
  cursorT: number | null;
}

export function timelineModel({ snapshots, transactions, emergence, ringTimeline, cursor, replaying }: TimelineInput): TimelineModel {
  const cursorT = replaying && cursor ? Date.parse(cursor) : null;
  // A replay that has not delivered anything yet has reached no time at all.
  const reached = (t: number) => !replaying || (cursorT !== null && t <= cursorT);

  const inRing = ringTimeline ? new Set(ringTimeline.snapshot_ids) : null;
  const marks = snapshots
    .map((s): SnapshotMark => {
      const t = Date.parse(s.as_of);
      return { id: s.snapshot_id, at: s.as_of, t, reached: reached(t), inRing: inRing ? inRing.has(s.snapshot_id) : null };
    })
    .sort((a, b) => a.t - b.t || a.id.localeCompare(b.id));

  const transfers = transactions
    .map((tx) => ({ id: tx.transaction_id, t: Date.parse(tx.timestamp) }))
    .filter((tx) => reached(tx.t))
    .sort((a, b) => a.t - b.t);

  let marksOfEmergence: EmergenceMarks;
  if (emergence === undefined) marksOfEmergence = { state: "loading" };
  else if (typeof emergence === "string") marksOfEmergence = { state: "unavailable", reason: emergence };
  else if (emergence === null) marksOfEmergence = { state: "none" };
  else {
    const estimatedT = Date.parse(emergence.estimated_at);
    const detectedT = Date.parse(emergence.detected_at);
    marksOfEmergence = reached(detectedT)
      ? {
          state: "shown",
          estimatedAt: emergence.estimated_at,
          detectedAt: emergence.detected_at,
          estimatedT,
          detectedT,
          lagMinutes: Math.round((detectedT - estimatedT) / 60_000),
        }
      : { state: "later" };
  }

  const times = [
    ...marks.map((m) => m.t),
    ...transfers.map((tx) => tx.t),
    ...(marksOfEmergence.state === "shown" ? [marksOfEmergence.estimatedT, marksOfEmergence.detectedT] : []),
    ...(cursorT !== null ? [cursorT] : []),
  ];
  const lo = times.length ? Math.min(...times) : 0;
  const hi = times.length ? Math.max(...times) : 0;
  const pad = Math.max((hi - lo) * 0.03, 60_000);
  return { domain: [lo - pad, hi + pad], snapshots: marks, transfers, emergence: marksOfEmergence, cursorT };
}

/** The snapshot whose graph Chronos shows: the newest the replay has reached, or without a replay the one open (else the latest). */
export function shownSnapshot(
  sorted: Snapshot[],
  { replaying, cursor, openSnapshotId }: { replaying: boolean; cursor: string | null; openSnapshotId: string | null },
): Snapshot | null {
  if (!replaying) return sorted.find((s) => s.snapshot_id === openSnapshotId) ?? sorted.at(-1) ?? null;
  if (!cursor) return null;
  const at = Date.parse(cursor);
  return sorted.findLast((s) => Date.parse(s.as_of) <= at) ?? null;
}
