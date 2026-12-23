/**
 * Time-expanded view of the transfers in one AFCE run, so a flow diagram can
 * draw it even when money goes round in a loop.
 *
 * Each box is one account between two phases of sending: an account gets a new
 * box when it receives money after it has sent some. Every transfer then runs
 * from a box opened earlier to a box opened later, so the boxes form no cycle,
 * and a loop such as A → B → A shows A twice. Transfers in the same second are
 * put in transfer ID order; that order says nothing about which came first.
 *
 * Pure: plain records in, plain records out, so it can run in a worker.
 */
import type { FlowAllocation, Transaction } from "@/api/generated/contracts";
import { allocationsByTransaction, singleAllocation } from "@/utils/allocations";

export interface FlowBox {
  /** `account@transfer` for a box opened by a receipt, `account@start` for one that sends first. */
  id: string;
  account: string;
  /** The transfer whose receipt opened the box. Null for the account's first box if it sent before it received. */
  openedBy: string | null;
  openedAt: string | null;
}

export interface FlowBand {
  /** The transaction ID. */
  id: string;
  source: string;
  target: string;
  from: string;
  to: string;
  timestamp: string;
  observedMinor: number;
  currency: string;
  /** Every allocation of the run that names this transfer. Never added up. */
  allocations: FlowAllocation[];
  /** Only when exactly one allocation, in the transfer's currency, names it. */
  attributedMinor: number | null;
}

/** The same account, later. Carries no amount: balances are not supplied. */
export interface FlowContinuation {
  id: string;
  source: string;
  target: string;
  account: string;
}

export interface TimeExpandedFlow {
  boxes: FlowBox[];
  bands: FlowBand[];
  continuations: FlowContinuation[];
  /** Transfers that share their second with another one, in the order used. */
  sameSecond: string[];
}

const byTime = (a: Transaction, b: Transaction) =>
  Date.parse(a.timestamp) - Date.parse(b.timestamp) || (a.transaction_id < b.transaction_id ? -1 : a.transaction_id > b.transaction_id ? 1 : 0);

export function timeExpand(transactions: readonly Transaction[], allocations: readonly FlowAllocation[]): TimeExpandedFlow {
  const ordered = [...transactions].sort(byTime);
  const allocated = allocationsByTransaction(allocations);
  const boxes: FlowBox[] = [];
  const bands: FlowBand[] = [];
  const continuations: FlowContinuation[] = [];
  /** Each account's newest box, and whether it has sent anything since it opened. */
  const open = new Map<string, { box: FlowBox; sent: boolean }>();

  const openBox = (account: string, t: Transaction | null) => {
    const box: FlowBox = { id: `${account}@${t?.transaction_id ?? "start"}`, account, openedBy: t?.transaction_id ?? null, openedAt: t?.timestamp ?? null };
    boxes.push(box);
    const previous = open.get(account);
    if (previous) continuations.push({ id: `${previous.box.id}>${box.id}`, source: previous.box.id, target: box.id, account });
    const state = { box, sent: false };
    open.set(account, state);
    return state;
  };

  for (const t of ordered) {
    const from = open.get(t.source_account_id) ?? openBox(t.source_account_id, null);
    from.sent = true; // before looking at the receiver, so a transfer to itself opens a new box
    const existing = open.get(t.destination_account_id);
    const to = existing && !existing.sent ? existing : openBox(t.destination_account_id, t);
    const list = allocated.get(t.transaction_id) ?? [];
    bands.push({
      id: t.transaction_id,
      source: from.box.id,
      target: to.box.id,
      from: t.source_account_id,
      to: t.destination_account_id,
      timestamp: t.timestamp,
      observedMinor: t.amount_minor,
      currency: t.currency,
      allocations: list,
      attributedMinor: singleAllocation(list, t.currency)?.amount_minor ?? null,
    });
  }

  const perSecond = new Map<number, string[]>();
  for (const t of ordered) {
    const second = Math.floor(Date.parse(t.timestamp) / 1000);
    perSecond.set(second, [...(perSecond.get(second) ?? []), t.transaction_id]);
  }
  const sameSecond = [...perSecond.values()].filter((ids) => ids.length > 1).flat();
  return { boxes, bands, continuations, sameSecond };
}
