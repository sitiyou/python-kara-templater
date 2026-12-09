//! Public measurements derived from fitted lines without lowering their draws.
use super::TrackLine;
use crate::{
    cues::source::{CountIn, Cue},
    ruby_layout::source::PlacedCell,
    text_bounds::{ranges, union},
};
use serde::Serialize;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(in crate::portable_scene) struct LineMetrics<'a> {
    id: &'a str,
    track: Option<&'a str>,
    chapter: Option<&'a str>,
    row: Option<usize>,
    origin: [f64; 2],
    bounds: [f64; 4],
    em_size: f64,
    source_timing: [f64; 2],
    source_record: usize,
    timing: [f64; 2],
    display: [f64; 2],
    count_ins: &'a [CountIn],
    #[serde(skip_serializing_if = "<[Cue]>::is_empty")]
    cues: &'a [Cue],
    #[serde(skip_serializing_if = "Vec::is_empty")]
    syllables: Vec<Syllable>,
}

impl<'a> LineMetrics<'a> {
    pub fn new(line: &'a TrackLine, track: Option<&'a str>, include_syllables: bool) -> Self {
        Self {
            id: &line.id,
            track,
            chapter: line.chapter.as_deref(),
            row: line.row,
            origin: line.position,
            bounds: offset(line.layout.bounds, line.position),
            em_size: line.layout.em,
            source_timing: line.source,
            source_record: line.record,
            timing: line.timing,
            display: line.display,
            count_ins: &line.cue_plan.clocks,
            cues: &line.cue_plan.cues,
            syllables: if include_syllables {
                syllables(line)
            } else {
                Vec::new()
            },
        }
    }
}

pub(super) fn offset([x, y, w, h]: [f64; 4], [dx, dy]: [f64; 2]) -> [f64; 4] {
    [x + dx, y + dy, w, h]
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Syllable {
    index: usize,
    body_range: [usize; 2],
    bounds: [f64; 4],
    segments: Vec<[f64; 2]>,
}

fn syllables(line: &TrackLine) -> Vec<Syllable> {
    let cells = &line.layout.body.cells;
    let cell_range = |cell: &PlacedCell| [cell.start, cell.end];
    let ordered = ranges::ordered(cells, cell_range);
    line.layout
        .projection
        .units
        .iter()
        .enumerate()
        .filter_map(|(index, (first, end, segments))| {
            if first == end || segments.is_empty() {
                return None;
            }
            let body_range = [*first, *end];
            let bounds = union(
                ranges::candidates(cells, body_range, cell_range, ordered)
                    .map(|i| &cells[i])
                    .filter(|cell| cell.start < *end && *first < cell.end)
                    .map(|cell| cell.bounds),
            )?;
            Some(Syllable {
                index,
                body_range,
                bounds: offset(bounds, line.position),
                segments: segments.iter().map(|(s, _)| [s.3, s.4]).collect(),
            })
        })
        .collect()
}
