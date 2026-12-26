/**
 * Account Intelligence. One account at one snapshot, exactly as main's API
 * supplies it: stored risk score, stored role, transfer totals per currency and
 * counterparties. The totals are the API's; nothing is added up here.
 *
 * The routes are on main but contracts/ has no schema for them yet (H-020), so
 * the page says so. The fixture has no account records and stays Unavailable.
 */
import { useState } from "react";
import { useSearchParams } from "react-router";
import type { BackendAccountDetail, BackendActivity } from "@/api/backendContracts";
import { useAccount, useAccounts, useCounterparties, useSnapshots } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { cn } from "@/utils/cn";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";

export const CONTRACT_NOTE = "Read as main's API serves it. No schema is published for these fields yet (H-020).";
export const LIST_NOTE = "The API lists only accounts with a transfer up to the snapshot. Open any other account by its ID.";
export const TOTALS_NOTE = "Counts and amounts are the API's totals up to the snapshot. Nothing is added up in the browser.";

export function AccountIntelligenceView() {
  const [params, setParams] = useSearchParams();
  const snaps = useSnapshots();
  const newest = [...(snaps.data ?? [])].sort((a, b) => Date.parse(b.as_of) - Date.parse(a.as_of));
  const asked = params.get("snapshot_id");
  const snapshotId = newest.find((s) => s.snapshot_id === asked)?.snapshot_id ?? newest[0]?.snapshot_id ?? null;
  const accountId = params.get("account_id");

  const update = (next: Record<string, string>) =>
    setParams((prev) => {
      const p = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(next)) p.set(k, v);
      return p;
    });
  const open = (id: string) => update({ account_id: id });

  if (snaps.isError) return <ErrorState what="snapshots" onRetry={() => void snaps.refetch()} error={snaps.error} />;
  if (snaps.isLoading) return <LoadingState />;
  if (!snapshotId) return <EmptyState title="No snapshots supplied" hint="Accounts are read at a snapshot, so there is nothing to list." />;

  return (
    <div className="grid h-full grid-cols-[280px_minmax(0,1fr)] gap-3 p-3">
      <Panel title="Accounts" className="min-h-0">
        <div className="flex h-full min-h-0 flex-col">
          <label className="block space-y-1 px-3 pt-2 text-xs text-fg-muted">
            <span>Snapshot</span>
            <select
              className="w-full rounded border border-border bg-surface px-2 py-1 font-mono text-fg"
              value={snapshotId}
              onChange={(e) => update({ snapshot_id: e.target.value })}
            >
              {newest.map((s) => (
                <option key={s.snapshot_id} value={s.snapshot_id}>{s.snapshot_id} · {formatUtc(s.as_of)}</option>
              ))}
            </select>
          </label>
          <OpenById onOpen={open} />
          <AccountList key={snapshotId} snapshotId={snapshotId} openId={accountId} onOpen={open} />
        </div>
      </Panel>
      {accountId ? (
        <AccountDetail key={`${accountId}/${snapshotId}`} accountId={accountId} snapshotId={snapshotId} onOpen={open} />
      ) : (
        <Panel title="Account"><EmptyState title="No account open" hint="Pick one on the left, or open it by its ID." /></Panel>
      )}
    </div>
  );
}

function OpenById({ onOpen }: { onOpen: (id: string) => void }) {
  const [id, setId] = useState("");
  return (
    <form
      className="flex items-end gap-2 border-b border-border px-3 py-2"
      aria-label="Open an account by ID"
      onSubmit={(e) => {
        e.preventDefault();
        if (id.trim()) onOpen(id.trim());
      }}
    >
      <label className="min-w-0 flex-1 space-y-1 text-xs text-fg-muted">
        <span>Account ID</span>
        <input className="w-full rounded border border-border bg-surface px-2 py-1 font-mono text-fg" value={id} onChange={(e) => setId(e.target.value)} />
      </label>
      <Button type="submit" size="sm" variant="outline" disabled={!id.trim()}>Open</Button>
    </form>
  );
}

function AccountList({ snapshotId, openId, onOpen }: { snapshotId: string; openId: string | null; onOpen: (id: string) => void }) {
  const q = useAccounts(snapshotId);
  if (q.isLoading) return <LoadingState label="Loading accounts…" />;
  if (q.isError && !q.data) return <ErrorState what="accounts" onRetry={() => void q.refetch()} error={q.error} />;
  const accounts = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-auto">
        {accounts.length === 0 ? (
          <p className="p-3 text-xs">No accounts listed at {snapshotId}.</p>
        ) : (
          <ul aria-label="Accounts at this snapshot" className="p-1 text-xs">
            {accounts.map((a) => (
              <li key={a.account_id}>
                <button
                  type="button"
                  aria-pressed={a.account_id === openId}
                  className={cn("w-full truncate rounded px-2 py-1 text-left font-mono hover:bg-surface-2", a.account_id === openId && "bg-surface-2 text-accent")}
                  title={a.account_id}
                  onClick={() => onOpen(a.account_id)}
                >
                  {a.account_id}
                </button>
              </li>
            ))}
          </ul>
        )}
        <More q={q} what="accounts" />
      </div>
      <p className="border-t border-border px-3 py-2 text-[11px] text-fg-muted">{LIST_NOTE}</p>
    </div>
  );
}

