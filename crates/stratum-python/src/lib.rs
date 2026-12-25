//! Shared small-payload adapter for the CLI and the Python worker.
#[cfg(feature = "python")]
mod bindings;
mod input;
mod prism;
pub use prism::process_prism;

use input::Config;
use serde::Deserialize;
use serde_json::{json, value::RawValue, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use stratum_afce::{traced, Policy};
use stratum_core::{Id, TimeDelta};
use stratum_flow::{Limits, Run};
use stratum_graph::Ledger;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Failure {
    History,
    Simulation,
    Funds,
    Overflow,
    Baseline,
    Scenario,
    Account,
    Envelope,
    Batch,
    Manifest,
    Ledger,
    Request,
    Conflict,
    Config,
    Snapshot,
    Ring,
    Seed,
    PathLimit,
    Search,
    Closed,
    Internal,
}

impl Failure {
    pub fn code(self) -> &'static str {
        match self {
            Self::History => "invalid_history",
            Self::Simulation => "invalid_schedule",
            Self::Funds => "insufficient_funds",
            Self::Overflow => "balance_overflow",
            Self::Baseline => "stale_baseline",
            Self::Scenario => "invalid_scenario",
            Self::Account => "unknown_account",
            Self::Envelope => "invalid_job",
            Self::Batch => "invalid_batch",
            Self::Manifest => "invalid_manifest",
            Self::Ledger => "invalid_ledger",
            Self::Request => "invalid_request",
            Self::Conflict => "run_conflict",
            Self::Config => "invalid_config",
            Self::Snapshot => "snapshot_mismatch",
            Self::Ring => "invalid_candidate",
            Self::Seed => "unknown_seed",
            Self::PathLimit => "path_limit",
            Self::Search => "search_failed",
            Self::Closed => "snapshot_closed",
            Self::Internal => "internal_error",
        }
    }
}

pub struct Handle {
    runs: std::sync::Mutex<std::collections::HashMap<String, String>>,
    history: Option<Value>,
    ledger: Ledger,
    accounts: BTreeSet<Id>,
    content_hash: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Job<'a> {
    #[serde(borrow)]
    batch: &'a RawValue,
    #[serde(borrow)]
    manifest: &'a RawValue,
    #[serde(borrow)]
    request: &'a RawValue,
    #[serde(borrow)]
    config: &'a RawValue,
}

pub fn simulate(input: &str) -> Result<Value, Failure> {
    guarded(|| {
        stratum_simulator::execute(input).map_err(|e| match e {
            stratum_simulator::Error::Invalid => Failure::Simulation,
            stratum_simulator::Error::InsufficientFunds => Failure::Funds,
            stratum_simulator::Error::Overflow => Failure::Overflow,
        })
    })
}

pub fn process_job(input: &str) -> Result<Value, Failure> {
    guarded(|| {
        let job: Job = serde_json::from_str(input).map_err(|_| Failure::Envelope)?;
        let handle = Handle::load(job.batch.get(), job.manifest.get())?;
        handle.run(job.request.get(), job.config.get())
    })
}

fn guarded<T>(
    work: impl FnOnce() -> Result<T, Failure> + std::panic::UnwindSafe,
) -> Result<T, Failure> {
    std::panic::catch_unwind(work).unwrap_or(Err(Failure::Internal))
}

fn digest(value: &Value) -> String {
    format!("{:x}", Sha256::digest(value.to_string().as_bytes()))
}

impl Handle {
    pub fn run(&self, request: &str, config: &str) -> Result<Value, Failure> {
        let (run, c) = self.prepare(request, config)?;
        let report = solve(&run, &c)?;
        let output = self.render(&report, &c, None)?;
        let context = output["manifest"]["context_sha256"]
            .as_str()
            .ok_or(Failure::Internal)?;
        let mut runs = self.runs.lock().map_err(|_| Failure::Internal)?;
        let bound = runs
            .entry(run.request().run_id.as_str().to_owned())
            .or_insert_with(|| context.to_owned());
        if bound != context {
            return Err(Failure::Conflict);
        }
        Ok(output)
    }

    fn prepare(&self, request: &str, config: &str) -> Result<(Run<'_>, Config), Failure> {
        let mut req = stratum_data::request(request.as_bytes()).map_err(|_| Failure::Request)?;
        let mut c: Config = serde_json::from_str(config).map_err(|_| Failure::Config)?;
        let snapshot = self.ledger.snapshot();
        let ring = &mut c.candidate;
        if req.snapshot_id != snapshot.snapshot_id || ring.snapshot_id != snapshot.snapshot_id {
            return Err(Failure::Snapshot);
        }
        ring.account_ids.sort();
        if req.ring_id != ring.ring_id
            || ring
                .dataset_id
                .as_ref()
                .is_some_and(|id| id != self.ledger.dataset_id())
            || ring.run_id.as_ref().is_some_and(|id| id != &req.run_id)
            || !(0.0..=1.0).contains(&ring.score)
            || ring.account_ids.windows(2).any(|w| w[0] == w[1])
            || ring
                .account_ids
                .iter()
                .any(|id| !self.accounts.contains(id))
        {
            return Err(Failure::Ring);
        }
        if c.observed_at < snapshot.as_of
            || !(1..=10000).contains(&c.overlap_bps)
            || c.trace_limit > 10000
        {
            return Err(Failure::Config);
        }
        let limits = Limits {
            depth: c.depth,
            max_paths: c.max_paths,
            gap: TimeDelta::try_seconds(c.gap_seconds).ok_or(Failure::Config)?,
            horizon: TimeDelta::try_seconds(c.horizon_seconds).ok_or(Failure::Config)?,
        };
        req.seed_transaction_ids.sort();
        let run = Run::new(&self.ledger, req, limits).map_err(|error| match error {
            stratum_flow::Error::PathLimit => Failure::PathLimit,
            stratum_flow::Error::UnknownSeed(_) => Failure::Seed,
            stratum_flow::Error::Limits => Failure::Config,
            _ => Failure::Search,
        })?;
        if ring.currency.as_ref().is_some_and(|currency| {
            run.models().len() != 1 || !run.models().contains_key(currency.as_str())
        }) {
            return Err(Failure::Ring);
        }
        Ok((run, c))
    }

