/** Virtualized case queue. */
import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useCandidateRings, useSnapshots } from "@/api/queries";
import type { Case } from "@/api/generated/contracts";
import { Missing } from "@/components/feedback/Provenance";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { cn } from "@/utils/cn";
import { ringAsOf } from "@/utils/rings";

const COLS = "grid grid-cols-[88px_64px_1fr_84px] gap-2";

export function CaseTable({ cases, onOpen }: { cases: Case[]; onOpen: (caseId: string) => void }) {
  const parentRef = useRef<HTMLDivElement>(null);
  const openId = useInvestigation((s) => s.caseId);
  const rings = useCandidateRings().data ?? [];
  const snapshots = useSnapshots().data ?? [];
  const asOf = useReplayCursor();
  const status = usePlayback((s) => s.status);
  const v = useVirtualizer({ count: cases.length, getScrollElement: () => parentRef.current, estimateSize: () => 34, overscan: 12 });

  return (
    <div className="flex h-full min-h-0 flex-col text-xs" role="table" aria-label="Cases" aria-rowcount={cases.length}>
      <div className={cn(COLS, "border-b border-border px-3 py-1.5 font-medium text-fg-muted")} role="row">
        <span role="columnheader">Case</span>
        <span role="columnheader">Status</span>
        <span role="columnheader">Ring</span>
        <span role="columnheader" className="text-right">Supplied score</span>
      </div>
      <div ref={parentRef} className="min-h-0 flex-1 overflow-auto">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vi) => {
            const c = cases[vi.index]!;
            const open = c.case_id === openId;
            const score = ringAsOf(c.ring_ids, rings, snapshots, { status, asOf })?.score;
            return (
              <div
                key={c.case_id}
                role="row"
                tabIndex={0}
                aria-selected={open}
                onClick={() => onOpen(c.case_id)}
                onKeyDown={(e) => e.key === "Enter" && onOpen(c.case_id)}
                className={cn(COLS, "absolute inset-x-0 cursor-pointer items-center px-3 font-mono hover:bg-surface-2", open && "bg-accent/10 text-accent")}
                style={{ height: vi.size, transform: `translateY(${vi.start}px)` }}
              >
                <span role="cell" className="truncate" title={c.case_id}>{c.case_id}</span>
                <span role="cell" className="truncate">{c.status}</span>
                <span role="cell" className="truncate" title={c.ring_ids.join(", ")}>{c.ring_ids.join(", ") || <Missing what="None" />}</span>
                <span role="cell" className="text-right">{score?.toFixed(2) ?? <Missing />}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
