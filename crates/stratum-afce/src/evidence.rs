//! Local evidence assembly. Only the individual v1 records are wire shapes.
use super::{Report, Stop};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use stratum_core::Instant;

#[derive(Debug)]
pub struct Lead {
    pub support: Value,
    pub hypothesis_id: String,
    pub representative_id: String,
    pub shared: usize,
    pub union: usize,
    pub source_minor: u128,
    pub paths: Vec<(Vec<String>, u64)>,
    pub allocations: Vec<Value>,
    pub evidence: Value,
}

#[derive(Debug)]
pub struct Records {
    /// One winning witness per currency. No alternatives in these references.
    pub result: Value,
    pub metrics: Value,
    pub allocations: Vec<Value>,
    pub evidence: Vec<Value>,
}

#[derive(Debug)]
pub struct Bundle {
    pub leads: Vec<Lead>,
    /// Cancelled, deadline and heuristic-loss reports require richer status metadata.
    pub v1: Option<Records>,
}

fn digest(parts: Value) -> String {
    format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&parts).expect("JSON value"))
    )
}

/// Assign only against earlier representatives. Each list is one currency
/// in one frozen run. Nonempty event intersection also implies overlapping time.
fn group(
    reps: &mut Vec<(String, BTreeSet<String>)>,
    id: &str,
    events: BTreeSet<String>,
    bps: u16,
) -> (String, usize, usize) {
    for (name, other) in reps.iter() {
        let shared = events.intersection(other).count();
        let union = events.len() + other.len() - shared;
        if shared > 0 && (shared as u128) * 10000 >= (union as u128) * u128::from(bps) {
            return (name.clone(), shared, union);
        }
    }
    let count = events.len();
    reps.push((id.to_owned(), events));
    (id.to_owned(), count, count)
}

#[derive(Debug, PartialEq, Eq)]
pub enum EvidenceError {
    Threshold,
    BeforeSnapshot,
}

impl Report<'_> {
    /// observed_at is the supplied evidence collection time, never an inferred event time.
    pub fn evidence(
        &self,
        observed_at: Instant,
        threshold_bps: u16,
    ) -> Result<Bundle, EvidenceError> {
        if !(1..=10000).contains(&threshold_bps) {
            return Err(EvidenceError::Threshold);
        }
        let request = self.run.request();
        let run_id = request.run_id.as_str();
        let snapshot = request.snapshot_id.as_str();
        let observed = observed_at.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string();
        let mut leads = vec![];
        let mut allocations = vec![];
        let mut evidence = vec![];
        let mut pruned = 0;
        let mut publish = matches!(self.stop, Stop::StateLimit | Stop::FrontierEmpty);
        for (&currency, part) in &self.partitions {
            let model = &self.run.models()[currency];
            let ledger = model.ledger();
            if observed_at < ledger.snapshot().as_of {
                return Err(EvidenceError::BeforeSnapshot);
            }
            let mut reps = vec![];
            pruned += part.metrics.pruned;
            publish &= part.metrics.heuristic_dropped == 0;
            for (rank, a) in part.hypotheses.iter().enumerate() {
                let (hid, paths) = identify(a, request, currency);
                let audit = a.audit();
                let ids: Vec<_> = audit.events.keys().map(|k| k.as_str()).collect();
                let (representative_id, shared, union) = group(
                    &mut reps,
                    &hid,
                    ids.iter().map(|s| s.to_string()).collect(),
                    threshold_bps,
                );
                let eid = digest(json!(["evidence-v1", hid, ids, observed]));
                let record = json!({"schema_version":"1.0.0","run_id":run_id,"evidence_id":eid,"observed_at":observed,"transaction_ids":ids});
                let rows:Vec<_>=audit.events.iter().map(|(k,b)|{
 let aid=digest(json!(["allocation-v1",hid,k.as_str(),b.used]));
 json!({"schema_version":"1.0.0","run_id":run_id,"allocation_id":aid,"transaction_id":k.as_str(),"amount_minor":b.used,"currency":currency})
 }).collect();
                if rank == 0 {
                    allocations.extend(rows.iter().cloned());
                    evidence.push(record.clone());
                }
                leads.push(Lead {
                    support: json!({
                        "currency": currency, "rank": rank + 1,
                        "numerator": a.numerator().to_string(),
                        "unresolved_seed_minor": (part.denominator / stratum_flow::SCALE - audit.source_total).to_string(),
                        "events": audit.events.iter().map(|(id,b)|json!({
                            "transaction_id":id.as_str(), "observed_minor":b.used+b.residual,
                            "residual_minor":b.residual, "injected_minor":b.injected,
                            "terminated_minor":b.terminated
                        })).collect::<Vec<_>>(),
                        "transitions": audit.transitions.iter().map(|((from,to),amount)|json!({
                            "from":from.as_str(),"to":to.as_str(),"amount_minor":amount
                        })).collect::<Vec<_>>()
                    }),
                    hypothesis_id: hid,
                    representative_id,
                    shared,
                    union,
                    source_minor: audit.source_total,
                    paths,
                    allocations: rows,
                    evidence: record,
                });
            }
        }
        let v1=publish.then(||{
 let allocation_ids=allocations.iter().map(|v|&v["allocation_id"]).collect::<Vec<_>>();
 let evidence_ids=evidence.iter().map(|v|&v["evidence_id"]).collect::<Vec<_>>();
 let result=json!({"schema_version":"1.0.0","run_id":run_id,"snapshot_id":snapshot,"budget_exhausted":self.stop==Stop::StateLimit,"allocation_ids":allocation_ids,"evidence_ids":evidence_ids});
 let metrics=json!({"schema_version":"1.0.0","run_id":run_id,"explored":self.explored(),"pruned":pruned,"elapsed_ms":self.elapsed_ms});
 Records{result,metrics,allocations,evidence}
 });
        Ok(Bundle { leads, v1 })
    }
}

#[test]
fn representatives_prevent_transitive_chaining() {
    let mut reps = vec![];
    for (name, ids, expected) in [
        ("a", ["1", "2"], "a"),
        ("b", ["2", "3"], "a"),
        ("c", ["3", "4"], "c"),
    ] {
        assert_eq!(
            group(
                &mut reps,
                name,
                ids.map(String::from).into_iter().collect(),
                3000
            )
            .0,
            expected
        );
    }
}

pub(crate) fn identify(
    a: &stratum_flow::Allocation<'_>,
    request: &stratum_core::Request,
    currency: &str,
) -> (String, Vec<(Vec<String>, u64)>) {
    let mut paths: Vec<_> = a
        .amounts()
        .iter()
        .map(|(&i, &amount)| {
            let ids = a.model().paths()[i]
                .events
                .iter()
                .map(|k| k.as_str().to_owned())
                .collect::<Vec<_>>();
            (ids, amount)
        })
        .collect();
    paths.sort();
    let hid = digest(json!([
        "hypothesis-v1",
        a.model().ledger().dataset_id().as_str(),
        request.snapshot_id.as_str(),
        request.run_id.as_str(),
        currency,
        paths
    ]));
    (hid, paths)
}
