//! Full-precision body units and independent reading strings supplied by a template.
use super::{measure, EventLayout, Font, Projected, Request};
use crate::lyrics;
use crate::source_records::select::{Metadata, MidiChannel};
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
pub(crate) struct Song {
    pub width: u32,
    pub bpm: Option<f64>,
    pub height: u32,
    pub lines: Vec<Line>,
}
fn default_style() -> String {
    "Default".into()
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Line {
    #[serde(default = "default_style")]
    pub style: String,
    #[serde(default)]
    pub actor: String,
    #[serde(default)]
    pub effect: String,
    pub id: String,
    pub display: [f64; 2],
    pub chapter: Option<String>,
    midi_channel: Option<MidiChannel>,
    text: String,
    units: Vec<Unit>,
}
#[derive(Deserialize)]
struct Unit {
    range: [usize; 2],
    #[serde(default)]
    repeat: bool,
    #[serde(default)]
    segments: Vec<Segment>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Segment {
    time: [f64; 2],
    reading: Option<String>,
    #[serde(default)]
    mode: Mode,
    color_channel: Option<u8>,
    #[serde(rename = "midiChannel")]
    _midi_channel: Option<MidiChannel>,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode {
    #[default]
    Join,
    Break,
    Spill,
}
impl Mode {
    fn name(&self) -> &'static str {
        match self {
            Self::Join => "join",
            Self::Break => "break",
            Self::Spill => "spill",
        }
    }
}
impl Line {
    #[cfg(not(target_arch = "wasm32"))]
    pub(crate) fn append_font_text(&self, text: &mut String) {
        text.push_str(&self.text);
        for reading in self.units.iter().flat_map(|unit| &unit.segments)
            .filter_map(|segment| segment.reading.as_deref()) {
            text.push_str(reading);
        }
    }

    pub(crate) fn metadata(&self) -> Metadata<'_> {
        Metadata {
            id: &self.id,
            style: &self.style,
            actor: &self.actor,
            effect: &self.effect,
            chapter: self.chapter.as_deref(),
            midi_channel: self.midi_channel,
        }
    }

    pub(crate) fn layout(
        &self,
        options: &Request,
        fonts: &[&Font],
        reading_fonts: &[&Font],
    ) -> Result<EventLayout, String> {
        let mut request = options.clone();
        [request.start, request.end] = self.display;
        let size = self.text.chars().count();
        let mut projection = lyrics::Body {
            size,
            slices: vec![[0, size, 0, size]],
            units: Vec::new(),
        };
        let mut labels = Vec::new();
        let mut repeat = Vec::new();
        let mut color_channels = BTreeMap::new();
        let mut index = 0;
        let mut cursor = 0;
        for unit in &self.units {
            let [first, stop] = unit.range;
            if cursor != first || first > stop || stop > size {
                return Err("structured lyric units must partition the body in code points".into());
            }
            cursor = stop;
            let mut spans = Vec::new();
            let mut readings = Vec::new();
            for segment in &unit.segments {
                let [start, end] = segment.time;
                if start < 0. || end < start {
                    return Err("invalid structured lyric timing".into());
                }
                let ruby = segment
                    .reading
                    .as_ref()
                    .map(|r| (0, r.chars().count(), segment.mode.name()));
                spans.push(((index, first, stop, start, end), ruby));
                if let Some(channel) = segment.color_channel {
                    color_channels.insert(index, channel);
                }
                readings.push(segment.reading.clone());
                index += 1;
            }
            projection.units.push((first, stop, spans));
            labels.push(readings);
            repeat.push(unit.repeat);
        }
        if cursor != size {
            return Err("structured lyric units must cover the body".into());
        }
        measure(
            request,
            fonts,
            reading_fonts,
            Projected {
                body_text: self.text.clone(),
                readings: labels,
                projection,
                repeat,
                color_channels,
            },
        )
    }
}
