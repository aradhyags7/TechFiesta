//! Closed v1 ledger records. Dataset membership is checked by the graph.
use serde::{de::Error, Deserialize, Deserializer};

pub type Instant = chrono::DateTime<chrono::Utc>;
pub use chrono::TimeDelta;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
pub enum Version {
    #[serde(rename = "1.0.0")]
    V1,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord, Deserialize)]
#[serde(try_from = "String")]
pub struct Id(String);

impl TryFrom<String> for Id {
    type Error = &'static str;
    fn try_from(value: String) -> Result<Self, Self::Error> {
        if value.is_empty() {
            Err("empty identifier")
        } else {
            Ok(Self(value))
        }
    }
}

impl std::borrow::Borrow<str> for Id {
    fn borrow(&self) -> &str {
        &self.0
    }
}
impl Id {
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Hash, Deserialize)]
#[serde(try_from = "String")]
pub struct Currency(String);

impl TryFrom<String> for Currency {
    type Error = &'static str;
    fn try_from(value: String) -> Result<Self, Self::Error> {
        if value.len() == 3 && value.bytes().all(|c| c.is_ascii_uppercase()) {
            Ok(Self(value))
        } else {
            Err("expected three uppercase ASCII currency letters")
        }
    }
}
impl Currency {
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

#[derive(Debug, Copy, Clone, PartialEq, Eq, Deserialize)]
#[serde(try_from = "u64")]
pub struct Amount(u64);

impl TryFrom<u64> for Amount {
    type Error = &'static str;
    fn try_from(value: u64) -> Result<Self, Self::Error> {
        match value {
            1..=9_007_199_254_740_991 => Ok(Self(value)),
            _ => Err("outside positive v1 minor-unit range"),
        }
    }
}
impl Amount {
    pub fn minor(self) -> u64 {
        self.0
    }
}

pub fn utc<'de, D: Deserializer<'de>>(d: D) -> Result<Instant, D::Error> {
    let s = String::deserialize(d)?;
    // Chrono truncates finer fractions. Reject them to preserve causal order.
    if !s.ends_with('Z')
        || !matches!(s.as_bytes().get(10), Some(b'T' | b't'))
        || s.split_once('.').is_some_and(|(_, tail)| tail.len() > 10)
    {
        return Err(D::Error::custom(
            "expected UTC Z timestamp with at most 9 fractional digits",
        ));
    }
    chrono::DateTime::parse_from_rfc3339(&s)
        .map(|t| t.to_utc())
        .map_err(D::Error::custom)
}

fn channel<'de, D: Deserializer<'de>>(d: D) -> Result<Option<Id>, D::Error> {
    Id::deserialize(d).map(Some)
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Transaction {
    pub schema_version: Version,
    pub transaction_id: Id,
    pub dataset_id: Id,
    pub source_account_id: Id,
    pub destination_account_id: Id,
    pub amount_minor: Amount,
    pub currency: Currency,
    #[serde(deserialize_with = "utc")]
    pub timestamp: Instant,
    #[serde(default, deserialize_with = "channel")]
    pub channel: Option<Id>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Graph {
    pub schema_version: Version,
    pub graph_id: Id,
    pub account_ids: Vec<Id>,
    pub transaction_ids: Vec<Id>,
    #[serde(deserialize_with = "utc")]
    pub as_of: Instant,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    pub schema_version: Version,
    pub snapshot_id: Id,
    pub graph_id: Id,
    #[serde(deserialize_with = "utc")]
    pub as_of: Instant,
}

/// The worker resolves ring membership. A ledger validates snapshot and seeds.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub schema_version: Version,
    pub run_id: Id,
    pub snapshot_id: Id,
    pub ring_id: Id,
    #[serde(deserialize_with = "seeds")]
    pub seed_transaction_ids: Vec<Id>,
    pub max_states: std::num::NonZeroU64,
}

fn seeds<'de, D: Deserializer<'de>>(d: D) -> Result<Vec<Id>, D::Error> {
    let ids = Vec::<Id>::deserialize(d)?;
    let mut seen = std::collections::HashSet::new();
    if ids.is_empty() || !ids.iter().all(|id| seen.insert(id)) {
        return Err(D::Error::custom("expected nonempty unique seed IDs"));
    }
    Ok(ids)
}
