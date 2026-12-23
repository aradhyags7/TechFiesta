use super::{enqueue, verify, Allocation, Error, Metrics, Model, Node};
use std::collections::{BTreeMap, BTreeSet};
use std::num::NonZeroUsize;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Instant;
use stratum_flow::Run;

#[derive(Debug, Clone, Copy)]
pub struct Policy {
    /// Maximum retained frontier per currency. None disables heuristic dropping.
    pub width: Option<NonZeroUsize>,
    /// Maximum distinct feasible examples retained per currency, including the best.
    pub keep: NonZeroUsize,
}
impl Default for Policy {
    fn default() -> Self {
        Self {
            width: None,
            keep: NonZeroUsize::MIN,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stop {
    FrontierEmpty,
    StateLimit,
    Cancelled,
    Deadline,
}
impl Stop {
    pub fn code(self) -> &'static str {
        match self {
            Self::StateLimit => "state_limit",
            Self::FrontierEmpty => "frontier_empty",
            Self::Cancelled => "cancelled",
            Self::Deadline => "deadline",
        }
    }
}

#[derive(Default)]
pub struct Controls<'a> {
    pub deadline: Option<Instant>,
    pub cancel: Option<&'a AtomicBool>,
}

#[derive(Debug)]
pub struct Partition<'a> {
    pub metrics: Metrics,
    /// Best first. Empty means no positive allocation was found.
    pub hypotheses: Vec<Allocation<'a>>,
    pub pending: usize,
    /// Integer objective numerator. Never claimed after a heuristic drop.
    pub upper: Option<u128>,
    pub denominator: u128,
}

#[derive(Debug)]
pub struct Report<'a> {
    pub(crate) trace: Option<serde_json::Value>,
    pub(crate) run: &'a Run<'a>,
    pub(crate) stop: Stop,
    policy: Policy,
    pub(crate) elapsed_ms: u64,
    pub(crate) partitions: BTreeMap<&'a str, Partition<'a>>,
}

impl<'a> Report<'a> {
    pub fn trace(&self) -> Option<&serde_json::Value> {
        self.trace.as_ref()
    }
    pub fn run(&self) -> &'a Run<'a> {
        self.run
    }
    pub fn stop(&self) -> Stop {
        self.stop
    }
    pub fn policy(&self) -> Policy {
        self.policy
    }
    pub fn elapsed_ms(&self) -> u64 {
        self.elapsed_ms
    }
    pub fn partitions(&self) -> &BTreeMap<&'a str, Partition<'a>> {
        &self.partitions
    }
    pub fn explored(&self) -> u64 {
        self.partitions.values().map(|p| p.metrics.popped).sum()
    }
    pub fn certified(&self) -> bool {
        self.stop == Stop::FrontierEmpty && self.partitions.values().all(|p| p.upper.is_some())
    }
}

pub(super) struct Engine<'a> {
    suffix: Vec<(u64, u128)>,
    pub(super) dropped: Option<u64>,
    pub(super) queue: BTreeSet<Node<'a>>,
    pub(super) metrics: Metrics,
    pub(super) archive: Vec<Allocation<'a>>,
    policy: Policy,
}

