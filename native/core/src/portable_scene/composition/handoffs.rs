//! Prepare lyric placement and coordinate neighbouring tracks before drawing.
use super::{
    track::{
        measurement::LineMetrics,
        selection::{Query, SpanMetrics},
    },
    Error, Font, Input, LayoutRole, Scene,
};
use crate::affine::Pose;
use crate::portable_scene::{groups::LayoutFrame, layers::Animation};
use crate::{
    row_layout::source::{RowMorph, TrackLayout},
    tracks::{self, PlacedLine},
};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LineLocation {
    track_path: Vec<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    track: Option<String>,
    line: String,
}

#[derive(Serialize)]
pub(super) struct Conflict {
    previous: LineLocation,
    next: LineLocation,
    window: [f64; 2],
}

impl std::fmt::Display for Conflict {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "mandatory lyrics overlap across tracks: {:?} at {} and {:?} at {} from {:.3} to {:.3}s",
            self.previous.line,
            self.previous.track.as_deref().map_or_else(
                || format!("{:?}", self.previous.track_path),
                |id| format!("{id:?}"),
            ),
            self.next.line,
            self.next.track.as_deref().map_or_else(
                || format!("{:?}", self.next.track_path),
                |id| format!("{id:?}"),
            ),
            self.window[0],
            self.window[1],
        )
    }
}

pub(super) fn prepare(scene: &mut Scene<Input>, fonts: &[&Font]) -> Result<Vec<Conflict>, Error> {
    let mut schedule = Schedule {
        fonts,
        paths: &scene.paths,
        sources: &scene.lyric_sources,
        canvas: [scene.width, scene.height],
        animations: &scene.definitions.animations,
        track_ids: BTreeSet::new(),
    };
    schedule.prepare_entries(&mut scene.draws, LayoutFrame::default())?;
    let mut tracks = Vec::new();
    collect_placements(&mut scene.draws, &mut Vec::new(), &mut tracks);
    if tracks.len() < 2 {
        return Ok(Vec::new());
    }
    Ok(coordinate(&mut tracks))
}

struct Schedule<'a> {
    fonts: &'a [&'a Font<'a>],
    paths: &'a BTreeMap<String, Vec<crate::path::Contour>>,
    sources: &'a [crate::row_layout::source::Source],
    canvas: [u32; 2],
    animations: &'a [Animation],
    track_ids: BTreeSet<String>,
}

impl Schedule<'_> {
    fn prepare_entries(
        &mut self,
        entries: &mut Vec<Input>,
        frame: LayoutFrame,
    ) -> Result<(), Error> {
        *entries = std::mem::take(entries)
            .into_iter()
            .map(|entry| -> Result<_, Error> {
                match entry {
                    Input::Track(layer) => {
                        if let Some(id) = &layer.id {
                            if id.trim().is_empty() {
                                return Err("track ID must be a nonblank string".into());
                            }
                            if !self.track_ids.insert(id.clone()) {
                                return Err(Error::Message(format!("duplicate track ID: {id:?}")));
                            }
                        }
                        let mut track = layer.prepare(self.fonts, self.paths, self.sources)?;
                        if [track.plan.width, track.plan.height] != self.canvas {
                            return Err("track and scene canvas dimensions differ".into());
                        }
                        if frame.anchored && track.layout_role == LayoutRole::Vocal {
                            return Err("a glyph-anchored group can contain lyric tracks with layoutRole \"overlay\"".into());
                        }
                        track.frame = frame;
                        Ok(Input::Prepared(Box::new(track)))
                    }
                    Input::Group(mut group) if contains_tracks(&group.draws) => {
                        let frame = group.layout_frame(frame, self.animations)?;
                        self.prepare_entries(&mut group.draws, frame)?;
                        Ok(Input::Group(group))
                    }
                    other => Ok(other),
                }
            })
            .collect::<Result<_, _>>()?;
        Ok(())
    }
}

fn contains_tracks(entries: &[Input]) -> bool {
    entries.iter().any(|entry| match entry {
        Input::Track(_) => true,
        Input::Group(group) => contains_tracks(&group.draws),
        _ => false,
    })
}

struct TrackPlacement<'a> {
    path: Vec<usize>,
    id: Option<&'a str>,
    pose: Pose,
    visible: [f64; 2],
    layout: &'a mut TrackLayout,
}

fn collect_placements<'a>(
    entries: &'a mut [Input],
    path: &mut Vec<usize>,
    tracks: &mut Vec<TrackPlacement<'a>>,
) {
    for (index, entry) in entries.iter_mut().enumerate() {
        path.push(index);
        match entry {
            Input::Prepared(track) if track.layout_role == LayoutRole::Vocal => {
                if let Some(pose) = track.frame.pose {
                    tracks.push(TrackPlacement {
                        path: path.clone(),
                        id: track.id.as_deref(),
                        pose,
                        visible: track.frame.visible,
                        layout: &mut track.plan,
                    });
                }
            }
            Input::Group(group) => collect_placements(&mut group.draws, path, tracks),
            _ => {}
        }
        path.pop();
    }
}

