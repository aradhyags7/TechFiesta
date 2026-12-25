use crate::{Failure, Handle};
use serde::{Deserialize, Deserializer};
use std::collections::{BTreeSet, HashMap};
use std::num::NonZeroUsize;
use stratum_core::{Graph, Id, Instant, Snapshot, Version};
use stratum_graph::Ledger;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Arrival {
    transaction_id: Id,
    #[serde(deserialize_with = "stratum_core::utc")]
    available_at: Instant,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Visibility {
    Observed,
    Retrospective,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct History {
    visibility: Visibility,
    model_version: Id,
    #[serde(deserialize_with = "stratum_core::utc")]
    model_cutoff: Instant,
    #[serde(deserialize_with = "stratum_core::utc")]
    candidate_as_of: Instant,
    #[serde(default)]
    arrivals: Vec<Arrival>,
}

impl History {
    fn apply(
        self,
        cutoff: Instant,
        rows: &mut Vec<stratum_core::Transaction>,
        sequence: &mut HashMap<Id, u64>,
    ) -> Result<serde_json::Value, Failure> {
        if self.model_cutoff > self.candidate_as_of || self.candidate_as_of > cutoff {
            return Err(Failure::History);
        }
        let mut arrivals = std::collections::BTreeMap::new();
        for row in self.arrivals {
            if arrivals
                .insert(row.transaction_id, row.available_at)
                .is_some()
            {
                return Err(Failure::History);
            }
        }
        let ids: BTreeSet<_> = rows.iter().map(|r| &r.transaction_id).collect();
        if sequence.keys().any(|id| !ids.contains(id)) {
            return Err(Failure::History);
        }
        let mode = match self.visibility {
            Visibility::Observed => {
                if ids.len() != arrivals.len() || ids.iter().any(|id| !arrivals.contains_key(*id)) {
                    return Err(Failure::History);
                }
                "observed"
            }
            Visibility::Retrospective => {
                if !arrivals.is_empty() {
                    return Err(Failure::History);
                }
                "retrospective"
            }
        };
        rows.retain(|e| {
            e.timestamp <= cutoff && arrivals.get(&e.transaction_id).is_none_or(|t| *t <= cutoff)
        });
        let visible: BTreeSet<_> = rows.iter().map(|r| &r.transaction_id).collect();
        sequence.retain(|id, _| visible.contains(id));
        let times: Vec<_> = arrivals
            .iter()
            .filter(|(k, _)| visible.contains(*k))
            .map(|(k, v)| (k.as_str(), v.to_rfc3339()))
            .collect();
        Ok(serde_json::json!({
            "visibility":mode,"model_version":self.model_version.as_str(),
            "model_cutoff":self.model_cutoff.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string(),
            "candidate_as_of":self.candidate_as_of.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string(),
            "visible_transactions":visible.len(),
            "availability_sha256":super::digest(&serde_json::json!(times))
        }))
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    #[serde(default, deserialize_with = "history")]
    history: Option<History>,
    dataset_id: Id,
    graph: Graph,
    snapshot: Snapshot,
    #[serde(default, deserialize_with = "sequence")]
    source_sequence: HashMap<Id, u64>,
}
fn history<'de, D: Deserializer<'de>>(d: D) -> Result<Option<History>, D::Error> {
    History::deserialize(d).map(Some)
}

// A repeated transaction key must never silently replace its ordering evidence.
fn sequence<'de, D: Deserializer<'de>>(d: D) -> Result<HashMap<Id, u64>, D::Error> {
    struct Unique;
    impl<'de> serde::de::Visitor<'de> for Unique {
        type Value = HashMap<Id, u64>;
        fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
            f.write_str("unique sequence map")
        }
        fn visit_map<A: serde::de::MapAccess<'de>>(
            self,
            mut map: A,
        ) -> Result<Self::Value, A::Error> {
            let mut out = HashMap::new();
            while let Some((key, value)) = map.next_entry::<Id, u64>()? {
                if out.insert(key, value).is_some() {
                    return Err(serde::de::Error::custom("duplicate sequence"));
                }
            }
            Ok(out)
        }
    }
    d.deserialize_map(Unique)
}

// Optional v1 lineage fields may be omitted, but explicit null is invalid.
fn supplied<'de, D: Deserializer<'de>, T: Deserialize<'de>>(d: D) -> Result<Option<T>, D::Error> {
    T::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Candidate {
    #[serde(rename = "schema_version")]
    _version: Version,
    pub ring_id: Id,
    pub snapshot_id: Id,
    pub account_ids: Vec<Id>,
    pub score: f64,
    #[serde(default, deserialize_with = "supplied")]
    pub dataset_id: Option<Id>,
    #[serde(default, deserialize_with = "supplied")]
    pub run_id: Option<Id>,
    #[serde(default, deserialize_with = "supplied")]
    pub currency: Option<stratum_core::Currency>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    #[serde(default)]
    pub trace_limit: usize,
    pub candidate: Candidate,
    #[serde(deserialize_with = "stratum_core::utc")]
    pub observed_at: Instant,
    pub depth: usize,
    pub gap_seconds: i64,
    pub horizon_seconds: i64,
    pub max_paths: usize,
    pub overlap_bps: u16,
    #[serde(default)]
    pub width: Option<NonZeroUsize>,
    #[serde(default = "one")]
    pub keep: NonZeroUsize,
}
fn one() -> NonZeroUsize {
    NonZeroUsize::MIN
}

impl Handle {
    pub fn load(batch: &str, manifest: &str) -> Result<Self, Failure> {
        let mut m: Manifest = serde_json::from_str(manifest).map_err(|_| Failure::Manifest)?;
        let mut rows = stratum_data::transactions(batch.as_bytes()).map_err(|_| Failure::Batch)?;
        if rows.iter().any(|r| r.dataset_id != m.dataset_id) {
            return Err(Failure::Ledger);
        }
        let history = m
            .history
            .map(|h| h.apply(m.snapshot.as_of, &mut rows, &mut m.source_sequence))
            .transpose()?;
        let accounts = m.graph.account_ids.iter().cloned().collect::<BTreeSet<_>>();
        let ledger = Ledger::build(
            m.dataset_id,
            m.snapshot,
            m.graph,
            rows,
            m.source_sequence.clone(),
        )
        .map_err(|_| Failure::Ledger)?;
        // Hash normalized records in ledger order, including source sequence and isolated accounts.
        let mut hash = sha2::Sha256::new();
        use sha2::Digest;
        for account in &accounts {
            hash.update(serde_json::to_vec(&("account", account.as_str())).unwrap());
        }
        for e in ledger.events() {
            let row = (
                "event",
                e.transaction_id.as_str(),
                e.source_account_id.as_str(),
                e.destination_account_id.as_str(),
                e.amount_minor.minor(),
                e.currency.as_str(),
                e.timestamp.to_rfc3339(),
                e.channel.as_ref().map(Id::as_str),
                m.source_sequence.get(&e.transaction_id),
            );
            hash.update(serde_json::to_vec(&row).unwrap());
        }
        Ok(Self {
            runs: Default::default(),
            history,
            ledger,
            accounts,
            content_hash: format!("{:x}", hash.finalize()),
        })
    }
}
