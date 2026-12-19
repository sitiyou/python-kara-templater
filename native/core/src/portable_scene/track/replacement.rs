//! Time-local text substitutions on an already allocated lyric row.
use super::{
    selection::{Clock, Span, Target},
    Draw, Error, Font, Role, TrackLayout, TrackLine,
};
use crate::portable_scene::{
    layers::Layer,
    shapes::{Appearance, Shape, Source, Text},
    Motion,
};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum At {
    Onset,
    Release,
    Display,
}
#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Layout {
    Slot,
    Reflow,
}
#[derive(Deserialize)]
struct CustomBrush {
    #[serde(flatten)]
    appearance: Rc<Appearance>,
    opacity: f64,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Replacement {
    relative_to: Option<Span>,
    span: Span,
    text: String,
    at: At,
    offset: f64,
    duration: Option<f64>,
    layout: Layout,
    #[serde(default)]
    reflow_duration: f64,
    motion: Option<Motion>,
    brush: Option<Rc<CustomBrush>>,
    #[serde(default)]
    materials: Vec<Rc<crate::material::Clip>>,
}
struct Edit {
    range: [usize; 2],
    window: [f64; 2],
    delta: f64,
    reflow_duration: f64,
    host: usize,
    center: [f64; 2],
    scale: f64,
    text: String,
    layers: Vec<Rc<Layer>>,
    brush: Option<Rc<CustomBrush>>,
    materials: Vec<Rc<crate::material::Clip>>,
}
#[derive(Clone, Copy)]
struct Shift {
    delta: f64,
    duration: f64,
}

#[derive(Clone, Copy)]
struct Change {
    window: [f64; 2],
    shift: Option<Shift>,
}

#[derive(Default)]
pub(super) struct Edits {
    by_line: HashMap<usize, Vec<Edit>>,
    changes: HashMap<(usize, usize), Vec<Change>>,
}
impl Edits {
    pub fn prepare(
        specs: &[Replacement],
        plan: &TrackLayout,
        body: &Role,
        fonts: &[&Font],
    ) -> Result<Self, Error> {
        let mut result = Self::default();
        if specs.is_empty() {
            return Ok(result);
        }
        if plan.vertical || plan.rtl {
            return Err("text replacement requires a horizontal left-to-right track".into());
        }
        let faces: Vec<_> = body.fonts.iter().map(|&i| fonts[i]).collect();
        for spec in specs {
            if spec.duration.is_some_and(|d| d <= 0.) {
                return Err("replacement duration must be positive".into());
            }
            if spec.reflow_duration < 0.
                || (spec.reflow_duration > 0. && matches!(spec.layout, Layout::Slot))
            {
                return Err("reflow duration requires reflow layout and cannot be negative".into());
            }
            let mut matched = false;
            for line in plan.lines.iter().filter(|l| spec.span.matches(l)) {
                matched = true;
                let layout = &line.layout;
                for range in spec.span.ranges(layout, &Target::Both)? {
                    let slots =
                        spec.span
                            .select_range(layout, &Target::Both, &Clock::Span, range)?;
                    let (host, clock) = slots[0];
                    let clock = spec
                        .relative_to
                        .as_ref()
                        .map(|s| s.singing(line))
                        .transpose()?
                        .unwrap_or(clock);
                    let origin = match spec.at {
                        At::Onset => clock[0],
                        At::Release => clock[1],
                        At::Display => line.display[0],
                    } + spec.offset;
                    let window = [
                        origin.max(line.display[0]),
                        spec.duration
                            .map_or(line.display[1], |d| origin + d)
                            .min(line.display[1]),
                    ];
                    if window[0] >= window[1] {
                        continue;
                    }
                    let row = result.by_line.entry(line.record).or_default();
                    if row
                        .iter()
                        .any(|e| overlaps(range, e.range) && overlaps(window, e.window))
                    {
                        return Err(Error::Message(format!(
                            "overlapping text replacements on {} at {:?}",
                            line.id, range
                        )));
                    }
                    let mut left = f64::INFINITY;
                    let mut right = f64::NEG_INFINITY;
                    for (slot, _) in &slots {
                        if let Some(c) = layout.body.cells.get(*slot) {
                            left = left.min(c.bounds[0]);
                            right = right.max(c.bounds[0] + c.bounds[2]);
                        }
                        result
                            .changes
                            .entry((line.record, *slot))
                            .or_default()
                            .push(Change {
                                window,
                                shift: None,
                            });
                    }
                    let style = &body.style;
                    let [width, height, descent, _] = if spec.text.is_empty() {
                        [0.; 4]
                    } else {
                        let flags = u32::from(style.palt)
                            | u32::from(style.italic) << 3
                            | u32::from(style.bold) << 6;
                        crate::font::lyric_clusters(&faces, &spec.text, style.options(), flags, Some(0.))
                            .map_err(Error::Message)?
                            .0
                    };
                    let width_placed = if matches!(spec.layout, Layout::Slot) {
                        right - left
                    } else {
                        width
                    };
                    let delta = width_placed - (right - left);
                    if delta != 0. {
                        let shift = Change {
                            window,
                            shift: Some(Shift {
                                delta,
                                duration: spec.reflow_duration,
                            }),
                        };
                        let suffix = layout
                            .body
                            .cells
                            .iter()
                            .filter(|c| c.start >= range[1])
                            .chain(
                                layout
                                    .readings
                                    .iter()
                                    .filter(|r| layout.range(r.unit)[0] >= range[1])
                                    .flat_map(|r| &r.row.cells),
                            );
                        for c in suffix {
                            result
                                .changes
                                .entry((line.record, c.slot))
                                .or_default()
                                .push(shift);
                        }
                    }
                    row.push(Edit {
                        range,
                        window,
                        delta,
                        reflow_duration: spec.reflow_duration,
                        host,
                        center: [
                            line.position[0] + left + width_placed / 2.,
                            line.position[1] + layout.body.cells[host].baseline + descent
                                - height / 2.,
                        ],
                        scale: if width > 0. { width_placed / width } else { 1. },
                        text: spec.text.clone(),
                        brush: spec.brush.clone(),
                        materials: spec.materials.clone(),
                        layers: spec
                            .motion
                            .as_ref()
                            .map(|m| Layer::at_lyric(m, [origin, window[1]]))
                            .transpose()?
                            .unwrap_or_default(),
                    });
                }
            }
            if !matched {
                return Err(Error::Message(format!(
                    "unknown replacement line: {:?}",
                    spec.span.line
                )));
            }
        }
        Ok(result)
    }
    pub fn draw(&self, line: &TrackLine, role: &Role, face: bool, out: &mut Vec<Draw>) {
        let Some(edits) = self.by_line.get(&line.record) else {
            return;
        };
        for edit in edits
            .iter()
            .filter(|e| !e.text.is_empty() && (face || e.brush.is_none()))
        {
            let host = &line.layout.body.cells[edit.host];
            let (brush, gradient) = role.face_paint(host, line, role.after.is_none());
            let mut draw = role.draw_rules(host, line, edit.window, brush, &[], false);
            draw.lyric_cell = None;
            let paint = if let Some(custom) = &edit.brush {
                draw.opacity = custom.opacity;
                custom.appearance.clone()
            } else {
                draw.gradient = gradient;
                brush.appearance(line.transitions.scale_border).into()
            };
            draw.transform = [1., 0., 0., 1., edit.center[0], edit.center[1]];
            let style = &role.style;
            draw.shape = Some(Rc::new(Shape {
                paint,
                source: Source::Text(Text {
                    fonts: Some(role.fonts.clone()),
                    font: None,
                    value: edit.text.clone(),
                    size: style.size,
                    scale_x: style.scale_x * edit.scale,
                    scale_y: style.scale_y,
                    alignment: 5,
                    spacing: style.spacing,
                    italic: style.italic,
                    bold: style.bold,
                    palt: style.palt,
                }),
            }));
            if !edit.layers.is_empty() {
                let Motion::Layers { layers } =
                    draw.motion.get_or_insert(Motion::Layers { layers: vec![] })
                else {
                    unreachable!()
                };
                layers.extend_from_slice(&edit.layers);
            }
            if face {
                draw.materials.extend(edit.materials.iter().cloned());
            }
            let preceding: Vec<_> = edits
                .iter()
                .filter(|e| {
                    e.range[1] <= edit.range[0] && e.delta != 0. && overlaps(e.window, edit.window)
                })
                .map(|e| Change {
                    window: e.window,
                    shift: Some(Shift {
                        delta: e.delta,
                        duration: e.reflow_duration,
                    }),
                })
                .collect();
            split(draw, &preceding, out);
        }
    }
    pub fn apply(&self, draws: &mut Vec<Draw>) {
        if self.changes.is_empty() {
            return;
        }
        let input = std::mem::take(draws);
        draws.reserve(input.len());
        for d in input {
            match d.lyric_cell.and_then(|(r, s, _)| self.changes.get(&(r, s))) {
                Some(changes) => split(d, changes, draws),
                None => draws.push(d),
            }
        }
    }
}
fn overlaps<T: PartialOrd>(a: [T; 2], b: [T; 2]) -> bool {
    a[0] < b[1] && b[0] < a[1]
}
fn split(draw: Draw, changes: &[Change], out: &mut Vec<Draw>) {
    let mut window = draw.ancestry.visible.unwrap_or([draw.first, draw.stop]);
    window = [window[0].max(draw.first), window[1].min(draw.stop)];
    if !changes.iter().any(|c| overlaps(window, c.window)) {
        out.push(draw);
        return;
    }
    let mut cuts = vec![window[0], window[1]];
    for c in changes {
        cuts.extend(
            c.window
                .into_iter()
                .filter(|&t| t > window[0] && t < window[1]),
        );
        if let Some(shift) = c.shift {
            let settled = c.window[0] + shift.duration;
            if settled > window[0].max(c.window[0]) && settled < window[1].min(c.window[1]) {
                cuts.push(settled);
            }
        }
    }
    cuts.sort_by(f64::total_cmp);
    cuts.dedup();
    for w in cuts.windows(2) {
        let active = changes
            .iter()
            .filter(|c| c.window[0] <= w[0] && w[0] < c.window[1]);
        if active.clone().any(|c| c.shift.is_none()) {
            continue;
        }
        let mut part = draw.clone();
        part.ancestry.visible = Some([w[0], w[1]]);
        let mut reflow = Vec::new();
        for c in active {
            let shift = c.shift.unwrap();
            if w[0] >= c.window[0] + shift.duration {
                part.transform[4] += shift.delta;
            } else {
                reflow.push(Layer::reflow(c.window[0], shift.duration, shift.delta));
            }
        }
        if !reflow.is_empty() {
            let Motion::Layers { layers } =
                part.motion.get_or_insert(Motion::Layers { layers: vec![] })
            else {
                unreachable!()
            };
            // Put the animated displacement outside the glyph's scale and
            // rotation, in the same coordinate space as the settled offset.
            let [a, b, c, d, x, y] = part.transform;
            if [a, b, c, d] != [1., 0., 0., 1.] {
                layers.insert(0, Layer::fixed([a, b, c, d, 0., 0.]));
                part.transform = [1., 0., 0., 1., x, y];
            }
            layers.splice(0..0, reflow.into_iter().rev());
        }
        out.push(part);
    }
}