fn screen_corners(pose: Pose, [x, y, w, h]: [f64; 4]) -> [[f64; 2]; 4] {
    [[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(|[x, y]| {
        let (x, y) = pose.point(x, y);
        [x, y]
    })
}

fn canvas_bounds(corners: [[f64; 2]; 4], [width, height]: [f64; 2]) -> Option<[f64; 4]> {
    let [left, top, right, bottom] = corners.into_iter().fold(
        [
            f64::INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NEG_INFINITY,
        ],
        |[left, top, right, bottom], [x, y]| [left.min(x), top.min(y), right.max(x), bottom.max(y)],
    );
    let [left, top, right, bottom] = [
        left.max(0.),
        top.max(0.),
        right.min(width),
        bottom.min(height),
    ];
    (left < right && top < bottom).then_some([left, top, right - left, bottom - top])
}

fn coordinate(plans: &mut [TrackPlacement<'_>]) -> Vec<Conflict> {
    let mut entries = Vec::new();
    let mut placed = Vec::new();
    for (track, plan) in plans.iter().enumerate() {
        let canvas = [f64::from(plan.layout.width), f64::from(plan.layout.height)];
        let [a, b, c, d, ..] = plan.pose.values();
        if a * d == b * c {
            continue;
        }
        let axis_aligned = b == 0. && c == 0. || a == 0. && d == 0.;
        for (i, l) in plan.layout.lines.iter().enumerate() {
            let [x, y, w, h] = l.layout.bounds;
            let corners = screen_corners(plan.pose, [x + l.position[0], y + l.position[1], w, h]);
            let Some(bounds) = canvas_bounds(corners, canvas) else {
                continue;
            };
            let line = PlacedLine::new(l.occupancy, track, bounds, plan.layout.lane_gap, l.display);
            if let Some(line) = line.within(plan.visible) {
                entries.push((track, i));
                placed.push(if axis_aligned {
                    line
                } else {
                    line.with_corners(corners)
                });
            }
        }
    }
    let mut conflicts = Vec::new();
    let mut changed = std::collections::BTreeSet::new();
    for h in tracks::resolve(&placed, tracks::Scope::BetweenTracks) {
        let (a, i) = entries[h.previous];
        let (b, j) = entries[h.next];
        if h.conflict {
            let location = |track: usize, line: usize| {
                let plan = &plans[track];
                LineLocation {
                    track_path: plan.path.clone(),
                    track: plan.id.map(str::to_owned),
                    line: plan.layout.lines[line].id.clone(),
                }
            };
            conflicts.push(Conflict {
                previous: location(a, i),
                next: location(b, j),
                window: h.times,
            });
        } else {
            for (track, row, side, t) in [(a, i, 1, h.times[0]), (b, j, 0, h.times[1])] {
                let plan = &mut plans[track];
                let clock = &mut plan.layout.lines[row].display[side];
                let visible_edge = if side == 0 {
                    clock.max(plan.visible[0])
                } else {
                    clock.min(plan.visible[1])
                };
                if visible_edge != t {
                    *clock = t;
                    changed.insert((track, row));
                }
            }
        }
    }
    for (track, i) in changed {
        let plan = &mut plans[track].layout;
        let l = &mut plan.lines[i];
        l.cue_plan.preview_from(l.display[0]);
        l.transitions = l.schedule.playback(
            &l.layout,
            [&plan.style, &plan.ruby_style],
            plan.height,
            l.occupancy.singing,
            l.display,
            l.row.unwrap_or(0),
        );
    }
    conflicts
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct TrackReport<'a> {
    path: Vec<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    id: Option<&'a str>,
    transform: Option<[f64; 6]>,
    visible: [Option<f64>; 2],
    width: u32,
    height: u32,
    body_size_hint: Option<f64>,
    lines: Vec<LineMetrics<'a>>,
    #[serde(skip_serializing_if = "<[RowMorph]>::is_empty")]
    morphs: &'a [RowMorph],
}

fn collect_tracks<'a>(
    entries: &'a [Input],
    parent: &mut Vec<usize>,
    tracks: &mut Vec<TrackReport<'a>>,
    syllables: bool,
) {
    for (index, entry) in entries.iter().enumerate() {
        parent.push(index);
        match entry {
            Input::Prepared(track) => tracks.push(TrackReport {
                path: parent.clone(),
                id: track.id.as_deref(),
                transform: track.frame.pose.map(Pose::values),
                visible: track.frame.visible.map(|t| t.is_finite().then_some(t)),
                width: track.plan.width,
                height: track.plan.height,
                body_size_hint: track.plan.body_size_hint(),
                lines: track
                    .plan
                    .lines
                    .iter()
                    .map(|line| LineMetrics::new(line, track.id.as_deref(), syllables))
                    .collect(),
                morphs: &track.plan.morphs,
            }),
            Input::Group(group) => collect_tracks(&group.draws, parent, tracks, syllables),
            _ => {}
        }
        parent.pop();
    }
}

#[derive(serde::Deserialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
enum Request {
    Layout {
        #[serde(default)]
        syllables: bool,
    },
    Bindings {
        queries: Vec<(Vec<usize>, Query)>,
    },
    Measure {
        track: TrackSelection,
        spans: BTreeMap<String, Query>,
    },
}

#[derive(serde::Deserialize)]
#[serde(untagged)]
enum TrackSelection {
    Id(String),
    Path(Vec<usize>),
}

#[derive(Serialize)]
struct LayoutReport<'a> {
    tracks: Vec<TrackReport<'a>>,
    conflicts: Vec<Conflict>,
}

#[derive(Serialize)]
struct BindingReport<'a> {
    conflicts: Vec<Conflict>,
    selections: Vec<Vec<SpanMetrics<'a>>>,
}

