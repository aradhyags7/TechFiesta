//! Frozen single-currency path universe and isolated allocations.
use std::collections::{BTreeMap, BTreeSet};
use stratum_core::{Id, Request, TimeDelta};
use stratum_graph::Ledger;

pub const SCALE: u128 = 10_000;

#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub depth: usize,
    pub gap: TimeDelta,
    pub horizon: TimeDelta,
    pub max_paths: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Snapshot,
    Seeds,
    UnknownSeed(Id),
    MixedCurrency,
    Limits,
    PathLimit,
    UnknownPath,
    Capacity,
    Overflow,
}

#[derive(Clone, Debug)]
pub struct Path {
    pub events: Vec<Id>,
    pub reward: u128,
}

#[derive(Debug)]
pub struct Model<'a> {
    ledger: &'a Ledger,
    seeds: BTreeSet<Id>,
    paths: Vec<Path>,
    denominator: u128,
}

/// Frozen request partitions with one shared search budget.
#[derive(Debug)]
pub struct Run<'a> {
    request: Request,
    models: BTreeMap<String, Model<'a>>,
}

impl<'a> Run<'a> {
    pub fn new(ledger: &'a Ledger, request: Request, limits: Limits) -> Result<Self, Error> {
        if request.snapshot_id != ledger.snapshot().snapshot_id {
            return Err(Error::Snapshot);
        }
        if request.seed_transaction_ids.is_empty() {
            return Err(Error::Seeds);
        }
        let mut groups = BTreeMap::<String, Vec<Id>>::new();
        for id in &request.seed_transaction_ids {
            let e = ledger
                .event(id.as_str())
                .ok_or_else(|| Error::UnknownSeed(id.clone()))?;
            groups
                .entry(e.currency.as_str().to_owned())
                .or_default()
                .push(id.clone());
        }
        let mut models = BTreeMap::new();
        for (currency, ids) in groups {
            let partition = Request {
                seed_transaction_ids: ids,
                ..request.clone()
            };
            models.insert(currency, Model::new(ledger, &partition, limits)?);
        }
        Ok(Self { request, models })
    }
    pub fn request(&self) -> &Request {
        &self.request
    }
    pub fn models(&self) -> &BTreeMap<String, Model<'a>> {
        &self.models
    }

    /// Restrict a frozen universe. Exclusions cannot introduce new paths or
    /// change the rewards or original denominator of surviving paths.
    pub fn restricted(&self, run_id: Id, removed: &BTreeSet<Id>) -> Self {
        let mut request = self.request.clone();
        request.run_id = run_id;
        let models = self
            .models
            .iter()
            .map(|(code, m)| {
                let model = Model {
                    ledger: m.ledger,
                    seeds: m.seeds.difference(removed).cloned().collect(),
                    paths: m
                        .paths
                        .iter()
                        .filter(|p| p.events.iter().all(|e| !removed.contains(e)))
                        .cloned()
                        .collect(),
                    denominator: m.denominator,
                };
                (code.clone(), model)
            })
            .collect();
        Self { request, models }
    }
}

