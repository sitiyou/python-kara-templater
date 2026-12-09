//! Schedule and place track count-ins before track pagination.
use super::{
    columns, reservation, signal, text, wipe, Clock, ClockPlan, Host, Layout, Point, Rect, Slot,
};
use crate::ruby_layout::source::{EventLayout, PlacedCell, PlacedRow, Style};
use crate::text_bounds::union;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};

#[derive(Clone, Deserialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
enum Factory {
    Clock {},
    Bars(columns::Bars),
    Volume(columns::Volume),
    Signal(signal::Signal),
    Wipe(wipe::Wipe),
    StepWipe(wipe::StepWipe),
    Text(text::Text),
}

fn yes() -> bool {
    true
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Preset {
    #[serde(flatten)]
    clock: Clock,
    #[serde(flatten)]
    factory: Factory,
    gap: Option<f64>,
    #[serde(default)]
    position: Point,
    line_edge: Option<reservation::Edge>,
    #[serde(default = "yes")]
    keep_space: bool,
    before: Option<u32>,
    after: Option<u32>,
    outline_color: Option<u32>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChapterCue {
    pub(crate) preset: Preset,
    placement: CuePlacement,
    chapters: Option<HashSet<String>>,
    #[serde(default, rename = "startWithCue")]
    start_with_cue: bool,
}

impl ChapterCue {
    pub(crate) fn applies(&self, chapter: Option<&str>) -> bool {
        self.chapters
            .as_ref()
            .is_none_or(|ids| chapter.is_some_and(|id| ids.contains(id)))
    }

    pub(crate) fn validate<'a>(
        &self,
        chapters: impl Iterator<Item = &'a str>,
    ) -> Result<(), String> {
        if let Some(ids) = &self.chapters {
            let known: HashSet<_> = chapters.collect();
            if let Some(id) = ids.iter().filter(|id| !known.contains(id.as_str())).min() {
                return Err(format!("unknown count-in chapter: {id}"));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum CuePlacement {
    #[default]
    Inline,
    Independent,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Marker {
    pub(crate) id: String,
    pub(crate) preset: String,
    #[serde(default)]
    pub(crate) offset: usize,
    #[serde(default)]
    pub(crate) placement: CuePlacement,
}

impl Marker {
    pub(crate) fn validate(&self, length: usize) -> Result<(), String> {
        if self.offset > length {
            return Err(format!("cue {}: offset outside the lyric body", self.id));
        }
        if [&self.id, &self.preset]
            .iter()
            .any(|field| field.is_empty() || field.contains(['{', '}', '\\', '\r', '\n']))
        {
            return Err("cue ID and preset must be nonempty marker names".into());
        }
        Ok(())
    }
}

#[derive(Clone, Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum Symbol {
    #[default]
    Bar,
    Icon(String),
    Path(String),
    Label(String, f64, Option<Vec<usize>>),
    Shine([f64; 3], f64),
}

fn icon_symbol(
    shape: Option<&str>,
    path: Option<&str>,
    paths: &BTreeMap<String, Vec<crate::path::Contour>>,
) -> Result<Symbol, String> {
    match (shape.unwrap_or("circle"), path) {
        ("custom", Some(name)) if paths.contains_key(name) => Ok(Symbol::Path(name.into())),
        ("custom", Some(name)) => Err(format!("unknown cue path: {name}")),
        ("custom", None) | (_, Some(_)) => {
            Err("a custom cue requires its registered path name".into())
        }
        (icon, None) => Ok(Symbol::Icon(icon.into())),
    }
}

#[derive(Serialize)]
pub(crate) struct Part {
    pub rect: Rect,
    pub symbol: Symbol,
    pub fade: Option<[f64; 3]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clip: Option<Vec<(f64, Rect)>>,
    pub lifetime: Point,
    pub after: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Cue {
    pub(crate) id: String,
    pub position: Point,
    pub size: Point,
    pub attached: bool,
    #[serde(skip)]
    pub chapter_lead_in: bool,
    #[serde(skip)]
    preview: bool,
    pub inline: bool,
    pub lifetime: Point,
    pub countdown_start: f64,
    pub parts: Vec<Part>,
    pub border: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub after_border: Option<f64>,
    pub rounded: bool,
    pub flashes: Vec<(f64, f64, f64, bool)>,
    pub before: Option<u32>,
    pub after: Option<u32>,
    pub outline_color: Option<u32>,
    pub releases: Vec<[f64; 3]>,
    pub shadow_scale: f64,
    ink_center_y: Option<f64>,
    #[serde(skip)]
    pub step_wipes: Option<wipe::StepPlan>,
}

#[derive(Default)]
pub(crate) struct Binding {
    pub cues: Vec<Cue>,
    pub clocks: Vec<CountIn>,
    pub glyph_releases: Vec<Vec<[f64; 3]>>,
    pub lyric_width: Option<f64>,
    pub lyric_entrance: Option<f64>,
}

#[derive(Serialize)]
pub(crate) struct CountIn {
    id: String,
    boundaries: Vec<f64>,
}

impl Binding {
    /// Hold each initially visible part at its first state until the countdown starts.
    pub(crate) fn preview_from(&mut self, display_start: f64) {
        for cue in &mut self.cues {
            if !cue.preview {
                continue;
            }
            let previous = cue.lifetime[0];
            let start = display_start.min(cue.countdown_start).max(0.);
            if previous == start {
                continue;
            }
            for part in cue.parts.iter_mut().filter(|p| p.lifetime[0] == previous) {
                part.lifetime[0] = start;
                if let Some(keys) = &mut part.clip {
                    for (time, _) in keys {
                        *time += previous - start;
                    }
                }
            }
            cue.lifetime[0] = start;
        }
    }
}

impl Preset {
    pub(crate) fn reserve_wipe_paint(&mut self, rim: f64, hard_glow: f64, clip_pad: f64) {
        if let Factory::Wipe(wipe) = &mut self.factory {
            wipe.rim = rim;
            wipe.hard_glow = hard_glow;
            wipe.clip_pad = clip_pad;
        }
    }

    fn create(
        &self,
        id: &str,
        style: &Style,
        fonts: &[&crate::font::Font],
        clock: ClockPlan,
        paths: &BTreeMap<String, Vec<crate::path::Contour>>,
    ) -> Result<Cue, String> {
        let lifetime = clock.lifetime;
        let mut cue = Cue {
            id: id.into(),
            countdown_start: lifetime[0],
            lifetime,
            position: self.position,
            size: [0.; 2],
            attached: false,
            chapter_lead_in: false,
            preview: true,
            inline: false,
            parts: Vec::new(),
            border: 0.,
            after_border: None,
            rounded: false,
            flashes: Vec::new(),
            releases: Vec::new(),
            after: self.after,
            before: self.before,
            outline_color: self.outline_color,
            shadow_scale: 0.,
            ink_center_y: None,
            step_wipes: None,
        };
        match self.factory.clone() {
            Factory::Clock {} => unreachable!("timing-only count-in has no drawing"),
            Factory::Bars(mut bars) => {
                bars.host_size = Some(style.size);
                bars.steps = clock.steps;
                let scale = bars.height.unwrap_or(style.size) / style.size;
                let p = bars.plan(style.border * scale)?;
                cue.shadow_scale = scale;
                cue.size = p.size;
                cue.border = p.border;
                for [x, y, w, h, end] in p.bars {
                    cue.parts.push(Part {
                        rect: [x, y, w, h],
                        symbol: Symbol::Bar,
                        fade: None,
                        clip: None,
                        lifetime: [lifetime[0], end],
                        after: true,
                    });
                }
            }
            Factory::Text(text) => {
                let size = text.font_size.unwrap_or(style.size);
                if size <= 0. {
                    return Err("countdown font size must be positive".into());
                }
                let stack: Vec<_> = match &text.fonts {
                    None => fonts.to_vec(),
                    Some(indices) => indices
                        .iter()
                        .map(|&i| fonts.get(i).copied().ok_or("invalid countdown font index"))
                        .collect::<Result<_, _>>()?,
                };
                if stack.is_empty() {
                    return Err("empty countdown font stack".into());
                }
                let mut metrics = Vec::new();
                let steps = clock.steps;
                let labels = text
                    .labels
                    .unwrap_or_else(|| (1..steps.len()).rev().map(|n| n.to_string()).collect());
                for label in &labels {
                    if label.contains(['\r', '\0']) {
                        return Err("countdown labels cannot contain CR or NUL".into());
                    }
                    let m = crate::font::extents(&stack, label, [size, 100., 100., 0., 0., 0.])?
                        .ok_or("font stack does not cover countdown label")?;
                    metrics.push([m[0], m[1]]);
                }
                let plan = text::Input { metrics, steps }.plan()?;
                cue.size = plan.size;
                cue.shadow_scale = size / style.size;
                cue.border = style.border * cue.shadow_scale;
                for (label, [x, start, end]) in labels.into_iter().zip(plan.labels) {
                    cue.parts.push(Part {
                        rect: [x, 0., 0., 0.],
                        lifetime: [start, end],
                        after: true,
                        symbol: Symbol::Label(label, size, text.fonts.clone()),
                        fade: None,
                        clip: None,
                    });
                }
            }
            Factory::Signal(mut signal) => {
                signal.host_size = Some(style.size);
                signal.host_border = Some(style.border);
                signal.steps = clock.steps;
                let plan = signal.plan()?;
                let size = plan.size[1];
                cue.size = plan.size;
                cue.border = plan.border;
                cue.shadow_scale = size / style.size;
                let symbol = icon_symbol(signal.shape.as_deref(), signal.path.as_deref(), paths)?;
                for [x, _, end, duration] in plan.lamps {
                    let mut part = |symbol| {
                        cue.parts.push(Part {
                            rect: [x, 0., size, size],
                            symbol,
                            clip: None,
                            fade: (duration > 0.).then_some([
                                duration,
                                signal.slide[0],
                                signal.slide[1],
                            ]),
                            lifetime: [lifetime[0], end],
                            after: true,
                        })
                    };
                    part(symbol.clone());
                    if let Some(disk) = plan.shine {
                        part(Symbol::Shine(disk, 0.55 * signal.edge_brightness));
                    }
                }
            }
            Factory::Wipe(mut wipe) => {
                wipe.host_size = Some(style.size);
                wipe.host_border = Some(style.border);
                wipe.steps = clock.steps;
                wipe.lifetime = lifetime;
                let symbol = icon_symbol(wipe.shape.as_deref(), wipe.path.as_deref(), paths)?;
                let contours = wipe.path.as_ref().and_then(|name| paths.get(name));
                let plan = wipe.plan(wipe.steps.len() - 1, contours.map(Vec::as_slice))?;
                let size = plan.size[1];
                cue.size = plan.size;
                cue.ink_center_y = Some(plan.ink_center_y);
                cue.border = plan.borders[0];
                cue.after_border = (plan.borders[1] != cue.border).then_some(plan.borders[1]);
                cue.shadow_scale = size / style.size;
                for item in plan.icons {
                    for (role, clip) in item.clips.into_iter().enumerate() {
                        cue.parts.push(Part {
                            rect: [item.x, 0., size, size],
                            lifetime,
                            symbol: symbol.clone(),
                            after: role != 0,
                            fade: None,
                            clip: Some(clip),
                        });
                    }
                }
            }
            Factory::StepWipe(spec) => {
                cue.size = spec.reserve;
                cue.step_wipes = Some(spec.plan(clock, paths)?);
            }
            Factory::Volume(mut volume) => {
                volume.host_size = Some(style.size);
                volume.host_border = Some(style.border);
                volume.lifetime = lifetime;
                let p = volume.plan(clock.steps.len() - 1)?;
                cue.size = p.size;
                cue.border = p.edge / 2.;
                cue.rounded = true;
                cue.shadow_scale = p.size[1] / style.size;
                cue.flashes = p.flashes;
                for [x, y, w, h, t] in p.columns {
                    for (a, b, after) in [(lifetime[0], t, false), (t, lifetime[1], true)] {
                        if a < b {
                            cue.parts.push(Part {
                                rect: [x, y, w, h],
                                symbol: Symbol::Bar,
                                fade: None,
                                clip: None,
                                lifetime: [a, b],
                                after,
                            });
                        }
                    }
                }
            }
        }
        Ok(cue)
    }
}

fn shift_rect(rect: &mut Rect, [x, y]: Point) {
    rect[0] += x;
    rect[1] += y;
}
fn move_cell(cell: &mut PlacedCell, shift: Point) {
    shift_rect(&mut cell.bounds, shift);
    if let Some(ink) = &mut cell.ink {
        shift_rect(ink, shift);
    }
    cell.position[0] += shift[0];
    cell.position[1] += shift[1];
    cell.baseline += shift[1];
}
fn measure(row: &mut PlacedRow) {
    if let Some(bounds) = union(row.cells.iter().map(|c| c.bounds)) {
        row.bounds = bounds;
    }
}

pub(crate) struct CueSources<'a> {
    pub presets: &'a BTreeMap<String, Preset>,
    pub chapter: Option<&'a ChapterCue>,
    pub line: &'a [Marker],
    pub paths: &'a BTreeMap<String, Vec<crate::path::Contour>>,
}

struct Scheduled<'a> {
    id: &'a str,
    preset: &'a Preset,
    offset: usize,
    inline: bool,
    clock: ClockPlan,
}

pub(crate) fn bind(
    layout: &mut EventLayout,
    CueSources {
        presets,
        chapter,
        line,
        paths,
    }: CueSources<'_>,
    style: &Style,
    [available_from, trigger]: Point,
    bpm: Option<f64>,
    fonts: &[&crate::font::Font],
    [vertical, rtl]: [bool; 2],
) -> Result<Binding, String> {
    let plan = |id, preset: &Preset, inline, trigger| {
        if inline && matches!(preset.factory, Factory::Clock {}) {
            return Err(format!(
                "cue {id}: a timing-only count-in has no inline placement"
            ));
        }
        preset
            .clock
            .plan(bpm, trigger, available_from)
            .map_err(|e| format!("cue {id}: {e}"))
    };
    let mut sources = Vec::new();
    let mut ids = HashSet::new();
    for marker in line {
        marker.validate(layout.projection.size)?;
        let id = marker.id.as_str();
        if !ids.insert(id) {
            return Err(format!("duplicate cue identity {id}"));
        }
        let name = &marker.preset;
        let preset = presets
            .get(name)
            .ok_or_else(|| format!("cue {id}: unknown preset {name:?}"))?;
        let inline = matches!(marker.placement, CuePlacement::Inline);
        if let Some(clock) = plan(id, preset, inline, trigger)? {
            sources.push(Scheduled {
                id,
                preset,
                offset: marker.offset,
                inline,
                clock,
            });
        }
    }
    let line_start = sources
        .iter()
        .map(|cue| cue.clock.lifetime[0])
        .min_by(f64::total_cmp);
    let mut sequential = false;
    let mut lyric_entrance = None;
    if let Some(chapter) = chapter {
        let inline = matches!(chapter.placement, CuePlacement::Inline);
        let preset = &chapter.preset;
        if line_start.is_some() && preset.clock.end_offset > 0. {
            return Err("chapter count-in ends after the line count-in starts".into());
        }
        if let Some(clock) = plan("chapter", preset, inline, line_start.unwrap_or(trigger))? {
            if ids.contains("chapter") {
                return Err("duplicate cue identity chapter".into());
            }
            sequential = line_start.is_some();
            lyric_entrance = chapter.start_with_cue.then_some(clock.lifetime[0]);
            sources.insert(
                0,
                Scheduled {
                    id: "chapter",
                    preset,
                    offset: 0,
                    inline,
                    clock,
                },
            );
        }
    }
    if sources.is_empty() {
        return Ok(Binding::default());
    }
    sources.sort_by_key(|cue| cue.offset);
    let mut cues = Vec::new();
    let mut clocks = Vec::new();
    let mut slots = Vec::new();
    let mut edges = Vec::new();
    let mut inline = Vec::new();
    let mut changes = Vec::new();
    for Scheduled {
        id,
        preset,
        offset,
        inline: in_flow,
        clock,
    } in sources
    {
        clocks.push(CountIn {
            id: id.into(),
            boundaries: clock.steps.clone(),
        });
        if matches!(preset.factory, Factory::Clock {}) {
            continue;
        }
        let mut cue = preset
            .create(id, style, fonts, clock, paths)
            .map_err(|e| format!("cue {id}: {e}"))?;
        let gap = preset.gap.unwrap_or(style.size / 8.);
        let index = cues.len();
        if in_flow {
            inline.push(index);
        } else if let Some(edge) = preset.line_edge {
            edges.push((index, (edge, cue.size, gap)));
        }
        cue.inline = in_flow;
        cue.attached = in_flow || preset.line_edge.is_some();
        cue.chapter_lead_in = sequential && id == "chapter" && lyric_entrance.is_none();
        cue.preview = !sequential;
        slots.push(Slot {
            offset,
            size: cue.size,
            gap,
            ink_center_y: cue.ink_center_y,
            position: (!in_flow).then_some(cue.position),
        });
        let distance = (if vertical { cue.size[1] } else { cue.size[0] }) + gap;
        changes.push((!preset.keep_space && in_flow).then_some([
            cue.lifetime[1],
            if vertical {
                0.
            } else if rtl {
                -distance
            } else {
                distance
            },
            if vertical { distance } else { 0. },
        ]));
        cues.push(cue);
    }
    if cues.is_empty() {
        return Ok(Binding {
            clocks,
            lyric_entrance,
            ..Binding::default()
        });
    }
    let plan = Layout {
        length: layout.projection.size,
        bounds: layout.body.bounds,
        glyphs: layout
            .body
            .cells
            .iter()
            .map(|c| Host {
                start: c.start,
                end: c.end,
                bounds: c.bounds,
                ink: c.ink,
            })
            .collect(),
        cues: slots,
        readings: layout
            .readings
            .iter()
            .map(|r| layout.range(r.unit))
            .collect(),
        vertical,
        right_to_left: rtl,
    }
    .plan()?;
    for (cue, p) in cues.iter_mut().zip(plan.positions) {
        cue.position = p;
    }
    let mut earlier = Vec::new();
    for &i in &inline {
        cues[i].releases = earlier.clone();
        earlier.extend(changes[i]);
    }
    let mut glyph_releases = Vec::new();
    let mut shift = |cell: &mut PlacedCell, p: Point, refs: &[(usize, f64)]| {
        move_cell(cell, p);
        glyph_releases.resize_with(glyph_releases.len().max(cell.slot + 1), Vec::new);
        glyph_releases[cell.slot] = refs
            .iter()
            .filter_map(|&(i, w)| changes[i].map(|[t, x, y]| [t, x * w, y * w]))
            .collect();
    };
    let lyric_width = (!inline.is_empty()).then_some(layout.bounds[2]);
    for (cell, (p, rs)) in layout.body.cells.iter_mut().zip(plan.body) {
        shift(cell, p, &rs);
    }
    measure(&mut layout.body);
    for (r, (p, rs)) in layout.readings.iter_mut().zip(plan.readings) {
        for cell in &mut r.row.cells {
            shift(cell, p, &rs);
        }
        measure(&mut r.row);
    }
    let row = union(
        std::iter::once(layout.body.bounds).chain(layout.readings.iter().map(|r| r.row.bounds)),
    )
    .unwrap();
    let obstacles = layout
        .body
        .cells
        .iter()
        .chain(layout.readings.iter().flat_map(|r| &r.row.cells))
        .map(|c| c.bounds)
        .collect();
    let boxes = inline
        .iter()
        .map(|&i| {
            let c = &cues[i];
            [c.position[0], c.position[1], c.size[0], c.size[1]]
        })
        .collect();
    let placed = reservation::Row {
        bounds: row,
        obstacles,
        inline: boxes,
        edges: edges.iter().map(|e| e.1).collect(),
        right_to_left: rtl,
    }
    .place()?;
    for ((i, _), p) in edges.into_iter().zip(placed.1) {
        cues[i].position = p;
    }
    layout.bounds = placed.0;
    layout.row_metrics = if vertical {
        [layout.bounds[1], 0., layout.bounds[3], 0.]
    } else {
        crate::row_layout::metrics::reserve(
            layout.row_metrics,
            [layout.bounds[1], layout.bounds[3]],
        )
    };
    Ok(Binding {
        cues,
        clocks,
        glyph_releases,
        lyric_width,
        lyric_entrance,
    })
}
