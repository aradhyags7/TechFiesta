/**
 * Live-mode settings read once from the env (apps/web/.env.local). Kept in one
 * object so a browser test can set the generation without a rebuild.
 */

/** The server generation, or null when unset or not an integer >= 1. */
export function parseGeneration(raw: string | undefined): number | null {
  if (!raw || !/^\d+$/.test(raw.trim())) return null;
  const n = Number(raw.trim());
  return Number.isSafeInteger(n) && n >= 1 ? n : null;
}

export const liveConfig = {
  /** Optional, dev only: pins the replayed generation. Unset, the newest one the API lists is replayed. */
  serverGeneration: parseGeneration(import.meta.env.VITE_STRATUM_REPLAY_GENERATION as string | undefined),
};