/** "Load more" while the API has another page; a failed page keeps the rows already shown. */
function More({ q, what }: { q: { hasNextPage: boolean; isFetchingNextPage: boolean; isFetchNextPageError: boolean; fetchNextPage: () => unknown }; what: string }) {
  if (!q.hasNextPage) return null;
  return (
    <div className="space-y-1 p-2 text-xs">
      {q.isFetchNextPageError && <p role="alert">Couldn't load more {what}. The rows above are still as supplied.</p>}
      <Button size="sm" variant="outline" disabled={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
        {q.isFetchingNextPage ? "Loading…" : `Load more ${what}`}
      </Button>
    </div>
  );
}

function AccountDetail({ accountId, snapshotId, onOpen }: { accountId: string; snapshotId: string; onOpen: (id: string) => void }) {
  const q = useAccount(accountId, snapshotId);
  const title = `Account ${accountId} · ${snapshotId}`;
  if (q.isLoading) return <Panel title={title}><LoadingState label={`Loading ${accountId}…`} /></Panel>;
  if (q.isError) return <Panel title={title}><ErrorState what={`account ${accountId}`} onRetry={() => void q.refetch()} error={q.error} /></Panel>;
  if (!q.data) return <Panel title={title}><EmptyState title={`The API has no account ${accountId} at ${snapshotId}`} hint="It has no transfer, score or role stored up to this snapshot." /></Panel>;
  return (
    <div className="flex min-h-0 flex-col gap-3 overflow-auto">
      <Panel title={title} className="shrink-0" actions={<ProvenanceBadge kind="incomplete">Schema pending</ProvenanceBadge>}>
        <Facts account={q.data} />
        <p className="border-t border-border px-3 py-2 text-[11px] text-fg-muted">{CONTRACT_NOTE}</p>
      </Panel>
      <Panel title="Transfers by currency" className="shrink-0" actions={<ProvenanceBadge kind="observed">Observed</ProvenanceBadge>}>
        {q.data.activity_by_currency.length === 0 ? (
          <p className="p-3 text-xs">No transfers stored for this account up to {formatUtc(q.data.as_of)}.</p>
        ) : (
          <ActivityTable label={`Transfers of ${accountId} by currency`} rows={q.data.activity_by_currency.map((a) => ({ key: a.currency, a }))} />
        )}
        <p className="px-3 pb-2 text-[11px] text-fg-muted">{TOTALS_NOTE}</p>
      </Panel>
      <Counterparties accountId={accountId} snapshotId={snapshotId} onOpen={onOpen} />
    </div>
  );
}

function Facts({ account }: { account: BackendAccountDetail }) {
  const { risk_score: risk, account_role: role } = account;
  return (
    <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-1 p-3 text-xs">
      <dt className="text-fg-muted">Risk score</dt>
      <dd>
        {risk ? (
          <><span className="font-mono">{risk.score}</span> · model <span className="font-mono">{risk.model_version}</span> · {formatUtc(risk.as_of)}. A normalized score, not a probability.</>
        ) : (
          <Missing what="None stored at this snapshot" />
        )}
      </dd>
      <dt className="text-fg-muted">Predicted role</dt>
      <dd>
        {role ? (
          <>{role.role.replaceAll("_", " ")} in <span className="font-mono">{role.ring_id}</span> · confidence <span className="font-mono">{role.confidence}</span></>
        ) : (
          <Missing what="None stored at this snapshot" />
        )}
      </dd>
      <dt className="text-fg-muted">Dataset</dt>
      <dd className="font-mono">{account.dataset_id}</dd>
      <dt className="text-fg-muted">Data up to</dt>
      <dd>{formatUtc(account.as_of)}</dd>
    </dl>
  );
}

function Counterparties({ accountId, snapshotId, onOpen }: { accountId: string; snapshotId: string; onOpen: (id: string) => void }) {
  const q = useCounterparties(accountId, snapshotId);
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <Panel title="Counterparties" className="shrink-0" actions={<ProvenanceBadge kind="observed">Observed</ProvenanceBadge>}>
      {q.isLoading ? (
        <LoadingState label="Loading counterparties…" />
      ) : q.isError && !q.data ? (
        <ErrorState what="counterparties" onRetry={() => void q.refetch()} error={q.error} />
      ) : rows.length === 0 ? (
        <p className="p-3 text-xs">No counterparties stored for this account at {snapshotId}.</p>
      ) : (
        <>
          <ActivityTable
            label={`Counterparties of ${accountId}`}
            first="Counterparty"
            rows={rows.map((c) => ({
              key: `${c.counterparty_id}/${c.currency}`,
              a: c,
              head: (
                <button type="button" className="rounded font-mono text-accent hover:underline" onClick={() => onOpen(c.counterparty_id)}>
                  {c.counterparty_id}
                </button>
              ),
            }))}
          />
          <More q={q} what="counterparties" />
        </>
      )}
    </Panel>
  );
}

function ActivityTable({ label, first, rows }: { label: string; first?: string; rows: { key: string; a: BackendActivity; head?: React.ReactNode }[] }) {
  return (
    <div className="overflow-auto p-3 text-xs">
      <table className="w-full" aria-label={label}>
        <thead className="text-left text-fg-muted">
          <tr>
            {first && <th className="pr-3 font-bold">{first}</th>}
            <th className="pr-3 font-bold">Currency</th>
            <th className="pr-3 text-right font-bold">In</th>
            <th className="pr-3 text-right font-bold">Amount in</th>
            <th className="pr-3 text-right font-bold">Out</th>
            <th className="text-right font-bold">Amount out</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {rows.map(({ key, a, head }) => (
            <tr key={key}>
              {first && <td className="pr-3">{head}</td>}
              <td className="pr-3">{a.currency}</td>
              <td className="pr-3 text-right">{a.incoming_count.toLocaleString("en-IN")}</td>
              <td className="pr-3 text-right">{formatMinor(a.incoming_amount_minor, a.currency)}</td>
              <td className="pr-3 text-right">{a.outgoing_count.toLocaleString("en-IN")}</td>
              <td className="text-right">{formatMinor(a.outgoing_amount_minor, a.currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
