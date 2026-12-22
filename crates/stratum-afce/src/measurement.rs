//! Opt-in controls for matched single-currency reconstruction experiments.
use super::{verify, Allocation, Engine, Error, Metrics, Model, Policy};

#[cfg(feature = "profile-bounds")]
thread_local! {static BOUND_NS:std::cell::Cell<u128>=const{std::cell::Cell::new(0)};}
#[cfg(feature = "profile-bounds")]
pub(crate) fn record_bound(elapsed: u128) {
    BOUND_NS.with(|c| c.set(c.get() + elapsed));
}

pub fn take_bound_ns() -> Option<u128> {
    #[cfg(feature = "profile-bounds")]
    {
        Some(BOUND_NS.with(|c| c.replace(0)))
    }
    #[cfg(not(feature = "profile-bounds"))]
    {
        None
    }
}

pub struct Sample<'a> {
    pub allocation: Allocation<'a>,
    pub metrics: Metrics,
    pub exhausted: bool,
}

pub fn search<'a>(
    model: &'a Model<'_>,
    policy: Policy,
    budget: u64,
    fifo: bool,
    prune: bool,
) -> Result<Sample<'a>, Error> {
    let mut engine = Engine::new(model, policy)?;
    if fifo {
        if let Some(mut root) = engine.queue.pop_first() {
            root.fifo = true;
            engine.queue.insert(root);
        }
    }
    while !engine.queue.is_empty() && engine.metrics.popped < budget {
        engine.step(prune)?;
    }
    let allocation = engine
        .archive
        .into_iter()
        .next()
        .unwrap_or_else(|| model.empty());
    verify(&allocation)?;
    Ok(Sample {
        allocation,
        metrics: engine.metrics,
        exhausted: !engine.queue.is_empty(),
    })
}
