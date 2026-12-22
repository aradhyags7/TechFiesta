use super::{guarded, solve, Failure, Handle};
use serde::Deserialize;
use serde_json::{json, value::RawValue, Value};
use stratum_prism::{Error, Scenario};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Job<'a> {
    #[serde(borrow)]
    batch: &'a RawValue,
    #[serde(borrow)]
    manifest: &'a RawValue,
    #[serde(borrow)]
    baseline: &'a RawValue,
    #[serde(borrow)]
    request: &'a RawValue,
}

pub fn process_prism(input: &str) -> Result<Value, Failure> {
    guarded(|| {
        let j: Job = serde_json::from_str(input).map_err(|_| Failure::Envelope)?;
        Handle::load(j.batch.get(), j.manifest.get())?.prism(j.baseline.get(), j.request.get())
    })
}

impl Handle {
    pub fn prism(&self, baseline: &str, request: &str) -> Result<Value, Failure> {
        let request = serde_json::from_str(request).map_err(|_| Failure::Scenario)?;
        let mut saved: Value = serde_json::from_str(baseline).map_err(|_| Failure::Baseline)?;
        // Optional queue telemetry is outside the reproducible AFCE result.
        saved
            .as_object_mut()
            .ok_or(Failure::Baseline)?
            .remove("trace");
        let manifest = &saved["manifest"];
        let c = &manifest["context"];
        if c.get("prism").is_some()
            || c["ledger_sha256"] != self.content_hash
            || c["snapshot_id"] != self.ledger.snapshot().snapshot_id.as_str()
            || saved["manifest_sha256"] != super::digest(manifest)
        {
            return Err(Failure::Baseline);
        }
        let afce = json!({"schema_version":"1.0.0","run_id":c["run_id"],"ring_id":c["ring_id"],
 "snapshot_id":c["snapshot_id"],"seed_transaction_ids":c["seed_transaction_ids"],"max_states":c["max_states"]});
        let mut config = json!({"candidate":{"schema_version":"1.0.0","ring_id":c["ring_id"],
 "snapshot_id":c["snapshot_id"],"account_ids":c["candidate_accounts"],"score":c["candidate_score"]}});
        for key in [
            "observed_at",
            "depth",
            "gap_seconds",
            "horizon_seconds",
            "max_paths",
            "overlap_bps",
            "width",
            "keep",
        ] {
            config[key] = c[key].clone();
        }
        let (run, config) = self
            .prepare(&afce.to_string(), &config.to_string())
            .map_err(|_| Failure::Baseline)?;
        let baseline_hash = saved["manifest_sha256"]
            .as_str()
            .ok_or(Failure::Baseline)?
            .to_owned();
        let scenario = Scenario::new(&run, request, &baseline_hash).map_err(|e| match e {
            Error::Baseline => Failure::Baseline,
            Error::UnknownAccount => Failure::Account,
            _ => Failure::Scenario,
        })?;

        // Verify all deterministic baseline fields against a fresh native replay.
        let original = solve(&run, &config)?;
        let mut replay = self.render(&original, &config, None)?;
        for data in [&mut saved, &mut replay] {
            if !data["v1"].is_null() {
                let elapsed = data
                    .pointer_mut("/v1/metrics/elapsed_ms")
                    .ok_or(Failure::Baseline)?;
                if !elapsed.is_u64() {
                    return Err(Failure::Baseline);
                }
                *elapsed = json!(0);
            }
        }
        if saved != replay {
            return Err(Failure::Baseline);
        }
        let simulated = solve(scenario.run(), &config)?;
        let mut output = scenario
            .compare(&original, &simulated)
            .map_err(|_| Failure::Search)?;
        let mut context = scenario.context();
        context["baseline_manifest_sha256"] = json!(baseline_hash);
        output["simulated"] = self.render(&simulated, &config, Some(context))?;
        output["baseline_manifest_sha256"] = json!(baseline_hash);
        output["baseline_stop"] = saved["manifest"]["stop"].clone();
        output["baseline_certified"] = json!(original.certified());
        Ok(output)
    }
}
