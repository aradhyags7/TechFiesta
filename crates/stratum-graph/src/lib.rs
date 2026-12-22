//! Immutable, single-dataset event graph. Share a Ledger via Arc across runs.
use std::collections::{HashMap, HashSet};
use stratum_core::{Graph, Id, Instant, Snapshot, TimeDelta, Transaction};

#[derive(Debug, PartialEq, Eq)]
pub enum BuildError {
    SnapshotMismatch,
    DuplicateMember(Id),
    UnexpectedEvent(Id),
    UnknownAccount(Id),
    WrongDataset(Id),
    AfterCutoff(Id),
    ConflictingEvent(Id),
    MissingEvent(Id),
    UnknownSequenceKey(Id),
}

#[derive(Default, Debug)]
struct Index {
    incoming: Vec<usize>,
    outgoing: Vec<usize>,
}

#[derive(Debug)]
pub struct Ledger {
    snapshot: Snapshot,
    dataset_id: Id,
    events: Vec<Transaction>,
    by_id: HashMap<Id, usize>,
    accounts: HashMap<Id, Index>,
    sequence: HashMap<Id, u64>,
}

#[derive(Clone, Copy)]
pub enum Direction {
    Incoming,
    Outgoing,
}

impl Ledger {
    /// Sequence numbers must belong to one comparable source order within this dataset.
    pub fn build(
        dataset_id: Id,
        snapshot: Snapshot,
        graph: Graph,
        rows: Vec<Transaction>,
        sequence: HashMap<Id, u64>,
    ) -> Result<Self, BuildError> {
        use BuildError::*;
        if snapshot.graph_id != graph.graph_id || snapshot.as_of != graph.as_of {
            return Err(SnapshotMismatch);
        }
        let mut accounts = HashMap::new();
        for id in graph.account_ids {
            if accounts.insert(id.clone(), Index::default()).is_some() {
                return Err(DuplicateMember(id));
            }
        }
        let mut expected = HashSet::new();
        for id in &graph.transaction_ids {
            if !expected.insert(id) {
                return Err(DuplicateMember(id.clone()));
            }
        }
        let mut unique = HashMap::new();
        for row in rows {
            let id = &row.transaction_id;
            if row.dataset_id != dataset_id {
                return Err(WrongDataset(id.clone()));
            }
            if !expected.contains(id) {
                return Err(UnexpectedEvent(id.clone()));
            }
            if row.timestamp > snapshot.as_of {
                return Err(AfterCutoff(id.clone()));
            }
            for account in [&row.source_account_id, &row.destination_account_id] {
                if !accounts.contains_key(account) {
                    return Err(UnknownAccount(account.clone()));
                }
            }
            if let Some(previous) = unique.get(id) {
                if previous != &row {
                    return Err(ConflictingEvent(id.clone()));
                }
            } else {
                unique.insert(id.clone(), row);
            }
        }
        for id in &graph.transaction_ids {
            if !unique.contains_key(id) {
                return Err(MissingEvent(id.clone()));
            }
        }
        for id in sequence.keys() {
            if !unique.contains_key(id) {
                return Err(UnknownSequenceKey(id.clone()));
            }
        }
        let mut events: Vec<_> = unique.into_values().collect();
        // Sort once for both directions. IDs stabilize iteration without granting causality.
        events.sort_unstable_by(|a, b| {
            a.timestamp
                .cmp(&b.timestamp)
                .then_with(|| {
                    sequence
                        .get(&a.transaction_id)
                        .cmp(&sequence.get(&b.transaction_id))
                })
                .then_with(|| a.transaction_id.cmp(&b.transaction_id))
        });
        let mut by_id = HashMap::new();
        for (i, e) in events.iter().enumerate() {
            by_id.insert(e.transaction_id.clone(), i);
            accounts
                .get_mut(&e.source_account_id)
                .unwrap()
                .outgoing
                .push(i);
            accounts
                .get_mut(&e.destination_account_id)
                .unwrap()
                .incoming
                .push(i);
        }
        Ok(Self {
            snapshot,
            dataset_id,
            events,
            by_id,
            accounts,
            sequence,
        })
    }
    pub fn dataset_id(&self) -> &Id {
        &self.dataset_id
    }
    pub fn snapshot(&self) -> &Snapshot {
        &self.snapshot
    }
    pub fn events(&self) -> &[Transaction] {
        &self.events
    }
    pub fn contains_account(&self, id: &Id) -> bool {
        self.accounts.contains_key(id)
    }
    pub fn event(&self, id: &str) -> Option<&Transaction> {
        self.by_id.get(id).map(|&i| &self.events[i])
    }

    /// Inclusive UTC interval. Unknown accounts return None, reversed ranges are empty.
    pub fn window(
        &self,
        account: &str,
        direction: Direction,
        start: Instant,
        end: Instant,
    ) -> Option<impl Iterator<Item = &Transaction>> {
        let index = self.accounts.get(account)?;
        let ids = match direction {
            Direction::Incoming => &index.incoming,
            Direction::Outgoing => &index.outgoing,
        };
        let lo = ids.partition_point(|&i| self.events[i].timestamp < start);
        let hi = ids.partition_point(|&i| self.events[i].timestamp <= end);
        Some(ids[lo..hi.max(lo)].iter().map(|&i| &self.events[i]))
    }

    /// One-hop eligibility only. The caller enforces total horizon and path depth.
    pub fn successors(
        &self,
        id: &str,
        gap: TimeDelta,
    ) -> Option<impl Iterator<Item = &Transaction>> {
        let first = self.event(id)?;
        let start = first.timestamp;
        let end = start
            .checked_add_signed(gap.max(TimeDelta::zero()))
            .unwrap_or(self.snapshot.as_of);
        let candidates = self.window(
            first.destination_account_id.as_str(),
            Direction::Outgoing,
            start,
            end,
        )?;
        Some(candidates.filter(move |next| {
            gap>=TimeDelta::zero() && first.currency==next.currency &&
            (next.timestamp>start || matches!((self.sequence.get(&first.transaction_id),self.sequence.get(&next.transaction_id)),(Some(a),Some(b)) if a<b))
        }))
    }
}