#[derive(Serialize)]
struct SelectionReport<'a> {
    conflicts: Vec<Conflict>,
    measurements: BTreeMap<String, SpanMetrics<'a>>,
}

fn track_at_path<'a>(entries: &'a [Input], path: &[usize]) -> Option<&'a super::track::Prepared> {
    let (first, rest) = path.split_first()?;
    match entries.get(*first)? {
        Input::Prepared(track) if rest.is_empty() => Some(track),
        Input::Group(group) => track_at_path(&group.draws, rest),
        _ => None,
    }
}

fn track_with_id<'a>(entries: &'a [Input], id: &str) -> Option<&'a super::track::Prepared> {
    entries.iter().find_map(|entry| match entry {
        Input::Prepared(track) if track.id.as_deref() == Some(id) => Some(track.as_ref()),
        Input::Group(group) => track_with_id(&group.draws, id),
        _ => None,
    })
}

/// # Safety
/// The scene and optional request pointers span the declared number of bytes.
/// Faces contains count live bound handles. Out is writable. Release the
/// status-prefixed JSON response with kara_free_bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_layout_scene(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    faces: *const &Font,
    count: usize,
    request_ptr: *const u8,
    request_len: usize,
) -> *mut u8 {
    let caller_fonts = if count == 0 {
        &[][..]
    } else {
        unsafe { std::slice::from_raw_parts(faces, count) }
    };
    let result = super::super::with_scene_fonts(
        unsafe { std::slice::from_raw_parts(ptr, len) },
        caller_fonts,
        |mut parsed, fonts| {
            let conflicts = prepare(&mut parsed.source, fonts)?;
            let mut reply = vec![0];
            let request = if request_len == 0 {
                Request::Layout { syllables: false }
            } else {
                let input = unsafe { std::slice::from_raw_parts(request_ptr, request_len) };
                serde_json::from_slice(input)
                    .map_err(|error| Error::Message(error.to_string()))?
            };
            let entries = &parsed.source.draws;
            match request {
                Request::Layout { syllables } => {
                    let mut tracks = Vec::new();
                    collect_tracks(entries, &mut Vec::new(), &mut tracks, syllables);
                    serde_json::to_writer(&mut reply, &LayoutReport { tracks, conflicts })
                }
                Request::Bindings { queries } => {
                    let selections = queries
                        .into_iter()
                        .map(|(path, query)| {
                            let track = track_at_path(entries, &path)
                                .ok_or("binding path must identify a track")?;
                            query.measure_all(track).map_err(|err| match err {
                                Error::Message(msg) => Error::Message(format!("track {path:?}: {msg}")),
                                other => other,
                            })
                        })
                        .collect::<Result<_, Error>>()?;
                    serde_json::to_writer(&mut reply, &BindingReport { conflicts, selections })
                }
                Request::Measure { track, spans } => {
                    let track = match track {
                        TrackSelection::Id(id) => track_with_id(entries, &id)
                            .ok_or_else(|| Error::Message(format!("unknown track ID: {id:?}")))?,
                        TrackSelection::Path(path) => track_at_path(entries, &path)
                            .ok_or("selection path must identify a track")?,
                    };
                    let measurements = spans
                        .into_iter()
                        .map(|(name, selection)| Ok((name, selection.measure(track)?)))
                        .collect::<Result<_, Error>>()?;
                    serde_json::to_writer(
                        &mut reply,
                        &SelectionReport {
                            conflicts,
                            measurements,
                        },
                    )
                }
            }
            .map_err(|error| Error::Message(error.to_string()))?;
            Ok(reply)
        },
    );
    super::super::response(result, unsafe { &mut *out })
}
