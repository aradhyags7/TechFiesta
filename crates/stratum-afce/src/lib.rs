//! Serial exact-small AFCE. Failure to exhaust the frontier is never an optimum.
use std::cmp::{Ordering, Reverse};
use std::collections::BinaryHeap;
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
    allocation: Allocation<'a>,
    cursor: usize,
    // The current undecided amount ranges from 0 through cap, inclusive.
    cap: u64,
    upper: u128,
    serial: u64,
}

impl Node<'_> {
    fn key(&self) -> (u128, u128, Reverse<u64>) {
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

/// Every new unit debits a seed and earns at most the next (largest) reward.
/// Independently relaxing cross-path competition also bounds remaining value.
fn bound(a: &Allocation<'_>, cursor: usize, cap: u64) -> u128 {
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
    for (i, path) in paths.iter().enumerate().skip(cursor + 1) {
        if relaxed >= seed_bound {
            break;
        }
        relaxed = relaxed.saturating_add(u128::from(a.available(i).unwrap()) * path.reward);
    }
    a.numerator() + seed_bound.min(relaxed)
}

fn enqueue<'a>(
    queue: &mut BinaryHeap<Node<'a>>,
    metrics: &mut Metrics,
    a: Allocation<'a>,
    cursor: usize,
    cap: u64,
) {
    let upper = bound(&a, cursor, cap);
    queue.push(Node {
        allocation: a,
        cursor,
        cap,
        upper,
        serial: metrics.generated,
    });
    metrics.generated += 1;
    metrics.peak_frontier = metrics.peak_frontier.max(queue.len());
}

/// Explore at most max_states queue pops. No partial result escapes on a limit.
/// Equal objectives keep the first nonempty witness in deterministic queue order.
pub fn exact<'a>(model: &'a Model<'_>, max_states: u64) -> Result<Optimum<'a>, Error> {
    search(model, max_states, true)
}

fn search<'a>(model: &'a Model<'_>, max_states: u64, prune: bool) -> Result<Optimum<'a>, Error> {
    let mut metrics = Metrics::default();
    let mut best = model.empty();
    let mut queue = BinaryHeap::new();
    let root_cap = if model.paths().is_empty() {
        0
    } else {
        best.available(0)?
    };
    enqueue(&mut queue, &mut metrics, model.empty(), 0, root_cap);
    while !queue.is_empty() {
        if metrics.popped >= max_states {
            return Err(Error::StateLimit(metrics));
        }
        let Node {
            mut allocation,
            cursor,
            cap,
            upper,
            ..
        } = queue.pop().unwrap();
        metrics.popped += 1;
        if prune && upper < best.numerator() {
            metrics.pruned += 1;
            continue;
        }
        if allocation.numerator() > best.numerator()
            || (best.amounts().is_empty() && !allocation.amounts().is_empty())
        {
            best = allocation.clone();
        }
        if cursor == model.paths().len() {
            continue;
        }
        // Sorted nonnegative rewards make the entire suffix worth zero.
        // Complete it once, preferring a witness over an empty optimum.
        if prune && model.paths()[cursor].reward == 0 {
            if best.amounts().is_empty() {
                for i in cursor..model.paths().len() {
                    let amount = if i == cursor {
                        cap
                    } else {
                        allocation.available(i)?
                    };
                    if amount > 0 {
                        allocation.commit(i, amount)?;
                        best = allocation;
                        break;
                    }
                }
            }
            continue;
        }
        // Split [0,cap] into the singleton cap and [0,cap-1]. This avoids
        // materializing millions of sibling states for a single large transfer.
        if cap > 0 {
            enqueue(
                &mut queue,
                &mut metrics,
                allocation.clone(),
                cursor,
                cap - 1,
            );
            allocation.commit(cursor, cap)?;
        }
        let next = cursor + 1;
        let next_cap = if next < model.paths().len() {
            allocation.available(next)?
        } else {
            0
        };
        enqueue(&mut queue, &mut metrics, allocation, next, next_cap);
    }
    verify(&best)?;
    Ok(Optimum {
        allocation: best,
        metrics,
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
