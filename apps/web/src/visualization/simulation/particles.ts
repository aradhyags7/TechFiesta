/**
 * Bookkeeping for the money-movement animation, without any rendering. A particle
 * is decoration for one applied event: skipping one never touches the record,
 * which stays in the playback store and the query cache.
 */
import type { EventEnvelope, Transaction } from "@/api/generated/contracts";

export const MAX_PARTICLES = 200;
export const PARTICLE_MS = 900;
/** Give up on a particle whose accounts have no position after this long. */
const WAIT_MS = 3000;

export interface Particle {
  eventId: string;
  source: string;
  target: string;
  addedAt: number;
  /** Set on the first frame where both ends have a position. */
  startedAt: number | null;
}

export class ParticleField {
  private live = new Map<string, Particle>();
  /** Events not animated because the cap was reached. */
  skipped = 0;

  constructor(readonly max = MAX_PARTICLES) {}

  get size() {
    return this.live.size;
  }

  add(event: EventEnvelope<Transaction>, now: number): boolean {
    if (this.live.has(event.event_id)) return false;
    if (this.live.size >= this.max) {
      this.skipped++;
      return false;
    }
    this.live.set(event.event_id, {
      eventId: event.event_id,
      source: event.payload.source_account_id,
      target: event.payload.destination_account_id,
      addedAt: now,
      startedAt: null,
    });
    return true;
  }

  /** Calls `draw` with each particle's progress (0–1) and removes finished ones. */
  step(now: number, isPlaced: (accountId: string) => boolean, draw: (p: Particle, progress: number) => void) {
    for (const p of this.live.values()) {
      if (p.startedAt === null) {
        if (isPlaced(p.source) && isPlaced(p.target)) p.startedAt = now;
        else if (now - p.addedAt > WAIT_MS) this.live.delete(p.eventId);
      }
      if (p.startedAt === null) continue;
      const progress = (now - p.startedAt) / PARTICLE_MS;
      if (progress >= 1) this.live.delete(p.eventId);
      else draw(p, progress);
    }
  }

  clear() {
    this.live.clear();
    this.skipped = 0;
  }
}
