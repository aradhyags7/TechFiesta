import type { QueryClient } from "@tanstack/react-query";
import { fixtureSource, getSource, setSource } from "./client";
import { createHttpSource } from "./httpSource";
import type { SourceMode } from "./source";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

/**
 * Moves between the synthetic fixture and the live API. Nothing carries over:
 * the replay starts a new generation, the open case and selection are cleared,
 * and every cached answer and submitted mutation is dropped, so no fixture record
 * can show in live mode or the other way round. Fixture is the default and the
 * choice is not stored.
 */
export async function switchSource(mode: SourceMode, qc: QueryClient): Promise<void> {
  if (getSource().mode === mode) return;
  usePlayback.getState().reset();
  useInvestigation.getState().reset();
  await qc.cancelQueries();
  qc.getMutationCache().clear();
  setSource(mode === "live" ? createHttpSource() : fixtureSource);
  await qc.resetQueries();
}
