//! Serial AFCE with separate exact and anytime result types.
mod anytime;
pub use anytime::*;
pub mod evidence;
#[cfg(feature = "benchmarks")]
pub mod measurement;
mod trace;
use std::cmp::{Ordering, Reverse};
use std::collections::BTreeSet;
use stratum_flow::{Allocation, Model};

/// Process currencies in code order, charging each pop to the request once.
pub fn exact_run<'a>(
    run: &'a stratum_flow::Run<'_>,
) -> Result<std::collections::BTreeMap<&'a str, Optimum<'a>>, Error> {
    let mut remaining = run.request().max_states.get();
    let mut results = std::collections::BTreeMap::new();
    for (currency, model) in run.models() {
        let result = exact(model, remaining)?;
        remaining -= result.metrics.popped;
        results.insert(currency.as_str(), result);
    }
    Ok(results)
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Metrics {
    pub popped: u64,
    pub generated: u64,
    pub pruned: u64,
    pub heuristic_dropped: u64,
    pub peak_frontier: usize,
}

#[derive(Debug)]
pub struct Optimum<'a> {
    pub allocation: Allocation<'a>,
    pub metrics: Metrics,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    StateLimit(Metrics),
    Allocation(stratum_flow::Error),
    Verification,
}

impl From<stratum_flow::Error> for Error {
    fn from(value: stratum_flow::Error) -> Self {
        Self::Allocation(value)
    }
}

struct Node<'a> {
    #[cfg(feature = "benchmarks")]
    fifo: bool,
    allocation: Allocation<'a>,
    cursor: usize,
    // The current undecided amount ranges from 0 through cap, inclusive.
    cap: u64,
    upper: u128,
    serial: u64,
    parent: Option<u64>,
}

impl Node<'_> {
    fn key(&self) -> (u128, u128, Reverse<u64>) {
        #[cfg(feature = "benchmarks")]
        if self.fifo {
            return (0, 0, Reverse(self.serial));
        }
        (
            self.upper,
            self.allocation.numerator(),
            Reverse(self.serial),
        )
    }
}
impl Ord for Node<'_> {
    fn cmp(&self, other: &Self) -> Ordering {
        self.key().cmp(&other.key())
    }
}
impl PartialOrd for Node<'_> {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl PartialEq for Node<'_> {
    fn eq(&self, other: &Self) -> bool {
        self.key() == other.key()
    }
}
impl Eq for Node<'_> {}

/// For a single seed with two-event paths, every exit is distinct.
/// A decision on one exit can only affect later paths via the shared seed.
/// Each entry stores the maximum exit capacity and relaxed reward of a suffix.
fn fanout_suffix(model: &Model<'_>) -> Vec<(u64, u128)> {
    let paths = model.paths();
    if paths.len() < 32 || model.seeds().len() != 1 || paths.iter().any(|p| p.events.len() != 2) {
        return Vec::new();
    }
    let mut suffix = vec![(0u64, 0u128); paths.len() + 1];
    for (i, path) in paths.iter().enumerate().rev() {
        let amount = model
            .ledger()
            .event(path.events[1].as_str())
            .unwrap()
            .amount_minor
            .minor();
        let (largest, sum) = suffix[i + 1];
        suffix[i] = (
            largest.max(amount),
            sum.saturating_add(u128::from(amount) * path.reward),
        );
    }
    suffix
}

/// Every new unit debits a seed and earns at most the next (largest) reward.
/// Independently relaxing cross-path competition also bounds remaining value.
fn bound(a: &Allocation<'_>, cursor: usize, cap: u64, suffix: &[(u64, u128)]) -> u128 {
    let m = a.model();
    let paths = m.paths();
    let Some(first) = paths.get(cursor) else {
        return a.numerator();
    };
    let remaining: u128 = m
        .seeds()
        .iter()
        .map(|s| u128::from(a.residual(s).unwrap()))
        .sum();
    let seed_bound = remaining * first.reward;
    let mut relaxed = u128::from(cap) * first.reward;
    if let Some(&(largest, sum)) = suffix.get(cursor + 1) {
        // The current cursor can have an artificial cap from lazy branching.
        // Later exits retain their full capacities only under this condition.
        if remaining >= u128::from(largest) {
            return a.numerator() + seed_bound.min(relaxed.saturating_add(sum));
        }
    }
    for (i, path) in paths.iter().enumerate().skip(cursor + 1) {
        if relaxed >= seed_bound {
            break;
        }
        relaxed = relaxed.saturating_add(u128::from(a.available(i).unwrap()) * path.reward);
    }
    a.numerator() + seed_bound.min(relaxed)
}

fn enqueue<'a>(
    queue: &mut BTreeSet<Node<'a>>,
    metrics: &mut Metrics,
    a: Allocation<'a>,
    cursor: usize,
    cap: u64,
    parent: Option<u64>,
    suffix: &[(u64, u128)],
    #[cfg(feature = "benchmarks")] fifo: bool,
) {
    #[cfg(feature = "profile-bounds")]
    let started = std::time::Instant::now();
    let upper = bound(&a, cursor, cap, suffix);
    #[cfg(feature = "profile-bounds")]
    measurement::record_bound(started.elapsed().as_nanos());
    queue.insert(Node {
        #[cfg(feature = "benchmarks")]
        fifo,
        allocation: a,
        cursor,
        cap,
        upper,
        serial: metrics.generated,
        parent,
    });
    metrics.generated += 1;
}

/// Explore at most max_states queue pops. No partial result escapes on a limit.
/// Equal objectives keep the first nonempty witness in deterministic queue order.
pub fn exact<'a>(model: &'a Model<'_>, max_states: u64) -> Result<Optimum<'a>, Error> {
    search(model, max_states, true)
}

fn search<'a>(model: &'a Model<'_>, max_states: u64, prune: bool) -> Result<Optimum<'a>, Error> {
    let mut engine = Engine::new(model, Policy::default())?;
    while !engine.queue.is_empty() {
        if engine.metrics.popped >= max_states {
            return Err(Error::StateLimit(engine.metrics));
        }
        engine.step(prune)?;
    }
    let allocation = engine
        .archive
        .into_iter()
        .next()
        .unwrap_or_else(|| model.empty());
    verify(&allocation)?;
    Ok(Optimum {
        allocation,
        metrics: engine.metrics,
    })
}

// Recompute evidence totals from paths without consulting the residual cache.
fn verify(a: &Allocation<'_>) -> Result<(), Error> {
    let mut score = 0u128;
    let mut totals = std::collections::BTreeMap::new();
    for (&i, &amount) in a.amounts() {
        let p = &a.model().paths()[i];
        score += p.reward * u128::from(amount);
        for event in &p.events {
            *totals.entry(event).or_insert(0u128) += u128::from(amount);
        }
    }
    for (id, used) in totals {
        let capacity = a
            .model()
            .ledger()
            .event(id.as_str())
            .ok_or(Error::Verification)?
            .amount_minor
            .minor();
        if used > u128::from(capacity) || a.residual(id) != Some(capacity - used as u64) {
            return Err(Error::Verification);
        }
    }
    if score != a.numerator() || score > a.model().denominator() {
        return Err(Error::Verification);
    }
    Ok(())
}

#[cfg(test)]
mod properties;
