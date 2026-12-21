/** Virtualized transaction table (TanStack Virtual). Also the table alternative for graph inspection. */
import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import type { Transaction } from "@/api/generated/contracts";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import { cn } from "@/utils/cn";

const COLS = "grid grid-cols-[88px_minmax(72px,120px)_minmax(56px,1fr)_minmax(56px,1fr)_112px_56px] gap-2";

export function TransactionTable({ rows, highlightIds }: { rows: Transaction[]; highlightIds?: ReadonlySet<string> }) {
  const parentRef = useRef<HTMLDivElement>(null);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parentRef.current, estimateSize: () => 30, overscan: 12 });

  return (
    <div className="flex h-full min-h-0 flex-col text-xs" role="table" aria-label="Transactions" aria-rowcount={rows.length}>
      <div className={cn(COLS, "border-b border-border px-3 py-1.5 font-medium text-fg-muted")} role="row">
        <span role="columnheader">Time</span>
        <span role="columnheader">Tx ID</span>
        <span role="columnheader">Sender</span>
        <span role="columnheader">Receiver</span>
        <span role="columnheader" className="text-right">Amount</span>
        <span role="columnheader">Channel</span>
      </div>
      <div ref={parentRef} className="min-h-0 flex-1 overflow-auto">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vi) => {
            const t = rows[vi.index]!;
            const sel = isSelected(selection, "transaction", t.transaction_id);
            return (
              <div
                key={t.transaction_id}
                role="row"
                tabIndex={0}
                aria-selected={sel}
                onClick={() => select({ kind: "transaction", id: t.transaction_id })}
                onKeyDown={(e) => e.key === "Enter" && select({ kind: "transaction", id: t.transaction_id })}
                className={cn(
                  COLS,
                  "absolute inset-x-0 cursor-pointer items-center px-3 font-mono hover:bg-surface-2",
                  sel && "bg-accent/10 text-accent",
                  highlightIds?.has(t.transaction_id) && !sel && "text-accent-2",
                )}
                style={{ height: vi.size, transform: `translateY(${vi.start}px)` }}
              >
                <span>{formatUtc(t.timestamp)}</span>
                <span className="truncate" title={t.transaction_id}>{t.transaction_id}</span>
                <span>{t.source_account_id}</span>
                <span>{t.destination_account_id}</span>
                <span className="text-right">{formatMinor(t.amount_minor, t.currency)}</span>
                <span className="text-fg-muted">{t.channel ?? "—"}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