impl<'a> Engine<'a> {
    pub(super) fn new(model: &'a Model<'_>, policy: Policy) -> Result<Self, Error> {
        let mut metrics = Metrics::default();
        let mut queue = BTreeSet::new();
        let root = model.empty();
        let suffix = super::fanout_suffix(model);
        let cap = if model.paths().is_empty() {
            0
        } else {
            root.available(0)?
        };
        // A fully masked Prism partition has a known zero optimum.
        if !model.seeds().is_empty() {
            enqueue(
                &mut queue,
                &mut metrics,
                root,
                0,
                cap,
                None,
                &suffix,
                #[cfg(feature = "benchmarks")]
                false,
            );
            metrics.peak_frontier = 1;
        }
        Ok(Self {
            suffix,
            dropped: None,
            metrics,
            queue,
            archive: vec![],
            policy,
        })
    }
    fn score(&self) -> u128 {
        self.archive.first().map_or(0, |a| a.numerator())
    }
    fn consider(&mut self, a: &Allocation<'a>) -> Result<(), Error> {
        if a.amounts().is_empty() || self.archive.iter().any(|h| h.amounts() == a.amounts()) {
            return Ok(());
        }
        let rank = self
            .archive
            .partition_point(|h| h.numerator() >= a.numerator());
        if rank < self.policy.keep.get() {
            verify(a)?;
            self.archive.insert(rank, a.clone());
            self.archive.truncate(self.policy.keep.get());
        }
        Ok(())
    }
    pub(super) fn step(&mut self, prune: bool) -> Result<(), Error> {
        self.dropped = None;
        let Node {
            mut allocation,
            serial,
            #[cfg(feature = "benchmarks")]
            fifo,
            cursor,
            cap,
            upper,
            ..
        } = self.queue.pop_last().expect("nonempty frontier");
        self.metrics.popped += 1;
        let model = allocation.model();
        self.consider(&allocation)?;
        if prune && upper < self.score() {
            self.metrics.pruned += 1;
            return Ok(());
        }
        if cursor == model.paths().len() {
            return Ok(());
        }
        // A zero-reward suffix cannot improve the objective. Keep a witness if possible.
        if prune && model.paths()[cursor].reward == 0 {
            if self.archive.is_empty() {
                for i in cursor..model.paths().len() {
                    let amount = if i == cursor {
                        cap
                    } else {
                        allocation.available(i)?
                    };
                    if amount > 0 {
                        allocation.commit(i, amount)?;
                        self.consider(&allocation)?;
                        break;
                    }
                }
            }
            return Ok(());
        }
        // Lazy integer branching partitions [0,cap] into cap and [0,cap-1].
        if cap > 0 {
            enqueue(
                &mut self.queue,
                &mut self.metrics,
                allocation.clone(),
                cursor,
                cap - 1,
                Some(serial),
                &self.suffix,
                #[cfg(feature = "benchmarks")]
                fifo,
            );
            allocation.commit(cursor, cap)?;
            // A generated child is feasible even if it never reaches the front.
            self.consider(&allocation)?;
        }
        let next = cursor + 1;
        let next_cap = if next < model.paths().len() {
            allocation.available(next)?
        } else {
            0
        };
        enqueue(
            &mut self.queue,
            &mut self.metrics,
            allocation,
            next,
            next_cap,
            Some(serial),
            &self.suffix,
            #[cfg(feature = "benchmarks")]
            fifo,
        );
        if self
            .policy
            .width
            .is_some_and(|w| self.queue.len() > w.get())
        {
            self.dropped = self.queue.pop_first().map(|n| n.serial);
            self.metrics.heuristic_dropped += 1;
        }
        self.metrics.peak_frontier = self.metrics.peak_frontier.max(self.queue.len());
        Ok(())
    }
    fn finish(self, denominator: u128) -> Partition<'a> {
        let upper = (self.metrics.heuristic_dropped == 0)
            .then(|| self.score().max(self.queue.last().map_or(0, |n| n.upper)));
        Partition {
            metrics: self.metrics,
            hypotheses: self.archive,
            pending: self.queue.len(),
            upper,
            denominator,
        }
    }
}

/// Round-robin over currency codes. Check controls before each dequeue.
/// Input preparation and path enumeration precede this search timer.
pub fn anytime<'a>(
    run: &'a Run<'_>,
    policy: Policy,
    controls: Controls<'_>,
) -> Result<Report<'a>, Error> {
    traced(run, policy, controls, 0)
}

pub fn traced<'a>(
    run: &'a Run<'_>,
    policy: Policy,
    controls: Controls<'_>,
    limit: usize,
) -> Result<Report<'a>, Error> {
    let mut trace = super::trace::Trace::new(limit);
    let start = Instant::now();
    let mut engines = Vec::new();
    for (currency, m) in run.models() {
        engines.push((currency.as_str(), m.denominator(), Engine::new(m, policy)?))
    }
    let mut remaining = run.request().max_states.get();
    let stop = 'run: loop {
        let mut advanced = false;
        for (currency, _, engine) in &mut engines {
            if engine.queue.is_empty() {
                continue;
            }
            if controls
                .cancel
                .is_some_and(|flag| flag.load(Ordering::Relaxed))
            {
                break 'run Stop::Cancelled;
            }
            if controls.deadline.is_some_and(|end| Instant::now() >= end) {
                break 'run Stop::Deadline;
            }
            if remaining == 0 {
                break 'run Stop::StateLimit;
            }
            trace.step(run.request(), currency, engine)?;
            remaining -= 1;
            advanced = true;
        }
        if !advanced {
            break Stop::FrontierEmpty;
        }
    };
    let partitions = engines
        .into_iter()
        .map(|(code, den, e)| (code, e.finish(den)))
        .collect();
    let mut report = Report {
        trace: None,
        run,
        stop,
        policy,
        partitions,
        elapsed_ms: start.elapsed().as_millis().try_into().unwrap_or(u64::MAX),
    };
    report.trace = trace.finish(&report);
    Ok(report)
}
