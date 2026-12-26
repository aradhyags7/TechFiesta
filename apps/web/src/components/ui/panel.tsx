import { cn } from "@/utils/cn";

export function Panel({ title, actions, className, children }: { title?: React.ReactNode; actions?: React.ReactNode; className?: string; children: React.ReactNode }) {
  return (
    <section className={cn("matte flex min-h-0 flex-col rounded-lg border border-border bg-surface", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-border px-3 py-2">
          <h2 className="text-xs font-bold uppercase tracking-wider text-fg-muted">{title}</h2>
          <div className="flex min-w-0 items-center gap-1">{actions}</div>
        </header>
      )}
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  );
}
