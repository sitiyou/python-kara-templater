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
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Selector {
    id: Option<Choices>,
    style: Option<Choices>,
    actor: Option<Choices>,
    effect: Option<Choices>,
    chapter: Option<Choices>,
    #[serde(default)]
    midi_channels: HashSet<MidiChannel>,
    #[serde(default)]
    exclude_midi_channels: HashSet<MidiChannel>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Deserialize)]
#[serde(try_from = "u8")]
pub(crate) struct MidiChannel(u8);

impl TryFrom<u8> for MidiChannel {
    type Error = &'static str;

    fn try_from(channel: u8) -> Result<Self, Self::Error> {
        (channel < 16)
            .then_some(Self(channel))
            .ok_or("MIDI channel must be between 0 and 15")
    }
}

pub(crate) struct Metadata<'a> {
    pub id: &'a str,
    pub style: &'a str,
    pub actor: &'a str,
    pub effect: &'a str,
    pub chapter: Option<&'a str>,
    pub midi_channel: Option<MidiChannel>,
}

impl Selector {
    pub(crate) fn matches(&self, source: Metadata<'_>) -> bool {
        let channel_matches = self.midi_channels.is_empty()
            || source
                .midi_channel
                .is_some_and(|channel| self.midi_channels.contains(&channel));
        let excluded = source
            .midi_channel
            .is_some_and(|channel| self.exclude_midi_channels.contains(&channel));
        channel_matches
            && !excluded
            && [
                (&self.id, Some(source.id)),
                (&self.style, Some(source.style)),
                (&self.actor, Some(source.actor)),
                (&self.effect, Some(source.effect)),
                (&self.chapter, source.chapter),
            ]
            .into_iter()
            .all(|(filter, value)| {
                filter
                    .as_ref()
                    .is_none_or(|f| value.is_some_and(|v| f.contains(v)))
            })
    }
}
