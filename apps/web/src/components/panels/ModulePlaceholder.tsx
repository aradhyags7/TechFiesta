/** Placeholder for views not built yet. Lists what the view must do so nobody fakes it. */
import { Badge } from "@/components/ui/badge";

export interface ModuleSpec {
  title: string;
  milestone: string;
  priority: "P0" | "P1";
  purpose: string;
  renderer: string;
  contracts: string[];
  gaps: string[];
}

export function ModulePlaceholder({ spec, children }: { spec: ModuleSpec; children?: React.ReactNode }) {
  return (
    <div className="h-full overflow-auto p-6">
      <div className="mx-auto max-w-3xl space-y-4 rounded-lg border border-border bg-surface p-6">
        <div className="flex items-center gap-2">
          <h1 className="text-lg font-semibold">{spec.title}</h1>
          <Badge tone={spec.priority === "P0" ? "accent" : "neutral"}>{spec.priority}</Badge>
          <Badge>{spec.milestone}</Badge>
          <Badge tone="review">Not built yet</Badge>
        </div>
        <p className="text-sm text-fg-muted">{spec.purpose}</p>
        <dl className="grid grid-cols-[140px_1fr] gap-y-2 text-sm">
          <dt className="text-fg-muted">Primary renderer</dt>
          <dd>{spec.renderer}</dd>
          <dt className="text-fg-muted">v1 contracts</dt>
          <dd className="font-mono text-xs">{spec.contracts.join(" · ")}</dd>
          <dt className="text-fg-muted">Contract gaps</dt>
          <dd>
            <ul className="list-disc space-y-1 pl-4 text-xs text-review">
              {spec.gaps.map((g) => <li key={g}>{g}</li>)}
            </ul>
          </dd>
        </dl>
        {children}
      </div>
    </div>
  );
}
