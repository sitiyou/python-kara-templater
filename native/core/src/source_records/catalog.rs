//! Decode editable lyric sources without shaping or interpreting template code.
use super::{owner_key, GENERATED, SOURCE};
use crate::{ass, event_text};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

pub(crate) struct Owner(String);
impl Owner {
    pub(crate) fn new(name: &str) -> Self {
        Self(format!("{SOURCE}{}:", owner_key(name)))
    }
    pub(crate) fn source<'a>(&self, comment: bool, effect: &'a str) -> Option<Option<&'a str>> {
        if comment {
            effect.strip_prefix(&self.0).map(Some)
        } else {
            (!effect.starts_with(SOURCE) && !effect.starts_with(GENERATED)).then_some(None)
        }
    }
}
pub(crate) fn eligible(event: &Value, require_ink: bool) -> bool {
    event["timing"]
        .as_array()
        .is_some_and(|tags| !tags.is_empty())
        && (!require_ink
            || event["runs"].as_array().is_some_and(|runs| {
                runs.iter().any(|r| {
                    r[0].as_str()
                        .is_some_and(|s| s.chars().any(|c| !ass::whitespace(c)))
                })
            }))
}
#[derive(Default)]
pub(crate) struct Identities {
    seen: HashSet<String>,
    next: HashMap<String, usize>,
}
impl Identities {
    pub(crate) fn reserve(&mut self, id: String) {
        self.seen.insert(id);
    }
    pub(crate) fn assign(
        &mut self,
        index: usize,
        marked: Option<String>,
        digest: impl FnOnce() -> Result<String, String>,
    ) -> Result<String, String> {
        if let Some(id) = marked {
            if !self.seen.insert(id.clone()) {
                return Err(format!("record {index}: duplicate lyric source id {id}"));
            }
            return Ok(id);
        }
        let base = digest()?;
        let ordinal = self.next.entry(base.clone()).or_default();
        loop {
            let id = if *ordinal == 0 {
                base.clone()
            } else {
                format!("{base}:{ordinal}")
            };
            *ordinal += 1;
            if self.seen.insert(id.clone()) {
                return Ok(id);
            }
        }
    }
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Bound {
    pub record: usize,
    pub id: String,
    pub display: [f64; 2],
    style: String,
    actor: String,
    effect: String,
    pub text_data: Value,
}

pub(crate) fn scan(
    records: &[Value],
    owner: &str,
    soft_break: &str,
    indices: Option<&HashSet<usize>>,
    selection: Option<&super::select::Selector>,
    mut visit: impl FnMut(Bound) -> Result<(), String>,
) -> Result<HashSet<String>, String> {
    let mut identities = Identities::default();
    if owner.is_empty() {
        return Err("lyric scene owner cannot be empty".into());
    }
    let mut marked_ids = HashSet::new();
    let generated = format!("{GENERATED}{}:", owner_key(owner));
    let source = Owner::new(owner);
    let kinds: Vec<_> = records
        .iter()
        .map(|record| {
            let kind = record.get(0).and_then(Value::as_str);
            let fields = &record[2];
            if fields["effect"]
                .as_str()
                .is_some_and(|e| e.starts_with(&generated))
            {
                match kind {
                    Some("comment") if fields["text"] == super::NATIVE_PAIR => 4,
                    Some("dialogue") => 3,
                    _ => 2,
                }
            } else {
                u8::from(kind == Some("dialogue"))
            }
        })
        .collect();
    let retained = super::retained(&kinds)?;
    for (index, (record, kept)) in records.iter().zip(retained).enumerate() {
        let kind = record.get(0).and_then(Value::as_str);
        if kept == 0 || !matches!(kind, Some("dialogue" | "comment")) {
            continue;
        }
        let fields = &record[2];
        let effect = fields["effect"].as_str().unwrap_or("");
        let Some(marker) = source.source(kind == Some("comment"), effect) else {
            continue;
        };
        let generated_id = if marker.is_none() {
            Some(identities.assign(index, None, || crate::document::source_id(record))?)
        } else {
            None
        };
        let mark = marker.and_then(super::marker);
        let id = generated_id
            .as_deref()
            .or_else(|| mark.as_ref().map(|m| m.0.as_str()));
        let original_effect = mark.as_ref().map_or(effect, |m| m.1.as_str());
        let text = fields["text"].as_str().unwrap();
        let skipped = indices.is_some_and(|ids| !ids.contains(&index))
            || selection.is_some_and(|query| {
                !query.matches(
                    id.unwrap_or(""),
                    fields["style"].as_str().unwrap_or("Default"),
                    fields["actor"].as_str().unwrap_or(""),
                    original_effect,
                    None,
                )
            });
        if skipped {
            if let Some((id, _)) = mark.filter(|m| m.0.starts_with("ass:")) {
                if eligible(
                    &event_text::read(text, soft_break, index as isize, "Default", &[], true)?,
                    true,
                ) {
                    identities.reserve(id);
                }
            }
            continue;
        }
        let clock = |name: &str| {
            fields[name]
                .as_f64()
                .map(|v| v / 1000.)
                .ok_or("event timestamp exceeds supported range")
        };
        let times = [clock("start_time")?, clock("end_time")?];
        let event = event_text::read(text, soft_break, index as isize, "Default", &[], true)?;
        if !eligible(&event, true) {
            continue;
        }
        let effect = original_effect.to_owned();
        let id = match mark {
            Some((id, _)) => {
                identities.reserve(id.clone());
                id
            }
            None => generated_id
                .ok_or_else(|| format!("record {index}: damaged lyric source marker"))?,
        };
        if !marked_ids.insert(id.clone()) {
            return Err(format!("record {index}: duplicate lyric source id {id}"));
        }

        visit(Bound {
            record: index,
            id,
            display: times,
            style: fields["style"].as_str().unwrap_or("Default").into(),
            actor: fields["actor"].as_str().unwrap_or("").into(),
            effect,
            text_data: event,
        })?;
    }
    Ok(marked_ids)
}

