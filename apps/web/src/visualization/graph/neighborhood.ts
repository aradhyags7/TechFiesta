/**
 * Which accounts a case graph shows: the ring plus the counterparties of every
 * expanded account. Uses loaded transfers only, so it can never tell that a
 * neighbourhood is complete, only that it is not.
 */
import type { Transaction } from "@/api/generated/contracts";

export interface Neighborhood {
  accounts: Set<string>;
  expanded: Set<string>;
  /** Loaded transfers that are not shown because their other account is not. Only accounts that have some. */
  hidden: Map<string, number>;
  /** Ring accounts without a single loaded transfer. They cannot be drawn. */
  withoutTransfers: string[];
}

/** Ring accounts start expanded and all others collapsed. `overrides` holds what the user changed. */
export function loadedNeighborhood(
  transactions: Transaction[],
  ringAccounts: string[],
  overrides: Record<string, boolean>,
): Neighborhood {
  const counterparties = new Map<string, string[]>();
  const add = (from: string, to: string) => {
    const list = counterparties.get(from);
    if (list) list.push(to);
    else counterparties.set(from, [to]);
  };
  for (const t of transactions) {
    add(t.source_account_id, t.destination_account_id);
    if (t.source_account_id !== t.destination_account_id) add(t.destination_account_id, t.source_account_id);
  }

  const ring = new Set(ringAccounts);
  const accounts = new Set(ringAccounts.filter((id) => counterparties.has(id)));
  const expanded = new Set<string>();
  // A Set visits items added during the loop, so this walks outwards through every expanded account.
  for (const id of accounts) {
    if (!(overrides[id] ?? ring.has(id))) continue;
    expanded.add(id);
    for (const other of counterparties.get(id)!) accounts.add(other);
  }

  const hidden = new Map<string, number>();
  for (const id of accounts) {
    const count = counterparties.get(id)!.filter((other) => !accounts.has(other)).length;
    if (count > 0) hidden.set(id, count);
  }
  return { accounts, expanded, hidden, withoutTransfers: ringAccounts.filter((id) => !counterparties.has(id)) };
}
