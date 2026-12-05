//! Compile a paginated timed ASS track with template-selected text paint.
pub(super) mod anchor;
mod cues;
mod effects;
mod gradient;
pub(super) mod morph;
mod ornaments;
mod paint;
mod pulse;
mod replacement;
mod scanline;
pub(super) mod selection;
mod wipe;
use super::shapes::{Source, Text};
use super::{compile, response, white, Draw, Error, Font, Scene, Shape};
use crate::highlights::paint::{opaque, Glow, Paint, Rim};
use crate::pages::source::{Track, TrackLayout, TrackLine};
use crate::ruby_layout::source::{PlacedCell, Style};
use paint::Brush;
use serde::Deserialize;
use std::slice;

fn reject_legacy_accents<'de, D: serde::Deserializer<'de>>(_: D) -> Result<(), D::Error> {
    Err(serde::de::Error::custom(
        "kara-templater 2.2: replace output.sungAccents with output.effects and a lyric span",
    ))
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Output {
    #[serde(default)]
    start: f64,
    end: Option<f64>,
    #[serde(default)]
    source_fps: f64,
    max_bytes: Option<usize>,
    #[serde(default)]
    overlay: bool,
    #[serde(default = "white")]
    color: u32,
    ruby_color: Option<u32>,
    shine: Option<u32>,
    #[serde(default)]
    stroke_flash: bool,
    #[serde(default)]
    outline_color: u32,
    ruby_outline_color: Option<u32>,
    #[serde(default)]
    blur: f64,
    #[serde(default)]
    shadow: [f64; 2],
    ruby_shadow: Option<[f64; 2]>,
    #[serde(default)]
    shadow_color: u32,
    gradient: Option<gradient::Settings>,
    after_gradient: Option<gradient::Settings>,
    highlight: Option<Highlight>,
    #[serde(default)]
    effects: Vec<effects::Effect>,
    #[serde(
        default,
        rename = "sungAccents",
        deserialize_with = "reject_legacy_accents"
    )]
    _legacy_accents: (),
    #[serde(default)]
    replacements: Vec<replacement::Replacement>,
    #[serde(skip)]
    bindings: effects::Bindings,
    glow: Option<Glow>,
    secondary_outline: Option<Rim>,
    after_secondary_outline: Option<Rim>,
    after_glow: Option<Glow>,
    #[serde(default = "super::yes")]
    blend_glow: bool,
}
#[derive(Deserialize)]
#[serde(
    tag = "type",
    rename_all = "camelCase",
    rename_all_fields = "camelCase"
)]
enum Highlight {
    Switch {
        color: u32,
        ruby_color: Option<u32>,
        outline_color: Option<u32>,
        ruby_outline_color: Option<u32>,
    },
    Wipe(Box<wipe::Wipe>),
}
#[derive(Deserialize)]
pub(super) struct Input {
    #[serde(flatten)]
    track: Track,
    output: Output,
}

#[derive(Clone)]
struct Role {
    style: Style,
    fonts: Vec<usize>,
    base: Brush,
    after: Option<Brush>,
    margin: f64,
    feather: f64,
    blend: bool,
    scanline: bool,
    gradients: gradient::Paints,
    accents: paint::Accents,
}
fn cell_placement(
    cell: &PlacedCell,
    line: &TrackLine,
    style: &Style,
    glyph: &[crate::transitions::preset::Playback],
    cues: bool,
) -> ([f64; 6], Vec<std::rc::Rc<super::layers::Layer>>) {
    let [sx, sy] = cell.scale(style);
    let pose = crate::affine::State::from([
        line.position[0] + cell.position[0],
        line.position[1] + cell.position[1],
        sx,
        sy,
        0.,
        0.,
        cell.rotation,
        1.,
    ])
    .matrix();
    let transform = [pose.a, pose.b, pose.c, pose.d, pose.x, pose.y];
    let local = cues.then(|| line.transitions.local(cell.slot)).flatten();
    let pivot = local
        .and_then(|v| v.pivot)
        .or_else(|| glyph.first().and_then(|rule| rule.pivot));
    let mut layers = Vec::new();
    layers.extend(super::layers::Layer::transitions(
        line.transitions.line.iter(),
        [0., 0.],
        [1., 1.],
        0.,
    ));
    if let Some(local) = local {
        layers.extend_from_slice(&local.layers);
    }
    let transform = if let Some([x, y]) = pivot {
        layers.push(super::layers::Layer::glyph_pose(
            glyph,
            [cell.position[0] - x, cell.position[1] - y],
            [sx, sy],
            cell.rotation,
        ));
        [1., 0., 0., 1., line.position[0] + x, line.position[1] + y]
    } else {
        layers.extend(super::layers::Layer::transitions(
            glyph.iter(),
            [0., 0.],
            [1., 1.],
            0.,
        ));
        transform
    };
    let transform = if let Some(releases) = line
        .cue_plan
        .glyph_releases
        .get(cell.slot)
        .filter(|r| cues && !r.is_empty())
    {
        let (scale, rotation) = if pivot.is_some() {
            ([1., 1.], 0.)
        } else {
            ([sx, sy], cell.rotation)
        };
        if let Some(layer) = super::layers::Layer::cue(releases, &[], 0., scale, rotation) {
            layers.insert(0, layer);
        }
        [1., 0., 0., 1., transform[4], transform[5]]
    } else {
        transform
    };
    (transform, layers)
}

