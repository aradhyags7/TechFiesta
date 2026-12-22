/**
 * M5 · Spectra. The case graph in role mode, as known at the replay cursor, with
 * a legend that counts supplied role records per snapshot reached. Every role
 * can be selected, the supplied role "unknown" and "No role supplied" included:
 * the graph brings those accounts out and the inspector lists them.
 */
import { useMemo, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { rolesQuery, useCandidateRings } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { RoleLegend, type RoleColumn } from "@/components/panels/RoleLegend";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useCaseGraph } from "@/hooks/useCaseGraph";
import { useSeek } from "@/hooks/useSeek";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { noRoleStyle, roleStyle } from "@/styles/tokens";
import { accountsWithRole } from "@/utils/roleCounts";
import { formatUtc } from "@/utils/time";
import { CaseGraph } from "@/visualization/graph/CaseGraph";
import type { Highlight } from "@/visualization/graph/moneyPath";
import type { GraphNodeVM } from "@/visualization/graph/viewModel";

export function SpectraView() {
  const selection = useInvestigation((s) => s.selection);
  const setExpanded = useInvestigation((s) => s.setExpanded);
  const { ringId, ring, isLoading, snapshotId, runId, asOf, replaying } = useCaseAtCursor();
  const { query, visible } = useVisibleTransactions();
  const { snapshots } = useSeek();
  const rings = useCandidateRings().data;
  const [asTable, setAsTable] = useState(false);

  const { graph, around, ringSet, forcePositions, roles } = useCaseGraph({
    transactions: visible,
    ringId,
    ringAccounts: ring?.account_ids,
    snapshotId,
    runId,
    asOf,
  });

  // One column per snapshot the replay has reached: nothing from the future.
  const reached = useMemo(
    () => snapshots.filter((s) => !replaying || (asOf !== null && Date.parse(s.as_of) <= Date.parse(asOf))),
    [snapshots, replaying, asOf],
  );
  const perSnapshot = useQueries({ queries: reached.map((s) => ({ ...rolesQuery(ringId ?? "", s.snapshot_id), enabled: !!ringId })) });
  const columns: RoleColumn[] = reached.map((s, i) => ({
    snapshot: s,
    roles: perSnapshot[i]?.data,
    ringAccounts: rings?.find((r) => r.ring_id === ringId && r.snapshot_id === s.snapshot_id)?.account_ids,
  }));

  const selectedRole = selection.kind === "role" ? selection.id : null;
  const highlight = useMemo((): Highlight | null => {
    if (!selectedRole) return null;
    return { accounts: new Set(accountsWithRole(selectedRole, roles.data ?? [], ring?.account_ids)), transactions: new Set() };
  }, [selectedRole, roles.data, ring]);

  if (!ringId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (query.isError) return <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />;
  if (query.isLoading || isLoading) return <LoadingState />;

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(300px,360px)] gap-3 p-3">
      <Panel
        title={ring ? `Roles · ring ${ringId} · snapshot ${snapshotId}` : `Roles · ring ${ringId}`}
        className="min-h-0"
        actions={
          <>
            <ProvenanceBadge kind="predicted">Predicted roles</ProvenanceBadge>
            <Button size="sm" variant="outline" onClick={() => setAsTable((v) => !v)}>{asTable ? "Graph" : "Table"}</Button>
          </>
        }
      >
        {!ring ? (
          <EmptyState
            title={`Ring ${ringId} has no record ${asOf ? `up to ${formatUtc(asOf)}` : "to show yet"}`}
            hint="Roles appear once the replay reaches a snapshot that contains the ring."
          />
        ) : (
          <div className="flex h-full flex-col">
            {selectedRole && highlight && (
              <p role="status" className="border-b border-border px-3 py-1 text-xs text-fg-muted">
                {highlight.accounts.size > 0
                  ? `Showing ${roleName(selectedRole)}: ${[...highlight.accounts].join(", ")}.`
                  : `No account has ${roleName(selectedRole)} at snapshot ${snapshotId}.`}
              </p>
            )}
            <div className="relative min-h-0 flex-1">
              {asTable ? (
                <RoleTable nodes={graph.nodes} />
              ) : (
                <CaseGraph
                  graph={graph}
                  positions={forcePositions}
                  mode="role"
                  highlight={highlight}
                  ringAccounts={ringSet}
                  hidden={around.hidden}
                  fitKey={`spectra/${ringId}`}
                  onToggleExpand={(id) => setExpanded(id, !around.expanded.has(id))}
                  label={`Roles in ring ${ringId}`}
                />
              )}
            </div>
            <p className="border-t border-border px-3 py-1.5 text-[11px] text-fg-muted">
              Colour and glyph show the supplied role. Dashed outline: not in the ring. Roles are predictions, not findings.
            </p>
          </div>
        )}
      </Panel>
      <Panel title={`Role legend · ring ${ringId}`} className="min-h-0 overflow-auto">
        <RoleLegend ringId={ringId} columns={columns} currentSnapshotId={ring ? snapshotId : null} />
      </Panel>
    </div>
  );
}

const roleName = (r: string) => (r === "none" ? "no role supplied" : `the role ${roleStyle[r as keyof typeof roleStyle].label}`);

/** The graph's accounts with their supplied role, for the keyboard and screen readers. */
function RoleTable({ nodes }: { nodes: GraphNodeVM[] }) {
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const rows = [...nodes].sort((a, b) => a.id.localeCompare(b.id, "en", { numeric: true }));
  return (
    <div className="h-full overflow-auto">
      <table className="w-full text-xs" aria-label="Accounts and roles">
        <thead className="text-left text-fg-muted">
          <tr>
            <th className="px-3 py-1.5 font-normal">Account</th>
            <th className="font-normal">Role</th>
            <th className="pr-3 text-right font-normal">Confidence (not a probability)</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {rows.map((n) => {
            const s = n.role ? roleStyle[n.role] : noRoleStyle;
            return (
              <tr key={n.id} className="border-t border-border">
                <td className="px-3 py-1">
                  <button
                    type="button"
                    aria-pressed={isSelected(selection, "account", n.id)}
                    className="rounded px-1 hover:bg-surface-2"
                    onClick={() => select({ kind: "account", id: n.id })}
                  >
                    {n.id}
                  </button>
                </td>
                <td>{s.glyph} {s.label}</td>
                <td className="pr-3 text-right">{n.roleConfidence !== undefined ? n.roleConfidence.toFixed(2) : <Missing />}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
