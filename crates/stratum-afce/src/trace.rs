//! A bounded prefix of actual queue pops. No wall clock or payload logging.
use super::{Engine, Error, Report};
use serde_json::{json, Value};
use stratum_core::Id;

pub(super) struct Trace {
    limit: usize,
    events: Vec<Value>,
}

impl Trace {
    pub fn new(limit: usize) -> Self {
        Self {
            limit,
            events: vec![],
        }
    }
    pub fn step(
        &mut self,
        request: &stratum_core::Request,
        currency: &str,
        engine: &mut Engine<'_>,
    ) -> Result<(), Error> {
        if self.events.len() >= self.limit {
            return engine.step(true);
        }
        let node = engine.queue.last().expect("nonempty frontier");
        let paths = node.allocation.model().paths();
        let path = paths.get(node.cursor);
        let ids = path.map(|p| p.events.iter().map(Id::as_str).collect::<Vec<_>>());
        let old = engine.archive.first().map(|a| a.numerator());
        let pruned = engine.metrics.pruned;
        let generated = engine.metrics.generated;
        let mut event = json!({
        "sequence":self.events.len(),"currency":currency,"state":node.serial,"parent":node.parent,
        "cursor":node.cursor,"transaction_ids":ids,"cap_minor":node.cap,
        "upper":node.upper.to_string(),"objective":node.allocation.numerator().to_string()
        });
        engine.step(true)?;
        event["action"] = json!(if engine.metrics.pruned > pruned {
            "bound_prune"
        } else if engine.metrics.generated > generated {
            "expand"
        } else {
            "terminal"
        });
        event["children"] = json!((generated..engine.metrics.generated).collect::<Vec<_>>());
        event["heuristic_drop"] = json!(engine.dropped);
        if let Some(a) = engine
            .archive
            .first()
            .filter(|a| Some(a.numerator()) != old)
        {
            let support = a.audit();
            event["incumbent"] = json!({
            "hypothesis_id":super::evidence::identify(a,request,currency).0,
            "objective":a.numerator().to_string(),"source_minor":support.source_total.to_string(),
            "transaction_ids":support.events.keys().map(Id::as_str).collect::<Vec<_>>()
            });
        }
        self.events.push(event);
        Ok(())
    }
    pub fn finish(self, report: &Report<'_>) -> Option<Value> {
        if self.limit == 0 {
            return None;
        }
        let req = report.run().request();
        let explored = report.explored();
        Some(json!({
        "trace_version":1,"run_id":req.run_id.as_str(),"snapshot_id":req.snapshot_id.as_str(),
        "seed_transaction_ids":req.seed_transaction_ids.iter().map(Id::as_str).collect::<Vec<_>>(),
        "explored":explored,"dropped_events":explored-self.events.len() as u64,
        "events":self.events,"certified":report.certified(),
        "stop":report.stop().code(),
        "safe_pruned":report.partitions().values().map(|p|p.metrics.pruned).sum::<u64>(),
        "heuristic_dropped":report.partitions().values().map(|p|p.metrics.heuristic_dropped).sum::<u64>()
        }))
    }
}