impl Role {
    fn append(
        &self,
        cell: &PlacedCell,
        line: &TrackLine,
        onset: Option<f64>,
        draws: &mut Vec<Draw>,
    ) {
        if let (Some(_), Some(time)) = (self.after, onset) {
            let [first, stop] = line.display;
            if first < time {
                draws.push(self.face_draw(cell, line, [first, time.min(stop)], true));
            }
            if let Some(t) = line.underpaint(cell) {
                let from = first.max(time).max(t);
                if from < stop {
                    draws.push(self.face_draw(cell, line, [from, stop], true));
                }
            }
            if time < stop {
                draws.push(self.face_draw(cell, line, [time.max(first), stop], false));
            }
        } else {
            draws.push(self.face_draw(cell, line, line.display, true));
        }
    }
    fn face_draw(
        &self,
        cell: &PlacedCell,
        line: &TrackLine,
        display: [f64; 2],
        waiting: bool,
    ) -> Draw {
        let (brush, gradient) = self.face_paint(cell, line, waiting);
        let mut draw = self.draw(cell, line, display, brush);
        draw.gradient = gradient;
        draw
    }
    fn draw(&self, cell: &PlacedCell, line: &TrackLine, display: [f64; 2], brush: Brush) -> Draw {
        self.draw_rules(
            cell,
            line,
            display,
            brush,
            line.transitions.glyph(cell.slot),
            true,
        )
    }
    fn draw_rules(
        &self,
        cell: &PlacedCell,
        line: &TrackLine,
        display: [f64; 2],
        brush: Brush,
        glyph: &[crate::transitions::preset::Playback],
        cues: bool,
    ) -> Draw {
        let style = &self.style;
        let (transform, layers) = cell_placement(cell, line, style, glyph, cues);
        Draw {
            _nested: (),
            lyric_cell: Some((line.record, cell.slot, self.scanline && self.base.filled)),
            fragment_clip: None,
            local_paint_keys: None,
            ancestry: Default::default(),
            clock_start: None,
            layer_refs: None,
            layer_stack: None,
            material_refs: None,
            clip_ref: None,
            shape_ref: None,
            band: None,
            sweep: None,
            paint: None,
            first: display[0],
            stop: display[1],
            transform,
            opacity: brush.opacity,
            clip: None,
            gradient: None,
            motion: (!layers.is_empty()).then_some(super::Motion::Layers { layers }),
            materials: Vec::new(),
            planes: Vec::new(),
            shape: Some(
                Shape {
                    source: cell.guide.as_ref().map_or_else(
                        || {
                            Source::Text(Text {
                                fonts: Some(self.fonts.clone()),
                                font: None,
                                value: cell.text.clone(),
                                size: style.size,
                                alignment: 7,
                                scale_x: 100.,
                                scale_y: 100.,
                                spacing: style.spacing,
                                italic: style.italic,
                                bold: style.bold,
                                palt: false,
                            })
                        },
                        |path| Source::Guide(path.clone()),
                    ),
                    paint: brush.appearance(line.transitions.scale_border).into(),
                }
                .into(),
            ),
        }
    }
}
impl Output {
    fn lower(
        mut self,
        mut plan: TrackLayout,
        feathers: [f64; 2],
        font_stacks: [Vec<usize>; 2],
        endpoints: &mut morph::Endpoints,
        external_cues: bool,
        fonts: &[&Font],
    ) -> Result<Scene, Error> {
        let [body_fonts, reading_fonts] = font_stacks;
        if let Some(Highlight::Wipe(w)) = &self.highlight {
            if w.pulse.is_some() && !plan.vertical {
                for line in &mut plan.lines {
                    pulse::schedule(
                        w,
                        line,
                        plan.rtl,
                        plan.studio,
                        &plan.style,
                        &plan.ruby_style,
                    )?;
                }
            }
        }
        let (after, ruby_after, after_outline, ruby_after_outline) = match &self.highlight {
            Some(Highlight::Switch {
                color,
                ruby_color,
                outline_color,
                ruby_outline_color,
            }) => (
                Some(*color),
                Some(ruby_color.unwrap_or(*color)),
                *outline_color,
                ruby_outline_color.or(*outline_color),
            ),
            Some(Highlight::Wipe(w)) => (
                Some(w.color),
                Some(w.ruby_color.unwrap_or(w.color)),
                w.outline_color,
                w.ruby_outline_color.or(w.outline_color),
            ),
            None => (None, None, None, None),
        };
        let glows = [self.glow, self.after_glow.or(self.glow)];
        let rims = [
            self.secondary_outline,
            self.after_secondary_outline.or(self.secondary_outline),
        ];
        let gradients = gradient::Paints::prepare(
            &plan,
            [self.gradient.as_ref(), self.after_gradient.as_ref()],
        )?;
        if self.bindings.needs_refit(&plan) {
            self.bindings = effects::Bindings::prepare(&plan, &self.effects)?;
        }
        let accents = paint::Accents::new(std::mem::take(&mut self.bindings.colors));
        let role =
            |style: &Style, color, outline_color, shadow: [f64; 2], after: Option<u32>, fonts| {
                let base = Brush {
                    color,
                    outline_color,
                    border: style.border,
                    opacity: 1.,
                    filled: true,
                    blur: self.blur,
                    shadow,
                    shadow_color: self.shadow_color,
                };
                let margin = rims
                    .iter()
                    .zip(glows)
                    .map(|(rim, glow)| {
                        Paint {
                            border: style.border,
                            blur: self.blur,
                            shadow_x: shadow[0],
                            opacity: 1.,
                            rim_width: rim.map_or(0., |r| r.width),
                            glow,
                        }
                        .margin()
                    })
                    .fold(0., f64::max);
                Role {
                    style: style.clone(),
                    fonts,
                    feather: 0.,
                    base,
                    after: after.map(|color| Brush { color, ..base }),
                    blend: false,
                    scanline: true,
                    gradients: gradients.clone(),
                    accents: accents.clone(),
                    margin,
                }
            };
        let mut body = role(
            &plan.style,
            self.color,
            self.outline_color,
            self.shadow,
            after,
            body_fonts,
        );
        let mut reading = role(
            &plan.ruby_style,
            self.ruby_color.unwrap_or(self.color),
            self.ruby_outline_color.unwrap_or(self.outline_color),
            self.ruby_shadow.unwrap_or(self.shadow.map(|v| v / 2.)),
            ruby_after,
            reading_fonts,
        );
        for (role, outline) in [
            (&mut body, after_outline),
            (&mut reading, ruby_after_outline),
        ] {
            if let (Some(brush), Some(color)) = (&mut role.after, outline) {
                brush.outline_color = color;
            }
        }
        let rewrites = replacement::Edits::prepare(&self.replacements, &plan, &body, fonts)?;
        endpoints.capture(&plan, [&body, &reading], rims, glows, fonts)?;
        let mut row_endpoints = morph::Endpoints::default();
        let row_links: Vec<_> = plan.morphs.iter()
            .filter(|m| m.window[1] > m.window[0])
            .map(|m| morph::Link { source: m.source.clone(), target: m.target.clone() })
            .collect();
        for link in &row_links {
            row_endpoints.request(link);
        }
        row_endpoints.capture(&plan, [&body, &reading], rims, glows, fonts)?;
        let mut bands = Vec::new();
        if let Some(Highlight::Wipe(w)) = &self.highlight {
            [body.feather, reading.feather] = feathers;
            if let Some(settings) = w.scanline.as_ref().filter(|_| !plan.vertical) {
                for line in &plan.lines {
                    bands.push(scanline::prepare(w, settings, line, &plan, rims, feathers)?);
                }
            }
        }
        let mut layers = Vec::new();
        if glows.iter().flatten().any(|g| g.opacity > 0.) {
            layers.push((
                body.glow(glows[0], glows[1], self.blend_glow),
                reading.glow(glows[0], glows[1], self.blend_glow),
            ));
        }
        if rims.iter().flatten().any(|r| r.width > 0.) {
            layers.push((
                body.secondary(rims[0], rims[1]),
                reading.secondary(rims[0], rims[1]),
            ));
        }
        layers.push((body, reading));
        // Echoes immediately follow their base glyph in author order and share
        // the top backing layer with the secondary outline (or lone halo).
        let shine = self
            .shine
            .unwrap_or_else(|| ornaments::shine(after.unwrap_or(self.color)));
        let backing = layers.len().saturating_sub(2);
        let face = &layers.last().unwrap().0;
        let mut decorations = plan
            .lines
            .iter()
            .enumerate()
            .map(|(i, line)| ornaments::row(face, line, bands.get(i), shine, fonts))
            .collect::<Result<Vec<_>, _>>()?;
        let mut draws = Vec::new();
        let mut palettes = super::band::ScanlinePalettes::default();
        let mut stars = Vec::new();
        for (index, line) in plan.lines.iter_mut().enumerate() {
            let phases = line
                .schedule
                .fitted_phases([line.occupancy.start, line.occupancy.end], line.display);
            if let Some(preset) = plan.particle_preset.as_ref().filter(|_| phases.active()) {
                line.particles.extend(preset.flights(
                    &line.layout,
                    &plan.style,
                    index,
                    line.display,
                    phases,
                    true,
                )?);
                line.particles.sort_by_key(|p| (p.slot, p.timed));
            }
            let outer = super::layers::Layer::transitions(
                line.transitions.line.iter(),
                [0.; 2],
                [1.; 2],
                0.,
            );
            for flight in std::mem::take(&mut line.particles) {
                let ring = flight.plan.sprite == "ripple";
                let Some(mut draw) = super::particle::emission(
                    flight.birth,
                    flight.position,
                    flight.color.unwrap_or(after.unwrap_or(self.color)),
                    flight.plan,
                    (!flight.timed).then_some(line.display),
                ) else {
                    continue;
                };
                draw.first = draw.first.max(line.display[0]);
                draw.stop = draw.stop.min(line.display[1]);
                if draw.stop <= draw.first {
                    continue;
                }
                draw.transform[4..].copy_from_slice(&line.position);
                if let (Some(parent), Some(super::Motion::Layers { layers })) =
                    (&outer, &mut draw.motion)
                {
                    layers.insert(0, parent.clone());
                }
                if ring {
                    draws.push(draw);
                } else {
                    stars.push(draw);
                }
            }
        }
        if layers.len() == 1 {
            for row in &mut decorations {
                draws.extend(std::mem::take(row).into_iter().flatten());
            }
        }
        let mut stop: f64 = 0.;
        for (layer, (body, reading)) in layers.iter().enumerate() {
            let rim = !body.base.filled;
            for (index, line) in plan.lines.iter().enumerate() {
                if !external_cues
                    && line.cue_plan.empty()
                    && line
                        .layout
                        .cues
                        .as_array()
                        .is_some_and(|markers| !markers.is_empty())
                {
                    return Err(
                        "source track cue markers require a template to supply their visuals"
                            .into(),
                    );
                }
                rewrites.draw(line, body, layer + 1 == layers.len(), &mut draws);
                stop = stop.max(line.display[1]);
                let copies = if layer == backing {
                    decorations[index].as_mut_slice()
                } else {
                    &mut []
                };
                if let Some(Highlight::Wipe(wipe)) = &self.highlight {
                    wipe.line(
                        &plan,
                        line,
                        [body, reading],
                        bands.get(index),
                        copies,
                        &mut draws,
                    )?;
                    continue;
                }
                let mut cells = line.layout.body.cells.iter().peekable();
                let mut readings = line.layout.readings.iter().peekable();
                for (unit, clock) in line.layout.clocks.iter().enumerate() {
                    let onset = clock.timing.first().map(|span| span[0]);
                    while let Some(cell) = cells.next_if(|c| c.unit == Some(unit)) {
                        if let Some(ink) = copies.get_mut(cell.slot) {
                            draws.append(ink);
                        }
                        body.append(cell, line, onset, &mut draws);
                    }
                    while let Some(row) = readings.next_if(|r| r.unit == unit) {
                        let start = if clock.timing.len() > 1 {
                            Some(line.layout.segment_start(unit, row.segment))
                        } else {
                            onset
                        };
                        for cell in &row.row.cells {
                            reading.append(cell, line, start, &mut draws);
                        }
                    }
                }
            }
            if rim {
                for (line, bands) in plan.lines.iter().zip(&bands) {
                    if !bands.overlay_above_faces() {
                        bands.overlays(line, body, reading, true, &mut palettes, &mut draws);
                    }
                }
            }
        }
        // A translucent shader overlay keeps the source rim's layer offset
        // above the ordinary faces. Solid strips below the faces use their own layer.
        if let Some((body, reading)) = layers.iter().find(|(body, _)| !body.base.filled) {
            for (line, bands) in plan.lines.iter().zip(&bands) {
                if bands.overlay_above_faces() {
                    bands.overlays(line, body, reading, true, &mut palettes, &mut draws);
                }
            }
        }
        let (body, reading) = layers.last().unwrap();
        for (index, line) in plan.lines.iter().enumerate() {
            if let Some(band) = bands.get(index) {
                band.overlays(line, body, reading, false, &mut palettes, &mut draws);
            }
            if self.stroke_flash && !plan.vertical {
                ornaments::flashes(body, line, shine, fonts, &mut draws)?;
            }
        }
        for line in &plan.lines {
            for cue in &line.cue_plan.cues {
                stop = stop.max(cue.lifetime[1]);
                for (index, (role, _)) in layers.iter().enumerate() {
                    let face = index + 1 == layers.len();
                    cues::append(
                        line, cue, role, face,
                        [self.gradient.as_ref(), self.after_gradient.as_ref()],
                        &mut draws,
                    )?;
                }
            }
        }
        for link in &row_links {
            draws.extend(row_endpoints.transition(link)?);
        }
        draws.extend(stars);
        draws.retain(|draw| draw.opacity > 0.);
        let mut materials = std::collections::BTreeMap::new();
        for clip in draws.iter().flat_map(|d| &d.materials) {
            let name = clip.program();
            if !materials.contains_key(name) {
                let definition = match name {
                    crate::material::GLOW_MIX => crate::material::Definition::glow_mix(),
                    crate::material::SCANLINE => crate::material::Definition::scanline(),
                    _ => return Err("unknown track material".into()),
                };
                materials.insert(name.to_owned(), definition);
            }
        }
        self.bindings.apply(&mut draws);
        rewrites.apply(&mut draws);
        Ok(Scene {
            width: plan.width,
            height: plan.height,
            start: self.start,
            end: Some(self.end.unwrap_or(stop)),
            source_fps: self.source_fps,
            max_bytes: self.max_bytes,
            overlay: self.overlay,
            reconcile_tracks: false,
            definitions: Default::default(),
            materials,
            motions: Default::default(),
            motion_layers: Vec::new(),
            packed_paths: Vec::new(),
            packed_clip_keys: Vec::new(),
            packed_shape_draw_bytes: 0,
            packed_paint_key_bytes: 0,
            packed_motion_layer_bytes: 0,
            packed_vector_shape_bytes: 0,
            paint_keys: Vec::new(),
            paths: Default::default(),
            draws,
        })
    }
}

