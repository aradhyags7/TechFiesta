/** Virtualized account list: the keyboard and screen-reader alternative to the overview graph. */
import { useMemo, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Missing } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { cn } from "@/utils/cn";
import type { GraphNodeVM } from "@/visualization/graph/viewModel";

const COLS = "grid grid-cols-[1fr_120px_140px] gap-2";

export function AccountTable({ nodes }: { nodes: GraphNodeVM[] }) {
  const parentRef = useRef<HTMLDivElement>(null);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const rows = useMemo(() => [...nodes].sort((a, b) => a.id.localeCompare(b.id, "en", { numeric: true })), [nodes]);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parentRef.current, estimateSize: () => 30, overscan: 12 });

  return (
    <div className="flex h-full min-h-0 flex-col text-xs" role="table" aria-label="Accounts" aria-rowcount={rows.length}>
      <div className={cn(COLS, "border-b border-border px-3 py-1.5 font-medium text-fg-muted")} role="row">
        <span role="columnheader">Account</span>
        <span role="columnheader" className="text-right">Supplied score</span>
        <span role="columnheader" className="text-right">Loaded transfers</span>
      </div>
      <div ref={parentRef} className="min-h-0 flex-1 overflow-auto">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vi) => {
            const n = rows[vi.index]!;
            const sel = isSelected(selection, "account", n.id);
            return (
              <div
                key={n.id}
                role="row"
                tabIndex={0}
                aria-selected={sel}
                onClick={() => select({ kind: "account", id: n.id })}
                onKeyDown={(e) => e.key === "Enter" && select({ kind: "account", id: n.id })}
                className={cn(COLS, "absolute inset-x-0 cursor-pointer items-center px-3 font-mono hover:bg-surface-2", sel && "bg-accent/10 text-accent")}
                style={{ height: vi.size, transform: `translateY(${vi.start}px)` }}
              >
                <span role="cell">{n.id}</span>
                <span role="cell" className="text-right">{n.riskScore?.toFixed(2) ?? <Missing />}</span>
                <span role="cell" className="text-right">{n.degree}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
