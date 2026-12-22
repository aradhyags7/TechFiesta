/**
 * Every allocation of an AFCE run, one row each, in the order the run lists them.
 * Nothing is totalled: allocations that share a transfer may be alternative
 * hypotheses. Also the keyboard and screen-reader way into the flow diagram.
 */
import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Missing } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { cn } from "@/utils/cn";
import { formatMinorExact } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import type { AllocationRow } from "@/visualization/flow/joinRun";

const COLS = "grid grid-cols-[minmax(84px,110px)_76px_72px_80px_minmax(96px,1fr)_minmax(96px,1fr)_minmax(120px,1.3fr)] gap-2";

export function AllocationTable({ rows, highlightIds }: { rows: AllocationRow[]; highlightIds?: ReadonlySet<string> | null }) {
  const parentRef = useRef<HTMLDivElement>(null);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parentRef.current, estimateSize: () => 30, overscan: 12 });

  return (
    <div className="flex h-full min-h-0 flex-col text-xs" role="table" aria-label="Allocations" aria-rowcount={rows.length}>
      <div className={cn(COLS, "border-b border-border px-3 py-1.5 font-medium text-fg-muted")} role="row">
        <span role="columnheader">Allocation</span>
        <span role="columnheader">Transfer</span>
        <span role="columnheader">From → To</span>
        <span role="columnheader">Time</span>
        <span role="columnheader" className="text-right">Observed</span>
        <span role="columnheader" className="text-right">Attributed</span>
        <span role="columnheader">Note</span>
      </div>
      <div ref={parentRef} className="min-h-0 flex-1 overflow-auto">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vi) => {
            const { allocationId, allocation: a, transaction: t, onTransfer } = rows[vi.index]!;
            const selected = isSelected(selection, "allocation", allocationId);
            const open = () => a && select({ kind: "allocation", id: allocationId });
            return (
              <div
                key={allocationId}
                role="row"
                tabIndex={a ? 0 : -1}
                aria-selected={selected}
                onClick={open}
                onKeyDown={(e) => e.key === "Enter" && open()}
                className={cn(
                  COLS,
                  "absolute inset-x-0 items-center px-3 font-mono",
                  a && "cursor-pointer hover:bg-surface-2",
                  selected && "bg-accent/10 text-accent",
                  !selected && a && highlightIds?.has(a.transaction_id) && "text-accent-2",
                )}
                style={{ height: vi.size, transform: `translateY(${vi.start}px)` }}
              >
                <span role="cell" className="truncate" title={allocationId}>{allocationId}</span>
                <span role="cell" className="truncate" title={a?.transaction_id}>{a?.transaction_id ?? <Missing what="—" />}</span>
                <span role="cell" className="truncate">{t ? `${t.source_account_id} → ${t.destination_account_id}` : <Missing what="—" />}</span>
                <span role="cell">{t ? formatUtc(t.timestamp).replace(" UTC", "") : <Missing what="—" />}</span>
                <span role="cell" className="text-right">{t ? formatMinorExact(t.amount_minor, t.currency) : <Missing />}</span>
                <span role="cell" className="text-right">{a ? formatMinorExact(a.amount_minor, a.currency) : <Missing />}</span>
                <span role="cell" className="truncate font-sans text-fg-muted">{note(rows[vi.index]!, onTransfer)}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function note({ allocation: a, transaction: t }: AllocationRow, onTransfer: number): React.ReactNode {
  if (!a) return <span className="text-review">Unresolved reference</span>;
  if (!t) return <span className="text-review">Transfer not loaded</span>;
  if (a.currency !== t.currency) return <span className="text-review">Currency differs from the transfer</span>;
  if (onTransfer > 1) return <span className="text-review">1 of {onTransfer} on this transfer, not combined</span>;
  if (a.amount_minor > t.amount_minor) return <span className="text-review">More than observed, as supplied</span>;
  return null;
}
