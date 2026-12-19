use crate::{Failure, Handle};
use serde::{Deserialize, Deserializer};
use std::collections::{BTreeSet, HashMap};
use std::num::NonZeroUsize;
use stratum_core::{Graph, Id, Instant, Snapshot, Version};
use stratum_graph::Ledger;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    dataset_id: Id,
    graph: Graph,
    snapshot: Snapshot,
    #[serde(default, deserialize_with = "sequence")]
    source_sequence: HashMap<Id, u64>,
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Candidate {
    #[serde(rename = "schema_version")]
    _version: Version,
    pub ring_id: Id,
    pub snapshot_id: Id,
    pub account_ids: Vec<Id>,
    pub score: f64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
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
        let m: Manifest = serde_json::from_str(manifest).map_err(|_| Failure::Manifest)?;
        let rows = stratum_data::transactions(batch.as_bytes()).map_err(|_| Failure::Batch)?;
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
            ledger,
            accounts,
            content_hash: format!("{:x}", hash.finalize()),
        })
    }
}
