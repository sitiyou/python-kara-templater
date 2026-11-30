//! Match source identity and authored metadata before shaping a track.
use serde::Deserialize;
use std::{collections::HashSet, slice};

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
/// # Safety
/// ptr spans len UTF-8 JSON bytes and out is writable. Return matching input indices in order.
#[no_mangle]
pub unsafe extern "C" fn kara_select_sources(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    type Metadata = (String, String, String, String, Option<String>);
    #[derive(Deserialize)]
    struct Request {
        select: Selector,
        sources: Vec<Metadata>,
    }
    let result = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .map(|request| {
            request
                .sources
                .iter()
                .enumerate()
                .filter_map(|(i, (id, style, actor, effect, chapter))| {
                    request
                        .select
                        .matches(id, style, actor, effect, chapter.as_deref())
                        .then_some(i)
                })
                .collect::<Vec<_>>()
        });
    crate::ass::response(result, &mut *out)
}
