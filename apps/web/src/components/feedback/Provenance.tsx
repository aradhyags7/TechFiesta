/**
 * Evidence-first status labels (plan §06). Use these instead of ad-hoc text so
 * observed / inferred / simulated / incomplete always read the same everywhere.
 */
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getSource } from "@/api/client";
import { isApiProblem, isUnavailable } from "@/api/http";
import { useStreamState } from "@/hooks/useStreamState";
import { usePlayback } from "@/stores/playback";
import { formatUtc } from "@/utils/time";

export type Provenance = "observed" | "attributed" | "inferred" | "predicted" | "simulated" | "incomplete" | "synthetic" | "unavailable";

const MAP: Record<Provenance, { tone: React.ComponentProps<typeof Badge>["tone"]; label: string }> = {
  observed: { tone: "accent", label: "Observed" },
  attributed: { tone: "accent", label: "Attributed (AFCE)" },
  inferred: { tone: "inferred", label: "Inferred" },
  predicted: { tone: "review", label: "Predicted" },
  simulated: { tone: "simulated", label: "Hypothetical" },
  incomplete: { tone: "review", label: "Incomplete" },
  synthetic: { tone: "simulated", label: "Synthetic data" },
  unavailable: { tone: "neutral", label: "Unavailable" },
};

export function ProvenanceBadge({ kind, children }: { kind: Provenance; children?: React.ReactNode }) {
  const m = MAP[kind];
  return <Badge tone={m.tone}>{children ?? m.label}</Badge>;
}

/** Render for any missing value. Never substitute 0 or a guess. */
export function Missing({ what = "Unavailable" }: { what?: string }) {
  return <span className="italic text-fg-muted">{what}</span>;
}

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return <div className="p-4 text-sm text-fg-muted animate-pulse">{label}</div>;
}

/**
 * A request failed. Not the same as an empty result, so it always says so.
 * Live mode: a route the API does not serve, or an answer outside the contract,
 * shows "Unavailable" with the reason, and Try again only when the source keeps
 * that answer (`retryable`, live /snapshots); an API error shows the server's
 * code and message as sent.
 */
export function ErrorState({ what, onRetry, error }: { what: string; onRetry: () => void; error?: unknown }) {
  // Try again also asks again for answers the source keeps (live: /snapshots).
  const retry = () => {
    getSource().refresh?.();
    onRetry();
  };
  if (isUnavailable(error)) {
    return (
      <div role="status" className="flex h-full flex-col items-center justify-center gap-1 p-6 text-center">
        <p className="text-sm text-fg">
          <strong>Unavailable</strong>: {what}
        </p>
        <p className="max-w-md break-words text-xs text-fg-muted">{error.message}</p>
        {/* Only an answer the source keeps can change by asking again. */}
        {error.retryable && <Button size="sm" variant="outline" className="mt-1" onClick={retry}>Try again</Button>}
      </div>
    );
  }
  return (
    <div role="alert" className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
      <p className="text-sm text-fg">Couldn't load {what}</p>
      {isApiProblem(error) && <p className="max-w-md break-words font-mono text-xs text-fg-muted">{error.message}</p>}
      <Button size="sm" variant="outline" onClick={retry}>Try again</Button>
    </div>
  );
}

const NOTICE: Partial<Record<ReturnType<typeof useStreamState>, string>> = {
  disconnected: "Event stream disconnected.",
  reconnecting: "Reconnecting to the event stream…",
  stale: "Event stream stale: nothing received for 10 s, not even a heartbeat.",
};

/**
 * Banner for a lost, stale or recovering event stream, with the server's error
 * when it stopped (common/error code and message, as sent). Renders nothing otherwise.
 */
export function StreamNotice() {
  const state = useStreamState();
  const asOf = usePlayback((s) => s.asOf);
  const problem = usePlayback((s) => s.streamProblem);
  const title = NOTICE[state];
  if (!title) return null;
  return (
    <div role="status" className="rounded border border-review/40 bg-review/10 px-3 py-2 text-sm">
      <p>
        <strong>{title}</strong> {asOf ? `Showing events up to ${formatUtc(asOf)}.` : "No events received yet."}
      </p>
      {state === "disconnected" && problem && <p className="mt-1 break-words font-mono text-xs text-fg-muted">{problem.message}</p>}
    </div>
  );
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-1 p-6 text-center">
      <p className="text-sm text-fg">{title}</p>
      {hint && <p className="max-w-sm text-xs text-fg-muted">{hint}</p>}
      {action && <div className="mt-1">{action}</div>}
    </div>
  );
}
