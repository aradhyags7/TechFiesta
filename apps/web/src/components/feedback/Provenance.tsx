/**
 * Evidence-first status labels (plan §06). Use these instead of ad-hoc text so
 * observed / inferred / simulated / incomplete always read the same everywhere.
 */
import { Badge } from "@/components/ui/badge";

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

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-1 p-6 text-center">
      <p className="text-sm text-fg">{title}</p>
      {hint && <p className="max-w-sm text-xs text-fg-muted">{hint}</p>}
    </div>
  );
}
