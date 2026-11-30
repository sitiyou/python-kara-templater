//! Full-precision body units and independent reading strings supplied by a template.
use super::{measure, EventLayout, Font, Projected, Request};
use crate::lyrics;
use serde::Deserialize;
use serde_json::json;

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
    text: String,
    units: Vec<Unit>,
    #[serde(default)]
    cues: Vec<Cue>,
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
struct Segment {
    time: [f64; 2],
    reading: Option<String>,
    #[serde(default)]
    mode: Mode,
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
    fn name(self) -> &'static str {
        match self {
            Self::Join => "join",
            Self::Break => "break",
            Self::Spill => "spill",
        }
    }
}
#[derive(Deserialize)]
struct Cue {
    id: String,
    preset: String,
    #[serde(default)]
    offset: usize,
    placement: Option<String>,
}

impl Line {
    pub(crate) fn layout(
        self,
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
            ..Default::default()
        };
        let mut labels = Vec::new();
        let mut repeat = Vec::new();
        let mut index = 0;
        let mut cursor = 0;
        for unit in self.units {
            let [first, stop] = unit.range;
            if cursor != first || first > stop || stop > size {
                return Err("structured lyric units must partition the body in code points".into());
            }
            cursor = stop;
            let mut spans = Vec::new();
            let mut readings = Vec::new();
            for segment in unit.segments {
                let [start, end] = segment.time;
                if start < 0. || end < start {
                    return Err("invalid structured lyric timing".into());
                }
                let ruby = segment
                    .reading
                    .as_ref()
                    .map(|r| (0, r.chars().count(), segment.mode.name()));
                spans.push(((index, first, stop, start, end), ruby));
                readings.push(segment.reading);
                index += 1;
            }
            projection.units.push((first, stop, spans));
            labels.push(readings);
            repeat.push(unit.repeat);
        }
        if cursor != size {
            return Err("structured lyric units must cover the body".into());
        }
        let mut cues = Vec::new();
        for cue in self.cues {
            let placement = cue.placement.as_deref().unwrap_or("inline");
            if cue.id.is_empty()
                || cue.preset.is_empty()
                || cue.offset > size
                || !matches!(placement, "inline" | "independent")
                || [&cue.id, &cue.preset]
                    .iter()
                    .any(|v| v.contains(['{', '}', '\\', '\r', '\n']))
            {
                return Err("invalid structured lyric cue".into());
            }
            cues.push(json!([cue.id, cue.preset, cue.offset, placement]));
            projection.cues.push(cue.offset);
        }
        measure(
            request,
            fonts,
            reading_fonts,
            Projected {
                body_text: self.text,
                readings: labels,
                projection,
                repeat,
                cues: json!(cues),
            },
        )
    }
}