    fn render(
        &self,
        report: &stratum_afce::Report<'_>,
        c: &Config,
        scenario: Option<Value>,
    ) -> Result<Value, Failure> {
        let snapshot = self.ledger.snapshot();
        let ring = &c.candidate;
        let run = report.run();
        let bundle = report
            .evidence(c.observed_at, c.overlap_bps)
            .map_err(|_| Failure::Config)?;
        let req = run.request();
        let mut context = json!({
            "adapter_version": 4,
            "eligibility": "seed-boundary-v1",
            "mode": "budgeted",
            "engine_version": env!("CARGO_PKG_VERSION"),
            "objective": "temporal-10000-v1",
            "dataset_id": self.ledger.dataset_id().as_str(),
            "graph_id": snapshot.graph_id.as_str(),
            "snapshot_id": snapshot.snapshot_id.as_str(),
            "as_of": snapshot.as_of.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string(),
            "ledger_sha256": self.content_hash,
            "run_id": req.run_id.as_str(),
            "ring_id": ring.ring_id.as_str(),
            "candidate_accounts": ring.account_ids.iter().map(Id::as_str).collect::<Vec<_>>(),
            "candidate_score": ring.score,
            "seed_transaction_ids": req.seed_transaction_ids.iter().map(Id::as_str).collect::<Vec<_>>(),
            "observed_at": c.observed_at.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string(),
            "max_states": req.max_states.get(),
            "depth": c.depth,
            "gap_seconds": c.gap_seconds,
            "horizon_seconds": c.horizon_seconds,
            "max_paths": c.max_paths,
            "width": c.width,
            "keep": c.keep,
            "overlap_bps": c.overlap_bps
        });
        if let Some(history) = &self.history {
            context["history"] = history.clone();
        }
        if let Some(scenario) = scenario {
            context["prism"] = scenario;
        }
        let partitions = report
            .partitions()
            .iter()
            .map(|(currency, p)| {
                let model = &run.models()[*currency];
                // Witness availability is independent of search completion.
                let outcome = match p.hypotheses.first() {
                    Some(a) if a.numerator() == 0 => "zero_reward_witness",
                    Some(_) => "witness",
                    None if model.seeds().is_empty() => "no_eligible_seeds",
                    None if model.paths().is_empty() => "no_eligible_paths",
                    None => "no_witness_found",
                };
                json!({
                    "currency": currency,
                    "outcome": outcome,
                    "explored": p.metrics.popped,
                    "generated": p.metrics.generated,
                    "peak_frontier": p.metrics.peak_frontier,
                    "eligible_paths": model.paths().len(),
                    "safe_pruned": p.metrics.pruned,
                    "heuristic_dropped": p.metrics.heuristic_dropped,
                    "pending": p.pending,
                    "best": p.hypotheses.first().map_or(0, |h| h.numerator()).to_string(),
                    "upper": p.upper.map(|n| n.to_string()),
                    "denominator": p.denominator.to_string()
                })
            })
            .collect::<Vec<_>>();
        let leads = bundle
            .leads
            .into_iter()
            .map(|lead| {
                json!({
                    "hypothesis_id": lead.hypothesis_id,
                    "support": lead.support,
                    "representative_id": lead.representative_id,
                    "shared": lead.shared,
                    "union": lead.union,
                    "source_minor": lead.source_minor.to_string(),
                    "paths": lead.paths,
                    "allocations": lead.allocations,
                    "evidence": lead.evidence
                })
            })
            .collect::<Vec<_>>();
        let stop = report.stop().code();
        let manifest = json!({
            "lineage_ring_ids": { (req.snapshot_id.as_str()): req.ring_id.as_str() },
            "context": context,
            "context_sha256": digest(&context),
            "stop": stop,
            "certified": report.certified(),
            "partitions": partitions,
            "leads": leads
        });
        let records = bundle.v1.map(|r| {
            json!({
                "result": r.result,
                "metrics": r.metrics,
                "allocations": r.allocations,
                "evidence": r.evidence
            })
        });
        let mut output = json!({
            "manifest_sha256": digest(&manifest),
            "manifest": manifest,
            "v1": records
        });
        if let Some(trace) = report.trace() {
            output["trace"] = trace.clone();
        }
        Ok(output)
    }
}

fn solve<'a>(run: &'a Run<'_>, c: &Config) -> Result<stratum_afce::Report<'a>, Failure> {
    traced(
        run,
        Policy {
            width: c.width,
            keep: c.keep,
        },
        Default::default(),
        c.trace_limit,
    )
    .map_err(|_| Failure::Search)
}
