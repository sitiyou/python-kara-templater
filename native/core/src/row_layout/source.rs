//! Prepare a timed ASS track, including measured lyrics, display windows and row placement.
mod continuity;
mod fit;

use super::{Align, Anchor, Geometry, Layout, LinePlacement, Placement, Region, RowReference};
use crate::cues::source::{self as cue_source, Binding as CueBinding};
use crate::particles::lyrics::Flight;
use crate::source_records;
use crate::track_window::{self, LineWindow, TransitionFit};
use crate::transitions::preset::{MorphMatching, MorphStyle, PlaybackSet, Preset, Schedule};
use crate::{document, font::Font, ruby_layout::source, tracks};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashSet};

fn yes() -> bool {
    true
}
fn preview() -> f64 {
    5.
}
fn lane_gap() -> f64 {
    0.30
}

#[derive(Deserialize)]
#[serde(untagged)]
pub(crate) enum Source {
    Ass(String),
    Structured(source::structured::Song),
    Mixed {
        ass: String,
        bpm: Option<f64>,
        lines: Vec<source::structured::Line>,
    },
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Track {
    #[serde(skip)]
    pub(crate) zoom: bool,
    owner: Option<String>,
    layout: serde_json::Map<String, Value>,
    transitions: Option<Preset>,
    particles: Option<crate::particles::lyrics::Preset>,
    #[serde(default)]
    cues: BTreeMap<String, cue_source::Preset>,
    #[serde(default)]
    line_cues: BTreeMap<String, Vec<cue_source::Marker>>,
    bpm: Option<f64>,
    chapter_cue: Option<cue_source::ChapterCue>,
    region: Option<Region>,
    records: Option<HashSet<usize>>,
    select: Option<source_records::select::Selector>,
    rows: Option<u32>,
    #[serde(default)]
    anchor: Anchor,
    align: Option<Align>,
    row_step: Option<f64>,
    #[serde(default)]
    row_reference: RowReference,
    #[serde(default)]
    row_offsets: BTreeMap<usize, [f64; 2]>,
    #[serde(default = "yes")]
    center_unpaired_last_line: bool,
    #[serde(default)]
    line_placements: BTreeMap<String, LinePlacement>,
    row_continuity: Option<continuity::RowContinuity>,
    row_fit: Option<fit::RowFit>,
    #[serde(default = "lane_gap")]
    lane_gap: f64,
    #[serde(default = "preview")]
    preview: f64,
    tail: Option<f64>,
    #[serde(default = "yes")]
    reset_on_chapter: bool,
}
struct Event {
    id: String,
    index: usize,
    timing: [f64; 2],
    source: [f64; 2],
    measured: source::EventLayout,
    cue_plan: CueBinding,
    chapter: Option<String>,
}

struct PositionedLyric {
    event: Event,
    placement: Placement,
    position: [f64; 2],
    display: [f64; 2],
    window: LineWindow,
    schedule: Schedule,
    particles: Vec<Flight>,
    continuity_section: Option<usize>,
}
fn overlap(a: &Event, b: &Event, [first, last]: [f64; 2]) -> String {
    format!(
        "lines {} and {}: required windows overlap at {first:.3}–{last:.3}s; give one line a separate placement",
        a.id, b.id
    )
}

fn resolve_rows(
    lyrics: &mut [PositionedLyric],
    gap: f64,
    scope: tracks::Scope,
) -> Result<(), String> {
    let placed: Vec<_> = lyrics
        .iter()
        .map(|lyric| {
            let [x, y] = lyric.position;
            let [left, top, width, height] = lyric.event.measured.bounds;
            tracks::PlacedLine::new(
                lyric.window,
                0,
                [x + left, y + top, width, height],
                gap,
                lyric.display,
            )
            .with_row(lyric.placement.row)
            .with_continuity_section(lyric.continuity_section)
        })
        .collect();
    for handoff in tracks::resolve(&placed, scope) {
        let (j, i) = (handoff.previous, handoff.next);
        if handoff.conflict {
            return Err(overlap(&lyrics[j].event, &lyrics[i].event, handoff.times));
        }
        lyrics[j].display[1] = handoff.times[0];
        lyrics[i].display[0] = handoff.times[1];
    }
    Ok(())
}

impl Event {
    fn new(
        index: usize,
        id: String,
        source: [f64; 2],
        measured: source::EventLayout,
        chapter: Option<String>,
    ) -> Result<Self, String> {
        let mut timing = [f64::INFINITY, f64::NEG_INFINITY];
        for note in measured.clocks.iter().flat_map(|c| &c.timing) {
            timing[0] = timing[0].min(note[0]);
            timing[1] = timing[1].max(note[1]);
        }
        if !timing[0].is_finite() {
            return Err(format!(
                "record {index}: lyric source has no timing intervals"
            ));
        }
        if measured.body.cells.iter().any(|c| c.unit.is_none()) {
            return Err(format!(
                "record {index}: lyric unit boundary splits a shaped cluster"
            ));
        }

        Ok(Self {
            index,
            id,
            source,
            timing,
            measured,
            cue_plan: CueBinding::default(),
            chapter,
        })
    }
}
pub(crate) struct TrackLine {
    pub(crate) id: String,
    pub(crate) record: usize,
    pub(crate) chapter: Option<String>,
    pub(crate) source: [f64; 2],
    pub(crate) timing: [f64; 2],
    pub(crate) row: Option<usize>,
    pub(crate) region: [f64; 4],
    pub display: [f64; 2],
    pub position: [f64; 2],
    pub transitions: PlaybackSet,
    pub particles: Vec<crate::particles::lyrics::Flight>,
    pub(crate) occupancy: LineWindow,
    pub(crate) schedule: crate::transitions::preset::Schedule,
    pub(crate) cue_plan: CueBinding,
    pub layout: source::EventLayout,
}
impl TrackLine {
    pub(crate) fn underpaint(&self, cell: &source::PlacedCell) -> Option<f64> {
        if self.schedule.post_sweep.is_some()
            && matches!(self.schedule.phases.exit.0, "char_fade" | "spin_flip")
        {
            return self.transitions.post[cell.slot].map(|[start, _]| start);
        }
        self.transitions.releases.get(cell.slot).copied()
    }
}
#[derive(Serialize)]
pub(crate) struct RowMorph {
    pub source: String,
    pub target: String,
    pub window: [f64; 2],
}

pub(crate) struct TrackLayout {
    pub width: u32,
    pub height: u32,
    pub lines: Vec<TrackLine>,
    pub morphs: Vec<RowMorph>,
    pub morph_style: MorphStyle,
    pub morph_matching: MorphMatching,
    pub morph_transform_mismatches: bool,
    pub morph_accent: Option<u32>,
    pub morph_particle_shape: Option<crate::path::ParticleShape>,
    pub vertical: bool,
    placement: Layout,
    clearance: f64,
    pub particle_preset: Option<crate::particles::lyrics::Preset>,
    pub(crate) lane_gap: f64,
    pub studio: bool,
    pub rtl: bool,
    pub style: source::Style,
    pub ruby_style: source::Style,
}

impl TrackLayout {
    pub(crate) fn body_size_hint(&self) -> Option<f64> {
        let room = |offset: f64, extent: f64, margin: f64, canvas: u32| {
            (offset + extent - margin).min(f64::from(canvas)) - (offset + margin).max(0.)
        };
        self.lines
            .iter()
            .filter_map(|line| {
                let [x, y, w, h] = line.region;
                let lanes = line.row.map_or(1, |_| self.placement.rows);
                let across = if self.vertical && line.row.is_some() && self.placement.rows > 1 {
                    self.placement.row_margin(w)
                } else {
                    self.placement.side_margin(w)
                };
                let mut available = [
                    room(x, w, across, self.width),
                    room(y, h, self.placement.row_margin(h), self.height),
                ];
                let mut ink = [line.layout.bounds[2], line.layout.bounds[3]];
                if lanes > 1 {
                    let axis = usize::from(!self.vertical);
                    let steps = (lanes - 1) as f64;
                    if matches!(self.placement.row_reference, RowReference::Baseline)
                        && !self.vertical
                    {
                        let [_, ascent, descent, ruby] = line.layout.row_metrics;
                        ink[axis] = ink[axis].max(ascent + descent + ruby);
                    }
                    if let Some(step) = self.placement.row_step {
                        available[axis] = (available[axis] - steps * step).min(step);
                    } else {
                        available[axis] -= steps * self.clearance;
                        ink[axis] *= lanes as f64;
                    }
                }
                if ink.into_iter().chain(available).any(|size| size <= 0.) {
                    return None;
                }
                let size = line.layout.em * (available[0] / ink[0]).min(available[1] / ink[1]);
                size.is_finite().then_some(size)
            })
            .reduce(f64::min)
    }
}

impl Track {
    pub(crate) fn reserve_strokes(
        &mut self,
        secondary: f64,
        hard: f64,
        cue_clip_pad: f64,
    ) -> Result<(), &'static str> {
        for preset in self
            .cues
            .values_mut()
            .chain(self.chapter_cue.iter_mut().map(|cue| &mut cue.preset))
        {
            preset.reserve_wipe_paint(secondary, hard, cue_clip_pad);
        }
        for (key, extra) in [("secondaryWidth", secondary), ("reservedBorder", hard)] {
            if extra > 0. {
                let value = self.layout.entry(key).or_insert(json!(0.));
                *value = json!(
                    value
                        .as_f64()
                        .ok_or("invalid reserved outline width")?
                        .max(extra)
                );
            }
        }
        Ok(())
    }
    pub(crate) fn reverse_wipe(&self) -> bool {
        let enabled = |k| self.layout.get(k) == Some(&Value::Bool(true));
        self.layout
            .get("reverseWipe")
            .and_then(Value::as_bool)
            .unwrap_or((!enabled("vertical") && enabled("rightToLeft")) != enabled("reverseTiming"))
    }
    pub(crate) fn reading_wipes(&mut self, reverse: bool) {
        self.layout.insert("readingWipes".into(), json!(true));
        self.layout.insert("reverseWipe".into(), json!(reverse));
    }

