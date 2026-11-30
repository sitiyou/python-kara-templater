//! Place generated rows under the active Events format and count half-open event lifetimes.
use super::EVENT;
use crate::ass::whitespace;
use num_bigint::BigInt;
use serde::Deserialize;
use serde_json::{json, Value};
use std::cmp::Ordering;

pub(super) fn insert(raw: &[Option<String>]) -> Result<Value, String> {
    let section = raw.iter().position(|s| {
        s.as_deref()
            .is_some_and(|s| s.trim_matches(whitespace).eq_ignore_ascii_case("[events]"))
    });
    let mut end = section.map_or(raw.len(), |i| i + 1);
    let mut fields = Vec::new();
    for row in &raw[end..] {
        if let Some(s) = row {
            let s = s.trim_matches(whitespace);
            if s.starts_with('[') && s.ends_with(']') {
                break;
            }
            if let Some((name, text)) = s.split_once(':') {
                if name.eq_ignore_ascii_case("format") {
                    fields = text
                        .split(',')
                        .map(|v| v.trim_matches(whitespace))
                        .collect();
                }
            }
        }
        end += 1;
    }
    let header = if fields.is_empty() {
        section.map_or(raw.len(), |i| i + 1)
    } else if !fields.iter().any(|v| v.eq_ignore_ascii_case("effect")) {
        end
    } else {
        if !fields.last().unwrap().eq_ignore_ascii_case("text") {
            return Err("event Text must be the final field".into());
        }
        return Ok(json!({"section":section,"format":null,"end":end,"columns":fields}));
    };
    Ok(
        json!({"section":section,"format":header,"end":end,"columns":EVENT.iter().map(|&(k,_)|k).collect::<Vec<_>>() }),
    )
}

#[derive(Deserialize)]
#[serde(untagged)]
pub(super) enum Clock {
    Int(i64),
    UInt(u64),
    Float(f64),
    Big(String),
}
struct Moment(BigInt, Option<f64>);
impl Clock {
    fn moment(self) -> Result<Moment, String> {
        let integer = match self {
            Self::Int(i) => i.into(),
            Self::UInt(i) => i.into(),
            Self::Big(s) => s.parse().map_err(|_| "invalid event clock")?,
            Self::Float(f) if f.fract() != 0. => {
                return Ok(Moment((f.floor() as i64).into(), Some(f)))
            }
            Self::Float(f) => {
                // Exact binary integer, including doubles whose spacing exceeds a millisecond.
                if f.abs() < (1_u64 << 53) as f64 {
                    (f as i64).into()
                } else {
                    format!("{f:.0}")
                        .parse()
                        .map_err(|_| "invalid event clock")?
                }
            }
        };
        Ok(Moment(integer, None))
    }
}
impl Moment {
    fn compare(&self, other: &Self) -> Ordering {
        self.0
            .cmp(&other.0)
            .then_with(|| self.1.partial_cmp(&other.1).unwrap())
    }
}
pub(super) fn peak(intervals: Vec<[Clock; 2]>) -> Result<usize, String> {
    let mut edges = Vec::with_capacity(intervals.len().saturating_mul(2));
    for [a, b] in intervals {
        let (a, b) = (a.moment()?, b.moment()?);
        if a.compare(&b).is_lt() {
            edges.extend([(a, true), (b, false)]);
        }
    }
    edges.sort_unstable_by(|(a, enter), (b, other)| a.compare(b).then(enter.cmp(other)));
    let (mut active, mut peak) = (0usize, 0);
    for (_, enter) in edges {
        if enter {
            active += 1;
            peak = peak.max(active);
        } else {
            active -= 1;
        }
    }
    Ok(peak)
}
