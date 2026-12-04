//! Prepare a timed ASS track, including measured lyrics, page windows and row placement.
use super::{place, schedule_pages, Geometry, Options, PagePlacement, Placed, Region};
use crate::cues::source::{self as cue_source, Binding as CueBinding};
use crate::source_records;
use crate::transitions::preset::{PlaybackSet, Preset};
use crate::{document, font::Font, ruby_layout::source, track_window, Line};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    slice,
};

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Anchor {
    Top,
    Center,
    #[default]
    Bottom,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Horizontal {
    None,
    #[default]
    EqualMargins,
    CenterPosition,
}
#[derive(Default, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Placement {
    Inline,
    #[default]
    Independent,
}
fn yes() -> bool {
    true
}
fn preview() -> f64 {
    5.
}
fn section_gap() -> f64 {
    4.
}
fn lane_gap() -> f64 {
    0.30
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Source {
    Ass(String),
    Structured(source::structured::Song),
    Mixed {
        ass: String,
        bpm: Option<f64>,
        lines: Vec<source::structured::Line>,
    },
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Track {
    #[serde(default)]
    include_targets: bool,
    #[serde(skip)]
    pub(crate) zoom: bool,
    source: Source,
    owner: Option<String>,
    layout: serde_json::Map<String, Value>,
    transitions: Option<Preset>,
    particles: Option<crate::particles::lyrics::Preset>,
    #[serde(default)]
    cues: BTreeMap<String, cue_source::Preset>,
    bpm: Option<f64>,
    chapter_cue: Option<String>,
    #[serde(default)]
    chapter_cue_placement: Placement,
    region: Option<[f64; 4]>,
    records: Option<HashSet<usize>>,
    select: Option<source_records::select::Selector>,
    rows: Option<u32>,
    #[serde(flatten)]
    rotation: super::rotation::Settings,
    #[serde(default)]
    anchor: Anchor,
    #[serde(default)]
    smart_horizontal: Horizontal,
    #[serde(default = "section_gap")]
    section_gap: f64,
    #[serde(default = "lane_gap")]
    lane_gap: f64,
    #[serde(default = "preview")]
    preview: f64,
    tail: Option<f64>,
    #[serde(default = "yes")]
    reset_on_lead: bool,
    #[serde(default = "yes")]
    sync_entry: bool,
    #[serde(default)]
    sync_ending: bool,
    #[serde(default)]
    sync_each_page: bool,
    #[serde(default = "yes")]
    fill_section: bool,
}
struct Event {
    id: String,
    index: usize,
    timing: [f64; 2],
    source: [f64; 2],
    measured: source::EventLayout,
    cue_plan: CueBinding,
    lead: bool,
    chapter: Option<String>,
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

        let lead = !measured.cues.as_array().unwrap().is_empty();
        Ok(Self {
            index,
            id,
            source,
            timing,
            measured,
            cue_plan: CueBinding::default(),
            lead,
            chapter,
        })
    }
}
#[derive(Serialize)]
pub(crate) struct TrackLine {
    #[serde(skip_serializing_if = "Option::is_none")]
    targets: Option<Value>,
    pub(crate) id: String,
    pub(crate) record: usize,
    #[serde(skip)]
    pub(crate) chapter: Option<String>,
    source: [f64; 2],
    timing: [f64; 2],
    pub(crate) row: usize,
    page: usize,
    pub display: [f64; 2],
    pub position: [f64; 2],
    #[serde(skip)]
    pub transitions: PlaybackSet,
    #[serde(skip)]
    pub particles: Vec<crate::particles::lyrics::Flight>,
    #[serde(skip)]
    pub(crate) occupancy: Line,
    #[serde(skip)]
    pub(crate) schedule: crate::transitions::preset::Schedule,
    #[serde(rename = "cuePlan", skip_serializing_if = "CueBinding::empty")]
    pub(crate) cue_plan: CueBinding,
    pub layout: source::EventLayout,
}
impl TrackLine {
    pub(crate) fn sync_cue_preview(
        &mut self,
        styles: [&source::Style; 2],
        vertical: bool,
    ) -> Result<(), String> {
        if self.cue_plan.preview_from(self.display[0]) && self.targets.is_some() {
            self.targets = Some(crate::bindings::line::source::catalog(
                &self.id,
                &self.layout,
                styles,
                vertical,
                &self.cue_plan,
            )?);
        }
        Ok(())
    }
    pub(crate) fn underpaint(&self, cell: &source::PlacedCell) -> Option<f64> {
        self.transitions.releases.get(cell.slot).copied()
    }
}
#[derive(Serialize)]
pub(crate) struct RowMorph {
    pub source: String,
    pub target: String,
    pub window: [f64; 2],
}

#[derive(Serialize)]
pub(crate) struct TrackLayout {
    pub width: u32,
    pub height: u32,
    pub lines: Vec<TrackLine>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub morphs: Vec<RowMorph>,
    #[serde(skip)]
    pub vertical: bool,
    #[serde(skip)]
    pub particle_preset: Option<crate::particles::lyrics::Preset>,
    #[serde(skip)]
    pub(crate) lane_gap: f64,
    #[serde(skip)]
    pub studio: bool,
    #[serde(skip)]
    pub rtl: bool,
    #[serde(skip)]
    pub style: source::Style,
    #[serde(skip)]
    pub ruby_style: source::Style,
}
impl Track {
    pub(crate) fn reserve_strokes(
        &mut self,
        secondary: f64,
        hard: f64,
        cue_clip_pad: f64,
    ) -> Result<(), &'static str> {
        for preset in self.cues.values_mut() {
            preset.reserve_wipe_paint(secondary, hard, cue_clip_pad);
        }
        for (key, extra) in [("secondaryWidth", secondary), ("reservedBorder", hard)] {
            if extra > 0. {
                let value = self.layout.entry(key).or_insert(json!(0.));
                *value = json!(value
                    .as_f64()
                    .ok_or("invalid reserved outline width")?
                    .max(extra));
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
    pub(crate) fn prepare(
        mut self,
        fonts: &[&Font],
        ruby_fonts: &[&Font],
        reserve: impl Fn(&source::EventLayout, [f64; 2]) -> [f64; 2],
    ) -> Result<TrackLayout, String> {
        let rows = self
            .rows
            .unwrap_or(if self.rotation.pages() { 2 } else { 1 });
        self.rotation.validate(rows as usize)?;
        if self.section_gap < 0.
            || self.lane_gap < 0.
            || self.preview < 0.
            || self.tail.is_some_and(|v| v < 0.)
        {
            return Err("invalid track rows, section gap, lane gap or padding".into());
        }
        let morph = self.transitions.as_ref().and_then(|p| p.morph);
        if morph.is_some_and(|d| d <= 0.) {
            return Err("morph duration must be positive".into());
        }
        if morph.is_some() && !self.rotation.pages() {
            return Err("row morph requires page layout".into());
        }
        let bpm = self.bpm.or(match &self.source {
            Source::Mixed { bpm, .. } => *bpm,
            Source::Structured(song) => song.bpm,
            Source::Ass(_) => None,
        });
        if bpm.is_some_and(|b| b <= 0.) {
            return Err("cue BPM must be positive".into());
        }
        let (w, h, doc) = match &self.source {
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
        let [left, top, width, height] = self.region.unwrap_or([0., 0., w as f64, h as f64]);
        if width <= 0. || height <= 0. {
            return Err("layout region needs positive dimensions".into());
        }
        let region = Region {
            left,
            top,
            width,
            height,
            script_height: h as f64,
        };
        let vertical = self.layout.get("vertical") == Some(&Value::Bool(true));
        if self.rotation.pages() && self.layout.get("palt") != Some(&Value::Bool(true)) {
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
        let layout: source::Request =
            serde_json::from_value(Value::Object(self.layout)).map_err(|e| e.to_string())?;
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
        let lines = match self.source {
            Source::Ass(_) => Vec::new(),
            Source::Structured(song) => song.lines,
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
            if self.select.as_ref().is_some_and(|query| {
                !query.matches(
                    &line.id,
                    &line.style,
                    &line.actor,
                    &line.effect,
                    line.chapter.as_deref(),
                )
            }) {
                continue;
            }
            if line.id.is_empty() || !marked_ids.insert(line.id.clone()) {
                return Err(format!(
                    "row {index}: missing or duplicate structured lyric id"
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
        events.sort_by(|a, b| a.timing[0].total_cmp(&b.timing[0]));
        if self
            .chapter_cue
            .as_ref()
            .is_some_and(|name| !self.cues.contains_key(name))
        {
            return Err("chapterCue must name a track cue preset".into());
        }
        let mut available_from = 0_f64;
        let mut previous = None;
        for (i, e) in events.iter_mut().enumerate() {
            let chapter_start = i == 0 || e.chapter.as_ref() != previous;
            if let Some(name) = &self.chapter_cue {
                if chapter_start && !e.lead {
                    e.measured.cues = json!([["chapter", name, 0, self.chapter_cue_placement]]);
                    e.measured.projection.cues.push(0);
                }
            }
            e.cue_plan = cue_source::bind(
                &mut e.measured,
                &self.cues,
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
            e.lead = !e.cue_plan.empty() || (e.chapter.is_some() && chapter_start);
            available_from = available_from.max(e.timing[1]);
            previous = e.chapter.as_ref();
        }
        if self.particles.is_none() && self.transitions.as_ref().is_some_and(Preset::has_particles)
        {
            self.particles = Some(Default::default());
        }
        let flags = [
            vertical,
            self.reset_on_lead,
            self.sync_entry,
            self.sync_ending,
            self.sync_each_page,
            self.fill_section,
        ]
        .iter()
        .enumerate()
        .fold(0, |n, (i, &v)| n | u32::from(v) << i);
        let opts = Options::new(
            rows,
            self.anchor as u32,
            flags,
            morph.unwrap_or(self.lane_gap),
        );
        let boundary = |i: usize| {
            i > 0
                && ((self.reset_on_lead && events[i].lead)
                    || (morph.is_some() && events[i].chapter != events[i - 1].chapter)
                    || (self.section_gap > 0.
                        && events[i].timing[0] - events[i - 1].timing[1] > self.section_gap))
        };
        let mut edges = vec![[true; 2]; events.len()];
        let mut pairs = Vec::new();
        let pagination = self
            .rotation
            .pages()
            .then(|| super::paginate(events.len(), &opts, boundary, |i| events[i].lead));
        if let (Some(_), Some((pages, sections))) = (morph, &pagination) {
            for section in sections {
                let mut previous = vec![None::<usize>; rows as usize];
                for page in &pages[section.clone()] {
                    for (offset, i) in page.range.clone().enumerate() {
                        if let Some(j) = previous[page.offset + offset].replace(i) {
                            edges[j][1] = false;
                            edges[i][0] = false;
                            pairs.push((j, i));
                        }
                    }
                }
            }
        }
        let mut morphs = Vec::with_capacity(pairs.len());
        let mut inputs = Vec::new();
        let mut boxes = Vec::new();
        let mut schedules = Vec::new();
        for (i, e) in events.iter().enumerate() {
            let [start, end] = e.timing;
            let [preview, tail] =
                track_window::padded(e.source, e.timing, self.preview, self.tail)?;
            let mut required = reserve(&e.measured, e.timing);
            for cue in &e.cue_plan.cues {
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
                        [self.tail.is_none(), vertical, self.zoom && !vertical],
                        edges[i],
                    )
                })
                .transpose()?
                .unwrap_or_else(|| {
                    crate::transitions::preset::Schedule::stationary([
                        preview,
                        tail.max(end + release),
                    ])
                });
            if let Some([a, b]) = schedule.required {
                required = [required[0].min(a), required[1].max(b)];
            }
            if self.zoom && !vertical && self.tail.is_some() {
                required[1] = required[1].max(end + crate::unit_timing::pulses::RELEASE);
                if schedule.authored[1] > tail.max(end + schedule.exit).max(required[1]) {
                    required[1] = schedule.authored[1];
                }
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
                        false,
                    )
                })
                .transpose()?
                .unwrap_or_default();
            let mut particle_stop = tail;
            for particle in &particles {
                let [a, b] = particle.window();
                particle_stop = particle_stop.max(b);
                if self.tail.is_some() {
                    required = [required[0].min(a), required[1].max(b)];
                }
            }
            if self.tail.is_some() {
                required[0] = required[0].min(start - schedule.enter);
                required[1] = required[1].max(end + schedule.exit);
            }
            let [required_start, required_end] = required;
            let pre = preview.min((start - schedule.enter).max(0.));
            let post = if self.transitions.is_some() {
                tail.max(end + schedule.exit + if self.tail.is_none() { 0.2 } else { 0. })
                    .max(schedule.authored[1])
            } else {
                tail.max(end + release)
            };
            inputs.push(Line {
                start,
                end,
                preview: pre.min(required_start),
                tail: post.max(required_end).max(particle_stop),
                required_start,
                required_end,
                entrance: schedule.enter,
                exit: schedule.exit,
                lead: f64::from(e.lead),
                adaptive: f64::from(self.tail.is_none()),
            });
            schedules.push((schedule, particles));
            let [left, top, width, height] = e.measured.bounds;
            let [baseline, ascent, descent, ruby] = e.measured.row_metrics;
            boxes.push(Geometry {
                left,
                top,
                width,
                height,
                body_width: e.measured.body.bounds[2],
                em: e.measured.em,
                lyric_width: e.cue_plan.lyric_width.unwrap_or(width),
                baseline,
                ascent,
                descent,
                ruby,
            });
        }
        let placed = if let Some((pages, sections)) = pagination {
            let mut windows = vec![PagePlacement::default(); inputs.len()];
            let mut placed = Vec::new();
            placed.resize_with(inputs.len(), || Placed {
                timing: PagePlacement::default(),
                x: 0.,
                y: 0.,
            });
            if !inputs.is_empty() {
                schedule_pages(&inputs, &mut windows, &opts, &pages, &sections).map_err(
                    |(j, i)| {
                        format!(
                            "record {}: required window overlaps record {}",
                            events[i].index, events[j].index
                        )
                    },
                )?;
                if let Some(duration) = morph {
                    for (j, i) in pairs {
                        let earliest = inputs[j].required_end;
                        let latest = inputs[i].required_start;
                        let available = (latest - earliest).max(0.);
                        let length = duration.min(available);
                        let end = inputs[i].preview.max(earliest + length).min(latest);
                        let start = earliest.max(end - length);
                        windows[j].end = start;
                        windows[i].start = end;
                        // Preserve the allocated endpoints during cross-track coordination.
                        inputs[j].required_end = start;
                        inputs[i].required_start = end;
                        morphs.push(RowMorph {
                            source: events[j].id.clone(),
                            target: events[i].id.clone(),
                            window: [start, end],
                        });
                    }
                }
                place(
                    &inputs,
                    &boxes,
                    &windows,
                    &region,
                    &opts,
                    self.smart_horizontal as u32,
                    &mut placed,
                );
            }
            for line in &mut placed {
                if let Some([dx, dy]) = self.rotation.offsets.get(line.timing.row as usize) {
                    line.x += dx;
                    line.y += dy;
                }
            }
            placed
        } else {
            self.rotation
                .place(
                    &inputs,
                    &boxes,
                    &region,
                    rows as usize,
                    self.reset_on_lead,
                    layout.style.size,
                )
                .map_err(|(j, i)| {
                    format!(
                        "record {}: required window overlaps record {}",
                        events[i].index, events[j].index
                    )
                })?
        };
        let ruby_style = layout.reading_style();
        let lines = events
            .into_iter()
            .zip(placed)
            .zip(schedules)
            .zip(inputs)
            .map(|(((mut e, p), (s, particles)), input)| {
                let w = p.timing;
                e.cue_plan.preview_from(w.start);
                let targets = self
                    .include_targets
                    .then(|| {
                        crate::bindings::line::source::catalog(
                            &e.id,
                            &e.measured,
                            [&layout.style, &ruby_style],
                            vertical,
                            &e.cue_plan,
                        )
                    })
                    .transpose()?;
                Ok(TrackLine {
                    targets,
                    transitions: s.playback(
                        &e.measured,
                        [&layout.style, &ruby_style],
                        h,
                        e.timing,
                        [w.start, w.end],
                        w.row as usize,
                    ),
                    particles,
                    schedule: s,
                    occupancy: input,
                    id: e.id,
                    record: e.index,
                    chapter: e.chapter,
                    source: e.source,
                    timing: e.timing,
                    row: w.row as usize,
                    page: w.page as usize,
                    display: [w.start, w.end],
                    position: [p.x, p.y],
                    cue_plan: e.cue_plan,
                    layout: e.measured,
                })
            })
            .collect::<Result<Vec<_>, String>>()?;
        Ok(TrackLayout {
            width: w,
            height: h,
            lines,
            morphs,
            particle_preset: self.particles,
            lane_gap: if self.rotation.pages() {
                self.lane_gap
            } else {
                0.
            },
            vertical,
            studio,
            rtl,
            ruby_style: layout.reading_style(),
            style: layout.style,
        })
    }
}

/// # Safety
/// Input spans len JSON bytes and out is writable. All font handles are live and retained
/// for the call. Release the returned status-prefixed bytes with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_layout_ass_track(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    fonts: *const &Font,
    count: usize,
    body_count: usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Track>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|track| {
            if body_count == 0 || body_count > count {
                return Err("invalid source font stack".into());
            }
            let (body, reading) = slice::from_raw_parts(fonts, count).split_at(body_count);
            track.prepare(
                body,
                if reading.is_empty() { body } else { reading },
                |_, t| t,
            )
        });
    crate::ass::response(result, &mut *out)
}
