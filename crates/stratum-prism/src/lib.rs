//! Account exclusions on a frozen AFCE universe. No ledger writes.
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use stratum_afce::{Partition, Report};
use stratum_core::{Id, Version};
use stratum_flow::Run;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    #[serde(rename = "schema_version")]
    _version: Version,
    scenario_id: Id,
    run_id: Id,
    excluded_account_ids: Vec<Id>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Baseline,
    Exclusions,
    UnknownAccount,
    Incomparable,
}

pub struct Scenario<'a> {
    original: &'a Run<'a>,
    simulated: Run<'a>,
    excluded: BTreeSet<Id>,
    removed: BTreeSet<Id>,
    id: Id,
}

fn strings(ids: &BTreeSet<Id>) -> Vec<&str> {
    ids.iter().map(Id::as_str).collect()
}

impl<'a> Scenario<'a> {
    pub fn new(
        original: &'a Run<'a>,
        request: Request,
        baseline_digest: &str,
    ) -> Result<Self, Error> {
        if request.run_id != original.request().run_id {
            return Err(Error::Baseline);
        }
        let count = request.excluded_account_ids.len();
        let excluded: BTreeSet<_> = request.excluded_account_ids.into_iter().collect();
        if count == 0 || count != excluded.len() {
            return Err(Error::Exclusions);
        }
        let ledger = original
            .models()
            .values()
            .next()
            .ok_or(Error::Baseline)?
            .ledger();
        if excluded.iter().any(|id| !ledger.contains_account(id)) {
            return Err(Error::UnknownAccount);
        }
        let removed = ledger
            .events()
            .iter()
            .filter(|e| {
                excluded.contains(&e.source_account_id)
                    || excluded.contains(&e.destination_account_id)
            })
            .map(|e| e.transaction_id.clone())
            .collect();
        let key = json!([
            "prism-v1",
            baseline_digest,
            request.run_id.as_str(),
            request.scenario_id.as_str(),
            strings(&excluded)
        ]);
        let run_id: Id = format!("prism-{:x}", Sha256::digest(key.to_string().as_bytes()))
            .try_into()
            .unwrap();
        if run_id == request.run_id {
            return Err(Error::Baseline);
        }
        let simulated = original.restricted(run_id, &removed);
        Ok(Self {
            original,
            simulated,
            excluded,
            removed,
            id: request.scenario_id,
        })
    }

    pub fn run(&self) -> &Run<'a> {
        &self.simulated
    }
    pub fn context(&self) -> Value {
        json!({"scenario_id":self.id.as_str(),"baseline_run_id":self.original.request().run_id.as_str(),
            "excluded_account_ids":strings(&self.excluded),"excluded_transaction_ids":strings(&self.removed)})
    }

    /// Compare only the first verified witness in each partition. Event ID
    /// sequences remain stable when path indices shift after exclusions.
    pub fn compare(&self, baseline: &Report<'_>, simulated: &Report<'_>) -> Result<Value, Error> {
        if !std::ptr::eq(baseline.run(), self.original)
            || !std::ptr::eq(simulated.run(), self.run())
            || baseline.policy().width != simulated.policy().width
            || baseline.policy().keep != simulated.policy().keep
        {
            return Err(Error::Incomparable);
        }
        let mut affected = self.excluded.clone();
        let mut metrics = Vec::new();
        for (code, model) in self.simulated.models() {
            let a = &baseline.partitions()[code.as_str()];
            let b = &simulated.partitions()[code.as_str()];
            let before = selected(a);
            let after = selected(b);
            let old = score(a);
            let new = score(b);
            let proven = baseline.certified() && simulated.certified();
            if a.denominator != b.denominator || (proven && new > old) {
                return Err(Error::Incomparable);
            }
            let accounts = |path: &Vec<Id>| {
                path.iter()
                    .flat_map(|id| {
                        let e = model.ledger().event(id.as_str()).unwrap();
                        [
                            e.source_account_id.clone(),
                            e.destination_account_id.clone(),
                        ]
                    })
                    .collect::<Vec<_>>()
            };
            let old_accounts: BTreeSet<_> = before.keys().flat_map(accounts).collect();
            let new_accounts: BTreeSet<_> = after.keys().flat_map(accounts).collect();
            for path in before.keys().chain(after.keys()) {
                if before.get(path) != after.get(path) {
                    affected.extend(accounts(path))
                }
            }
            let amount = |paths: &BTreeMap<Vec<Id>, u64>| {
                paths.values().map(|&n| u128::from(n)).sum::<u128>()
            };
            let status = if model.seeds().is_empty() {
                "no_eligible_seeds"
            } else if b.metrics.popped == 0 {
                "not_explored"
            } else if b.hypotheses.is_empty() {
                "no_witness"
            } else {
                "witness"
            };
            metrics.push(json!({
                "currency":code,"status":status,"certified_comparison":proven,
                "eligible_seed_ids":strings(model.seeds()),
                "denominator":a.denominator.to_string(),
                "baseline_numerator":old.to_string(),"simulated_numerator":new.to_string(),
                "objective_delta_numerator":delta(old,new),
                "baseline_source_minor":amount(&before).to_string(),
                "simulated_source_minor":amount(&after).to_string(),
                "source_delta_minor":delta(amount(&before),amount(&after)),
                "paths_removed":before.keys().filter(|p|!after.contains_key(*p)).count(),
                "paths_added":after.keys().filter(|p|!before.contains_key(*p)).count(),
                "supported_accounts_removed":old_accounts.difference(&new_accounts).map(Id::as_str).collect::<Vec<_>>(),
                "supported_accounts_added":new_accounts.difference(&old_accounts).map(Id::as_str).collect::<Vec<_>>()
            }));
        }
        let result = json!({"schema_version":"1.0.0","scenario_id":self.id.as_str(),
            "baseline_run_id":self.original.request().run_id.as_str(),
            "simulated_run_id":self.simulated.request().run_id.as_str(),
            "affected_account_ids":strings(&affected)});
        Ok(json!({"result":result,"excluded_event_count":self.removed.len(),"comparisons":metrics}))
    }
}

fn score(p: &Partition<'_>) -> u128 {
    p.hypotheses.first().map_or(0, |h| h.numerator())
}
fn selected(p: &Partition<'_>) -> BTreeMap<Vec<Id>, u64> {
    let Some(h) = p.hypotheses.first() else {
        return BTreeMap::new();
    };
    h.amounts()
        .iter()
        .map(|(&i, &amount)| (h.model().paths()[i].events.clone(), amount))
        .collect()
}
fn delta(before: u128, after: u128) -> String {
    if before >= after {
        (before - after).to_string()
    } else {
        format!("-{}", after - before)
    }
}