impl<'a> Model<'a> {
    pub fn new(ledger: &'a Ledger, request: &Request, limits: Limits) -> Result<Self, Error> {
        if request.snapshot_id != ledger.snapshot().snapshot_id {
            return Err(Error::Snapshot);
        }
        let seeds: BTreeSet<_> = request.seed_transaction_ids.iter().cloned().collect();
        if seeds.is_empty() || seeds.len() != request.seed_transaction_ids.len() {
            return Err(Error::Seeds);
        }
        let gap = limits
            .gap
            .num_nanoseconds()
            .filter(|&n| n > 0)
            .ok_or(Error::Limits)? as u128;
        if limits.depth < 2 || limits.horizon < TimeDelta::zero() || limits.max_paths == 0 {
            return Err(Error::Limits);
        }
        let mut currency = None;
        let mut denominator = 0u128;
        let mut paths = Vec::new();
        for seed in &seeds {
            let first = ledger
                .event(seed.as_str())
                .ok_or_else(|| Error::UnknownSeed(seed.clone()))?;
            if currency
                .replace(&first.currency)
                .is_some_and(|c| c != &first.currency)
            {
                return Err(Error::MixedCurrency);
            }
            denominator = denominator
                .checked_add(u128::from(first.amount_minor.minor()) * SCALE)
                .ok_or(Error::Overflow)?;
            let mut pending = vec![vec![seed.clone()]];
            while let Some(prefix) = pending.pop() {
                let last = prefix.last().unwrap();
                for next in ledger.successors(last.as_str(), limits.gap).unwrap() {
                    let elapsed = next.timestamp - first.timestamp;
                    if elapsed > limits.horizon {
                        break;
                    }
                    if paths.len() == limits.max_paths {
                        return Err(Error::PathLimit);
                    }
                    let mut events = prefix.clone();
                    events.push(next.transaction_id.clone());
                    let span = gap
                        .checked_mul(prefix.len() as u128)
                        .ok_or(Error::Overflow)?;
                    let delay = elapsed.num_nanoseconds().ok_or(Error::Overflow)? as u128;
                    let value = span.checked_sub(delay).ok_or(Error::Limits)?;
                    let reward = value
                        .checked_mul(SCALE)
                        .and_then(|v| v.checked_add(span / 2))
                        .ok_or(Error::Overflow)?
                        / span;
                    // A second designated source can terminate a path, never relay it.
                    if events.len() < limits.depth && !seeds.contains(&next.transaction_id) {
                        pending.push(events.clone())
                    }
                    paths.push(Path { events, reward });
                }
            }
        }
        paths.sort_by(|a, b| {
            b.reward
                .cmp(&a.reward)
                .then_with(|| a.events.cmp(&b.events))
        });
        Ok(Self {
            ledger,
            seeds,
            paths,
            denominator,
        })
    }
    pub fn paths(&self) -> &[Path] {
        &self.paths
    }
    pub fn denominator(&self) -> u128 {
        self.denominator
    }
    pub fn ledger(&self) -> &Ledger {
        self.ledger
    }
    pub fn seeds(&self) -> &BTreeSet<Id> {
        &self.seeds
    }
    pub fn empty(&self) -> Allocation<'_> {
        Allocation {
            model: self,
            amounts: BTreeMap::new(),
            used: BTreeMap::new(),
            numerator: 0,
        }
    }
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Balance {
    pub injected: u64,
    pub terminated: u64,
    pub used: u64,
    pub residual: u64,
}

#[derive(Debug, Default)]
pub struct Audit {
    pub events: BTreeMap<Id, Balance>,
    pub transitions: BTreeMap<(Id, Id), u64>,
    pub source_total: u128,
}

#[derive(Clone, Debug)]
pub struct Allocation<'a> {
    model: &'a Model<'a>,
    amounts: BTreeMap<usize, u64>,
    used: BTreeMap<Id, u64>,
    numerator: u128,
}

impl<'a> Allocation<'a> {
    pub fn model(&self) -> &'a Model<'a> {
        self.model
    }
    pub fn amounts(&self) -> &BTreeMap<usize, u64> {
        &self.amounts
    }
    pub fn numerator(&self) -> u128 {
        self.numerator
    }
    pub fn residual(&self, id: &Id) -> Option<u64> {
        Some(
            self.model.ledger.event(id.as_str())?.amount_minor.minor()
                - self.used.get(id).copied().unwrap_or(0),
        )
    }
    pub fn available(&self, index: usize) -> Result<u64, Error> {
        let path = self.model.paths.get(index).ok_or(Error::UnknownPath)?;
        Ok(path
            .events
            .iter()
            .map(|e| self.residual(e).unwrap())
            .min()
            .unwrap())
    }
    /// Validate before mutating. Strict chronology guarantees each event occurs once.
    pub fn commit(&mut self, index: usize, amount: u64) -> Result<(), Error> {
        if amount > self.available(index)? {
            return Err(Error::Capacity);
        }
        if amount == 0 {
            return Ok(());
        }
        let path = &self.model.paths[index];
        let score = self
            .numerator
            .checked_add(path.reward * u128::from(amount))
            .ok_or(Error::Overflow)?;
        for e in &path.events {
            *self.used.entry(e.clone()).or_default() += amount;
        }
        *self.amounts.entry(index).or_default() += amount;
        self.numerator = score;
        Ok(())
    }
    /// Reconstruct source, terminal and transition evidence from committed paths.
    pub fn audit(&self) -> Audit {
        let mut a = Audit::default();
        for (&index, &amount) in &self.amounts {
            let events = &self.model.paths[index].events;
            a.source_total += u128::from(amount);
            a.events.entry(events[0].clone()).or_default().injected += amount;
            a.events
                .entry(events.last().unwrap().clone())
                .or_default()
                .terminated += amount;
            for pair in events.windows(2) {
                *a.transitions
                    .entry((pair[0].clone(), pair[1].clone()))
                    .or_default() += amount;
            }
        }
        for (id, &used) in &self.used {
            let balance = a.events.entry(id.clone()).or_default();
            balance.used = used;
            balance.residual = self.residual(id).unwrap();
        }
        a
    }
}
