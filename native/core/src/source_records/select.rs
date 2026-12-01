//! Match source identity and authored metadata before shaping a track.
use serde::Deserialize;
use std::collections::HashSet;

#[derive(Deserialize)]
#[serde(untagged)]
enum Choices {
    One(String),
    Many(HashSet<String>),
}
impl Choices {
    fn contains(&self, value: &str) -> bool {
        match self {
            Self::One(choice) => choice == value,
            Self::Many(choices) => choices.contains(value),
        }
    }
}
#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Selector {
    id: Option<Choices>,
    style: Option<Choices>,
    actor: Option<Choices>,
    effect: Option<Choices>,
    chapter: Option<Choices>,
}
impl Selector {
    pub(crate) fn matches(
        &self,
        id: &str,
        style: &str,
        actor: &str,
        effect: &str,
        chapter: Option<&str>,
    ) -> bool {
        [
            (&self.id, Some(id)),
            (&self.style, Some(style)),
            (&self.actor, Some(actor)),
            (&self.effect, Some(effect)),
            (&self.chapter, chapter),
        ]
        .into_iter()
        .all(|(filter, value)| {
            filter
                .as_ref()
                .is_none_or(|f| value.is_some_and(|v| f.contains(v)))
        })
    }
}