    pub(crate) fn note_wipes(&mut self) {
        self.layout.insert("noteWipes".into(), json!(true));
    }
    pub(crate) fn prepare(
        mut self,
        lyric_source: &Source,
        fonts: &[&Font],
        ruby_fonts: &[&Font],
        paths: &BTreeMap<String, Vec<crate::path::Contour>>,
        wipe_tilt: Option<f64>,
        reserve: impl Fn(&str, &source::EventLayout, [f64; 2]) -> [f64; 2],
    ) -> Result<TrackLayout, String> {
        let rows = self.rows.unwrap_or(2) as usize;
        if !(1..=8).contains(&rows)
            || self.row_step.is_some_and(|v| v <= 0.)
            || self.lane_gap < 0.
            || self.preview < 0.
            || self.tail.is_some_and(|v| v < 0.)
        {
            return Err("invalid track rows, gap or padding".into());
        }
        let (morph, morph_style, morph_matching, morph_transform_mismatches, morph_accent) =
            self.transitions.as_ref().map_or(
                (None, MorphStyle::Path, MorphMatching::Order, false, None),
                |p| {
                    (
                        p.morph,
                        p.morph_style,
                        p.morph_matching,
                        p.morph_transform_mismatches,
                        p.morph_accent,
                    )
                },
            );
        let morph_particle_shape = self
            .transitions
            .as_ref()
            .and_then(|p| p.morph_particle_shape.clone());
        if morph.is_some_and(|d| d <= 0.) {
            return Err("morph duration must be positive".into());
        }
        if morph.is_none() && morph_style == MorphStyle::Stipple {
            return Err("morphStyle requires a morph duration".into());
        }
        if morph.is_none() && morph_matching == MorphMatching::Shape {
            return Err("morphMatching requires a morph duration".into());
        }
        if morph.is_none() && morph_accent.is_some() {
            return Err("morphAccent requires a morph duration".into());
        }
        if morph_style == MorphStyle::Stipple && morph_matching != MorphMatching::Order {
            return Err("morphMatching requires path morph style".into());
        }
        if morph_accent.is_some() && morph_style != MorphStyle::Stipple {
            return Err("morphAccent requires stipple morph style".into());
        }
        if morph_particle_shape.is_some() && morph_style != MorphStyle::Stipple {
            return Err("morphParticleShape requires stipple morph style".into());
        }
        if morph_transform_mismatches && morph_matching != MorphMatching::Shape {
            return Err("morphTransformMismatches requires shape matching".into());
        }
        let bpm = self.bpm.or(match lyric_source {
            Source::Mixed { bpm, .. } => *bpm,
            Source::Structured(song) => song.bpm,
            Source::Ass(_) => None,
        });
        if bpm.is_some_and(|b| b <= 0.) {
            return Err("cue BPM must be positive".into());
        }
        let (w, h, doc) = match lyric_source {
            Source::Ass(ass) | Source::Mixed { ass, .. } => {
                let doc = document::read(ass)?;
                let meta = &doc["meta"];
                let w = meta["res_x"]
                    .as_u64()
                    .filter(|&n| n > 0 && n <= u32::MAX as u64)
                    .ok_or("invalid script width")?;
                let h = meta["res_y"]
                    .as_u64()
                    .filter(|&n| n > 0 && n <= u32::MAX as u64)
                    .ok_or("invalid script height")?;
                (w as u32, h as u32, Some(doc))
            }
            Source::Structured(song) if song.width > 0 && song.height > 0 => {
                (song.width, song.height, None)
            }
            _ => return Err("invalid structured canvas".into()),
        };
        let region = self.region.unwrap_or_else(|| Region::canvas(w, h));
        region.validate()?;
        let vertical = self.layout.get("vertical") == Some(&Value::Bool(true));
        if self.layout.get("palt") != Some(&Value::Bool(true)) {
            self.layout.entry("spaceWidthPercent").or_insert(json!(20));
        }
        self.layout.entry("minOutlineGap").or_insert(json!(0.));
        let studio = self
            .layout
            .get("spaceWidthPercent")
            .and_then(Value::as_u64)
            .unwrap_or(0)
            != 0;
        let rtl = !vertical && self.layout.get("rightToLeft") == Some(&Value::Bool(true));
        let mut layout: source::Request =
            serde_json::from_value(Value::Object(self.layout)).map_err(|e| e.to_string())?;
        layout.wipe_tilt = if vertical { Some(0.) } else { wipe_tilt };
        let mut events = Vec::new();
        let owner = self.owner.as_deref().unwrap_or("karaoke");
        if owner.is_empty() {
            return Err("lyric scene owner cannot be empty".into());
        }
        let mut first_structured = 0;
        let mut marked_ids = if let Some(doc) = doc {
            let records = doc["records"].as_array().unwrap();
            first_structured = records.len();
            source_records::catalog::scan(
                records,
                owner,
                &layout.soft_break,
                self.records.as_ref(),
                self.select.as_ref(),
                |bound| {
                    let measured = source::bound_event(
                        &layout,
                        bound.text_data,
                        bound.record,
                        bound.display,
                        fonts,
                        ruby_fonts,
                    )?;
                    events.push(Event::new(
                        bound.record,
                        bound.id,
                        bound.display,
                        measured,
                        None,
                    )?);
                    Ok(())
                },
            )?
        } else {
            HashSet::new()
        };
        let lines: &[source::structured::Line] = match lyric_source {
            Source::Ass(_) => &[],
            Source::Structured(song) => &song.lines,
            Source::Mixed { lines, .. } => lines,
        };
        for (index, line) in (first_structured..).zip(lines) {
            if self
                .records
                .as_ref()
                .is_some_and(|ids| !ids.contains(&index))
            {
                continue;
            }
            if self
                .select
                .as_ref()
                .is_some_and(|query| !query.matches(line.metadata()))
            {
                continue;
            }
            if line.id.is_empty() || !marked_ids.insert(line.id.clone()) {
                return Err(format!(
                    "record {index}: missing or duplicate structured lyric id"
                ));
            }
            let chapter = line.chapter.clone();
            let id = line.id.clone();
            let times = line.display;
            let measured = line.layout(&layout, fonts, ruby_fonts)?;
            events.push(Event::new(index, id, times, measured, chapter)?);
        }
        if let Some(preset) = &self.transitions {
            for id in preset.line_ids() {
                if !events.iter().any(|line| line.id == *id) {
                    return Err(format!("unknown transition override line: {id}"));
                }
            }
        }
        if let Some(id) = self.line_cues.keys().find(|id| !marked_ids.contains(*id)) {
            return Err(format!("unknown count-in line: {id}"));
        }
        events.sort_by(|a, b| a.timing[0].total_cmp(&b.timing[0]));
        if let Some(cue) = &self.chapter_cue {
            cue.validate(events.iter().filter_map(|e| e.chapter.as_deref()))?;
        }
        let mut available_from = 0_f64;
        let mut previous = None;
        for (i, e) in events.iter_mut().enumerate() {
            let chapter_start = i == 0 || e.chapter.as_ref() != previous;
            e.cue_plan = cue_source::bind(
                &mut e.measured,
                cue_source::CueSources {
                    presets: &self.cues,
                    chapter: self
                        .chapter_cue
                        .as_ref()
                        .filter(|cue| chapter_start && cue.applies(e.chapter.as_deref())),
                    line: self.line_cues.get(&e.id).map_or(&[], Vec::as_slice),
                    paths,
                },
                &layout.style,
                [available_from, e.timing[0]],
                bpm,
                fonts,
                [vertical, rtl],
            )
            .map_err(|msg| format!("record {}: {msg}", e.index))?;
            if e.cue_plan.lyric_width.is_some() {
                e.measured.reading_wipes(&layout)?;
            }
            available_from = available_from.max(e.timing[1]);
            previous = e.chapter.as_ref();
        }
        if self.particles.is_none() && self.transitions.as_ref().is_some_and(Preset::has_particles)
        {
            self.particles = Some(Default::default());
        }
        if let Some((&row, _)) = self.row_offsets.range(rows..).next() {
            return Err(format!("row offset {row} is outside the track"));
        }
        let placement = Layout {
            rows,
            anchor: self.anchor,
            align: self.align,
            region,
            row_step: self.row_step,
            row_reference: self.row_reference,
            row_offsets: self.row_offsets,
            center_unpaired_last_line: self.center_unpaired_last_line,
            vertical,
            height: h,
        };
        if self.row_fit.is_some() && (vertical || rows != 2) {
            return Err("row fit requires two horizontal rows".into());
        }
        if vertical && matches!(self.row_reference, RowReference::Top) {
            return Err("top-aligned rows require horizontal text".into());
        }
        let mut overrides = self.line_placements;
        let edits = events
            .iter()
            .map(|event| {
                let edit = overrides.remove(&event.id).unwrap_or_default();
                edit.validate(rows)
                    .map_err(|error| format!("line {}: {error}", event.id))?;
                Ok(edit)
            })
            .collect::<Result<Vec<_>, String>>()?;
        if let Some((id, _)) = overrides.first_key_value() {
            return Err(format!("unknown line placement ID: {id}"));
        }
        let mut placements = Vec::with_capacity(events.len());
        let mut edges = vec![[true; 2]; events.len()];
        let mut pairs = Vec::new();
        let mut starts = vec![0];
        starts.extend(
            (1..events.len()).filter(|&i| {
                edits[i].starts_section()
                    || (self.reset_on_chapter && events[i - 1].chapter != events[i].chapter)
            }),
        );
        starts.push(events.len());
        for bounds in starts.windows(2).filter(|bounds| bounds[0] < bounds[1]) {
            let [start, end] = [bounds[0], bounds[1]];
            let mut cycle_index = 0;
            let mut previous_in_row = vec![None::<usize>; rows];
            let last_in_rows = (start..end).rev().find(|&i| edits[i].uses_track_rows());
            for (index, &edit) in (start..end).zip(&edits[start..end]) {
                let placed =
                    placement.assign(start, cycle_index, last_in_rows == Some(index), edit);
                if let Some(row) = placed.row {
                    cycle_index += 1;
                    if let Some(previous) = previous_in_row[row]
                        .replace(index)
                        .filter(|_| morph.is_some())
                    {
                        edges[previous][1] = false;
                        edges[index][0] = false;
                        pairs.push((previous, index));
                    }
                }
                placements.push(placed);
            }
        }
        let geometry: Vec<_> = events
            .iter()
            .map(|event| Geometry {
                bounds: event.measured.bounds,
                metrics: event.measured.row_metrics,
            })
            .collect();
        let positions = placement.positions(&placements, &geometry);
        let mut lyrics = Vec::with_capacity(events.len());
        for (i, ((e, placement), position)) in events
            .into_iter()
            .zip(placements)
            .zip(positions)
            .enumerate()
        {
            let [start, end] = e.timing;
            let [preview, tail] =
                track_window::padded(e.source, e.timing, self.preview, self.tail)?;
            let preview = e.cue_plan.lyric_entrance.unwrap_or(preview);
            let mut required = reserve(&e.id, &e.measured, e.timing);
            if let Some(entrance) = e.cue_plan.lyric_entrance {
                required[0] = required[0].min(entrance);
            }
            for cue in &e.cue_plan.cues {
                if cue.chapter_lead_in {
                    continue;
                }
                required = [
                    required[0].min(cue.lifetime[0]),
                    required[1].max(cue.lifetime[1]),
                ];
            }
            let release = if self.zoom && !vertical {
                crate::unit_timing::pulses::RELEASE
            } else {
                0.
            };
            let schedule = self
                .transitions
                .as_ref()
                .map(|p| {
                    p.schedule(
                        &e.id,
                        &e.measured,
                        e.timing,
                        [preview, tail],
                        [vertical, self.zoom && !vertical],
                        edges[i],
                    )
                })
                .transpose()?
                .unwrap_or_else(|| Schedule::stationary([preview, tail.max(end + release)]));
            let preserve = schedule.fit_policy == TransitionFit::Preserve;
            if let Some([a, b]) = schedule.required {
                required = [required[0].min(a), required[1].max(b)];
            }
            // Local fill wipes can finish after the original singing interval.
            let post_end = if schedule.post_sweep.is_some() {
                required[1] + schedule.exit
            } else {
                end
            };
            if preserve {
                required[1] = required[1].max(post_end);
                required[0] = required[0].min((start - schedule.enter).max(0.));
                required[1] = required[1].max(end + release + schedule.exit);
            }
            let particles = self
                .particles
                .as_ref()
                .filter(|_| !vertical)
                .map(|preset| {
                    preset.flights(
                        &e.measured,
                        &layout.style,
                        i,
                        [preview, tail],
                        schedule.phases,
                        None,
                    )
                })
                .transpose()?
                .unwrap_or_default();
            let mut requested_end = if self.transitions.is_some() {
                tail.max(end + schedule.exit + if self.tail.is_none() { 0.2 } else { 0. })
                    .max(schedule.authored[1])
                    .max(post_end)
            } else {
                tail.max(end + release)
            };
            let reserve_particles = self
                .particles
                .as_ref()
                .is_some_and(|preset| preset.reserve_lifetime);
            for particle in &particles {
                let [a, b] = particle.window();
                requested_end = requested_end.max(b);
                if reserve_particles {
                    required = [required[0].min(a), required[1].max(b)];
                }
            }
            let show = if let Some(entrance) = e.cue_plan.lyric_entrance {
                if required[0] < entrance {
                    return Err(format!("line {}: required animation starts before its count-in", e.id));
                }
                entrance
            } else {
                preview.min((start - schedule.enter).max(0.)).min(required[0])
            };
            let display = [show, requested_end.max(required[1])];
            lyrics.push(PositionedLyric {
                window: LineWindow {
                    singing: e.timing,
                    requested_display: display,
                    required_display: required,
                    transition_durations: [schedule.enter, schedule.exit],
                    transition_fit: schedule.fit_policy,
                },
                event: e,
                placement,
                position,
                display,
                schedule,
                particles,
                continuity_section: None,
            });
        }
        if let Some(rule) = &self.row_continuity {
            rule.preview(&mut lyrics)?;
        }
        let mut morphs = Vec::with_capacity(pairs.len());
        if let Some(duration) = morph {
            for (j, i) in pairs {
                let earliest = lyrics[j].window.required_display[1];
                let latest = lyrics[i].window.required_display[0];
                if earliest > latest {
                    return Err(overlap(
                        &lyrics[j].event,
                        &lyrics[i].event,
                        [latest, earliest],
                    ));
                }
                let length = duration.min(latest - earliest);
                let end = lyrics[i].window.requested_display[0]
                    .max(earliest + length)
                    .min(latest);
                let start = earliest.max(end - length);
                lyrics[j].display[1] = start;
                lyrics[i].display[0] = end;
                lyrics[j].window.required_display[1] = start;
                lyrics[i].window.required_display[0] = end;
                morphs.push(RowMorph {
                    source: lyrics[j].event.id.clone(),
                    target: lyrics[i].event.id.clone(),
                    window: [start, end],
                });
            }
        }
        let scope = if self.row_fit.is_some() {
            tracks::Scope::WithinRow
        } else {
            tracks::Scope::WithinTrack
        };
        resolve_rows(&mut lyrics, self.lane_gap, scope)?;
        if let Some(rule) = &self.row_continuity {
            let morph_sources = morphs.iter().map(|m| m.source.as_str()).collect();
            if rule.keep_visible(&mut lyrics, self.lane_gap, &morph_sources) {
                resolve_rows(&mut lyrics, self.lane_gap, scope)?;
            }
        }
        let mut clearance = placement.default_clearance();
        if let Some(fit) = self.row_fit {
            clearance = fit.clearance(&placement, layout.style.size)?;
            fit.place(&placement, &mut lyrics, layout.style.size, clearance);
            resolve_rows(&mut lyrics, self.lane_gap, tracks::Scope::WithinTrack)?;
        }
        let ruby_style = layout.reading_style();
        let lines = lyrics
            .into_iter()
            .map(
                |PositionedLyric {
                     event: mut e,
                     placement,
                     position,
                     display,
                     window,
                     schedule,
                     particles,
                     ..
                 }| {
                    e.cue_plan.preview_from(display[0]);
                    let Region(x, y, width, height) = placement.region;
                    TrackLine {
                        // Post-sweep clocks need the independent wipe bindings from the full track.
                        transitions: if schedule.post_sweep.is_some() {
                            PlaybackSet::default()
                        } else {
                            schedule.playback(
                                &e.measured,
                                [&layout.style, &ruby_style],
                                h,
                                e.timing,
                                display,
                                placement.row.unwrap_or(0),
                            )
                        },
                        particles,
                        schedule,
                        occupancy: window,
                        id: e.id,
                        record: e.index,
                        chapter: e.chapter,
                        source: e.source,
                        timing: e.timing,
                        row: placement.row,
                        region: [x, y, width, height],
                        display,
                        position,
                        cue_plan: e.cue_plan,
                        layout: e.measured,
                    }
                },
            )
            .collect();
        Ok(TrackLayout {
            width: w,
            height: h,
            lines,
            morphs,
            morph_style,
            morph_matching,
            morph_transform_mismatches,
            morph_accent,
            morph_particle_shape,
            particle_preset: self.particles,
            lane_gap: self.lane_gap,
            vertical,
            placement,
            clearance,
            studio,
            rtl,
            ruby_style: layout.reading_style(),
            style: layout.style,
        })
    }
}
