/**
 * Spectra's legend: every role, with display-only counts of supplied role
 * records per snapshot the replay has reached. Each row selects its role, the
 * supplied role "unknown" and "No role supplied" included.
 */
import { ACCOUNT_ROLES, type AccountRole, type Snapshot } from "@/api/generated/contracts";
import { Missing } from "@/components/feedback/Provenance";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { noRoleStyle, roleStyle } from "@/styles/tokens";
import { cn } from "@/utils/cn";
import { roleCounts, type RoleKey } from "@/utils/roleCounts";

export interface RoleColumn {
  snapshot: Snapshot;
  /** undefined while loading. */
  roles: AccountRole[] | undefined;
  /** Members of the ring's record at this snapshot. undefined: no record. */
  ringAccounts: string[] | undefined;
}

const ROWS: RoleKey[] = [...ACCOUNT_ROLES, "none"];
const style = (r: RoleKey) => (r === "none" ? noRoleStyle : roleStyle[r]);

export function RoleLegend({ ringId, columns, currentSnapshotId }: { ringId: string; columns: RoleColumn[]; currentSnapshotId: string | null }) {
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const { roleColor, noRoleColor } = useTokens();
  const counts = columns.map((c) => (c.roles ? roleCounts(c.roles, c.ringAccounts) : undefined));

  return (
    <div className="space-y-2 p-3 text-xs">
      <table className="w-full" aria-label={`Roles in ring ${ringId} by snapshot`}>
        <thead className="text-fg-muted">
          <tr>
            <th className="py-1 text-left font-bold">Role</th>
            {columns.map((c) => (
              <th
                key={c.snapshot.snapshot_id}
                scope="col"
                className={cn("px-1 text-right font-mono font-bold", c.snapshot.snapshot_id === currentSnapshotId && "text-fg")}
              >
                {c.snapshot.snapshot_id}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((r) => {
            const s = style(r);
            const selected = isSelected(selection, "role", r);
            return (
              <tr key={r} className="border-t border-border">
                <th scope="row" className="py-0.5 text-left font-normal">
                  <button
                    type="button"
                    aria-pressed={selected}
                    aria-label={`Select role ${s.label}`}
                    onClick={() => select(selected ? { kind: "none" } : { kind: "role", id: r })}
                    className={cn("flex w-full items-center gap-1.5 rounded px-1.5 py-0.5 text-left hover:bg-surface-2", selected && "bg-accent/15 text-accent")}
                  >
                    <span className="inline-block size-2.5 shrink-0 rounded-full" style={{ background: r === "none" ? noRoleColor : roleColor[r] }} aria-hidden="true" />
                    <span className="w-3 text-center font-mono" aria-hidden="true">{s.glyph}</span>
                    {s.label}
                  </button>
                </th>
                {columns.map((c, i) => {
                  const n = counts[i];
                  const value = n === undefined ? "Loading…" : n === null ? null : r === "none" ? n.withoutRole : n.byRole[r];
                  return (
                    <td key={c.snapshot.snapshot_id} className={cn("px-1 text-right font-mono", c.snapshot.snapshot_id === currentSnapshotId ? "text-fg" : "text-fg-muted")}>
                      {value === null ? <Missing /> : value}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      {columns.length === 0 && <p className="text-fg-muted">No snapshot reached yet.</p>}
      <ul className="space-y-1 text-[11px] text-fg-muted">
        <li>Display-only counts of supplied role records. Unavailable: no role records at that snapshot.</li>
        <li>
          <span className="font-mono">{roleStyle.unknown.glyph}</span> Unknown is a role the model supplied.{" "}
          <span className="font-mono">{noRoleStyle.glyph}</span> No role supplied counts ring members without a record.
        </li>
        <li>Confidence is as supplied. It is not a calibrated probability.</li>
      </ul>
    </div>
  );
}