pub(super) struct Prepared {
    pub plan: TrackLayout,
    feathers: [f64; 2],
    output: Output,
    body_fonts: Vec<usize>,
    reading_fonts: Vec<usize>,
}
impl Prepared {
    pub fn lower(
        self,
        external_cues: bool,
        fonts: &[&Font],
        endpoints: &mut morph::Endpoints,
    ) -> Result<Scene, Error> {
        self.output.lower(
            self.plan,
            self.feathers,
            [self.body_fonts, self.reading_fonts],
            endpoints,
            external_cues,
            fonts,
        )
    }
}
impl Input {
    pub(super) fn prepare(
        mut self,
        fonts: &[&Font],
        body_indices: Vec<usize>,
        ruby_indices: Vec<usize>,
    ) -> Result<Prepared, Error> {
        if body_indices.is_empty() {
            return Err("invalid source font stack".into());
        }
        let reading_indices = if ruby_indices.is_empty() {
            body_indices.clone()
        } else {
            ruby_indices
        };
        let select = |indices: &[usize]| -> Result<Vec<&Font>, Error> {
            indices
                .iter()
                .map(|&i| {
                    fonts
                        .get(i)
                        .copied()
                        .ok_or_else(|| "invalid source font index".into())
                })
                .collect()
        };
        let body = select(&body_indices)?;
        let reading = select(&reading_indices)?;
        let rims = [
            self.output.secondary_outline,
            self.output.after_secondary_outline,
        ];
        let glows = [self.output.glow, self.output.after_glow];
        if rims.iter().flatten().any(|r| r.width < 0.)
            || glows
                .iter()
                .flatten()
                .any(|g| g.blur < 0. || g.border < 0. || !(0. ..=1.).contains(&g.opacity))
        {
            return Err("invalid secondary outline width or glow".into());
        }
        let shadow_extent = self.output.shadow[0].abs().max(self.output.shadow[1].abs());
        let cue_clip_pad = glows
            .iter()
            .flatten()
            .filter(|g| g.opacity > 0.)
            .map(|g| g.border + 4. * g.blur)
            .fold(4. * self.output.blur + shadow_extent, f64::max);
        self.track.reserve_strokes(
            rims.iter().flatten().map(|r| r.width).fold(0., f64::max),
            glows
                .iter()
                .flatten()
                .filter(|g| g.blur == 0. && g.opacity > 0.)
                .map(|g| g.border)
                .fold(0., f64::max),
            cue_clip_pad,
        )?;
        let wipe = match &mut self.output.highlight {
            Some(Highlight::Wipe(w)) => {
                if w.curve_level > 5 {
                    return Err("zoom pulse curve level must be between 0 and 5".into());
                }
                self.track.zoom = matches!(w.pulse, Some(pulse::Preset::Zoom));
                w.reverse = w
                    .direction_override
                    .unwrap_or_else(|| self.track.reverse_wipe());
                if w.edge_duration < 0. {
                    return Err("negative wipe edge duration".into());
                }
                if w.reading_units {
                    self.track.reading_wipes(w.reverse);
                }
                Some(&**w)
            }
            _ => None,
        };
        let plan = self
            .track
            .prepare(&body, &reading, |layout, t| {
                wipe.map_or(t, |w| w.reserve(layout, t))
            })
            .map_err(Error::Message)?;
        let feathers = wipe.map_or(Ok([0.; 2]), |w| w.feathers(&plan))?;
        self.output.bindings = effects::Bindings::prepare(&plan, &self.output.effects)?;
        Ok(Prepared {
            plan,
            feathers,
            output: self.output,
            body_fonts: body_indices,
            reading_fonts: reading_indices,
        })
    }
}

/// # Safety
/// Input spans len UTF-8 JSON bytes. The supplied font handles remain live until return.
/// Free the status-prefixed Hook bytes with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_export_ass_track(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    faces: *const &Font,
    count: usize,
    body_count: usize,
) -> *mut u8 {
    let result = (|| {
        let input: Input = serde_json::from_slice(slice::from_raw_parts(ptr, len))
            .map_err(|e| Error::Message(e.to_string()))?;
        if body_count == 0 || body_count > count {
            return Err("invalid source font stack".into());
        }
        let fonts = slice::from_raw_parts(faces, count);
        let scene = input
            .prepare(
                fonts,
                (0..body_count).collect(),
                (body_count..count).collect(),
            )?
            .lower(false, fonts, &mut Default::default())?;
        compile(
            &scene,
            &[],
            fonts,
            super::Output::Hook(None),
            &Default::default(),
            None,
        )
    })();
    response(result, &mut *out)
}
