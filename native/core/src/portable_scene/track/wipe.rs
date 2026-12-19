//! Project a lyric unit's note intervals onto each body or reading glyph.
use super::{
    Draw, Error, Font, Role, TrackLayout, TrackLine, local_wipes,
    paint::Brush,
    stipple_dissolve,
    stipple_emission::{Sweep, glyph_raster},
    stipple_wake,
};
use crate::parameters::Parameter;
use crate::{
    clips::WipePath,
    ruby_layout::source::{Clock, EventLayout, PlacedCell, PlacedRow},
    text_bounds::{
        self, Cell,
        arrival::{Arrival, crossings},
    },
};
use serde::Deserialize;

fn shoulder() -> f64 {
    0.02
}
fn one_level() -> u32 {
    1
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Pacing {
    #[default]
    Continuous,
    Notes,
    Readings,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Wipe {
    pub color: u32,
    pub ruby_color: Option<u32>,
    pub outline_color: Option<u32>,
    pub ruby_outline_color: Option<u32>,
    #[serde(default)]
    pub feather: Parameter,
    pub ruby_feather: Option<Parameter>,
    pub front_color: Option<u32>,
    #[serde(rename = "reverse")]
    pub direction_override: Option<bool>,
    #[serde(skip)]
    pub reverse: bool,
    #[serde(default)]
    pub pacing: Pacing,
    #[serde(default = "shoulder")]
    pub edge_duration: f64,
    pub angle: Option<f64>,
    pub pulse: Option<super::pulse::Preset>,
    #[serde(default = "one_level")]
    pub curve_level: u32,
    pub scanline: Option<super::scanline::Settings>,
    pub wake: Option<super::stipple_wake::Wake>,
    pub dissolve: Option<super::stipple_dissolve::Dissolve>,
}
impl Wipe {
    pub(super) fn feathers(&self, plan: &TrackLayout) -> Result<[f64; 2], Error> {
        let widths = [
            self.feather
                .pixels(plan.style.size, plan.height)
                .map_err(Error::Message)?,
            self.ruby_feather
                .as_ref()
                .unwrap_or(&self.feather)
                .pixels(plan.ruby_style.size, plan.height)
                .map_err(Error::Message)?,
        ];
        if widths.iter().any(|&w| w < 0.) {
            return Err("negative wipe feather width".into());
        }
        Ok(widths)
    }
    pub(super) fn parts<'a>(&self, c: &'a Clock) -> &'a [[f64; 4]] {
        c.parts(matches!(self.pacing, Pacing::Readings))
    }
    pub fn reserve(&self, layout: &EventLayout, timing: [f64; 2]) -> [f64; 2] {
        let mut targets = Vec::new();
        let mut passes = Vec::new();
        for cell in &layout.body.cells {
            if !cell.text.chars().all(crate::ass::whitespace) {
                targets.push([cell.unit.unwrap() as f64, 0.]);
            }
        }
        for (unit, c) in layout.clocks.iter().enumerate() {
            let parts = self.parts(c);
            let edge = if parts.len() == 1 {
                self.edge_duration
            } else {
                0.
            };
            passes.extend(parts.iter().map(|p| [unit as f64, p[0], p[1], edge]));
        }
        crate::track_window::highlight_windows(&targets, &passes)
            .into_iter()
            .fold(timing, |[a, b], [c, d]| [a.min(c), b.max(d)])
    }
}

pub(super) struct Geometry<'a> {
    row: &'a PlacedRow,
    pub(super) cells: Vec<Cell>,
    ordered: bool,
    length: usize,
    studio: bool,
    rtl: bool,
}
impl<'a> Geometry<'a> {
    pub(super) fn new(row: &'a PlacedRow, plan: &TrackLayout) -> Self {
        let cells = row.measured();
        Self {
            row,
            ordered: Cell::ordered(&cells),
            cells,
            length: row.text.chars().count(),
            studio: plan.studio,
            rtl: plan.rtl,
        }
    }
    pub(super) fn bounds(&self, [start, end]: [usize; 2], glyph: Option<&Cell>) -> [f64; 4] {
        let (sweep, gap, [x, y, w, h]) =
            glyph.map_or((0., 0., [0.; 4]), |c| (1., c.clearance, c.bounds));
        let [_, x, y, w, h] = text_bounds::measure(
            Cell::measurement_slice(&self.cells, [start as f64, end as f64], self.ordered),
            [start as f64, end as f64, sweep, gap, x, y, w, h],
            self.length,
            self.studio,
            self.rtl,
        );
        [x, y, w, h]
    }

    // A shared syllable has one front. Remove layout clearance before
    // taking the union and restore the current glyph's own clearance.
    pub(super) fn projected(&self, range: [usize; 2], i: usize) -> Option<[f64; 2]> {
        let cell = &self.row.cells[i];
        let ink = cell.projected?;
        if range == [cell.start, cell.end] {
            return Some(ink);
        }
        let candidates = text_bounds::ranges::candidates(
            &self.row.cells, range, |c| [c.start, c.end], self.ordered,
        );
        let (mut left, mut right) = (f64::INFINITY, f64::NEG_INFINITY);
        for j in candidates {
            let other = &self.row.cells[j];
            if other.start < range[0] || other.end > range[1] || !other.has_ink() {
                continue;
            }
            let [x, w] = other.projected?;
            let x = x + (self.cells[i].clearance - self.cells[j].clearance);
            left = left.min(x);
            right = right.max(x + w);
        }
        (left < right).then_some([left, right - left])
    }
}

#[derive(serde::Serialize)]
pub(super) struct Crossing {
    range: [usize; 2],
    round: usize,
    window: [f64; 2],
    pub(super) times: [f64; 3],
}

fn round_size(parts: &[[f64; 4]], repeated: bool) -> usize {
    if repeated { 1 } else { parts.len().max(1) }
}

pub(super) struct BodySweep<'a> {
    wipe: &'a Wipe,
    line: &'a TrackLine,
    geometry: Geometry<'a>,
    bindings: &'a local_wipes::Bindings,
    target: local_wipes::Target,
    last_range: Option<SweepRange>,
}

struct SweepRange {
    characters: [usize; 2],
    siblings: std::ops::Range<usize>,
    axis: [f64; 2],
}

impl<'a> BodySweep<'a> {
    pub(super) fn new(
        wipe: &'a Wipe,
        plan: &TrackLayout,
        line: &'a TrackLine,
        bindings: &'a local_wipes::Bindings,
        target: local_wipes::Target,
    ) -> Result<Self, Error> {
        if plan.vertical {
            return Err("sweep measurement requires horizontal lyrics".into());
        }
        Ok(Self {
            wipe,
            line,
            geometry: Geometry::new(&line.layout.body, plan),
            bindings,
            target,
            last_range: None,
        })
    }

    pub(super) fn crossings(
        &mut self,
        cell: &PlacedCell,
        unit: usize,
    ) -> Result<Vec<Crossing>, Error> {
        let layout = &self.line.layout;
        let local = self
            .bindings
            .get(self.line.record, cell.slot)
            .and_then(|glyph| match self.target {
                local_wipes::Target::Fill => glyph.fill.as_ref(),
                local_wipes::Target::Outline => glyph.outline.as_ref(),
            });
        let clock = &layout.clocks[unit];
        let (range, parts) = local.map_or_else(
            || (layout.range(unit), self.wipe.parts(clock)),
            |s| (s.range, s.parts.as_slice()),
        );
        let geometry = &self.geometry;
        if self
            .last_range
            .as_ref()
            .is_none_or(|last| last.characters != range)
        {
            let [start, stop] = range.map(|index| index as f64);
            let siblings = if geometry.ordered {
                let first = geometry.cells.partition_point(|c| c.stop <= start);
                let end = geometry.cells.partition_point(|c| c.first < stop);
                first..end
            } else {
                let mut hits = geometry
                    .cells
                    .iter()
                    .enumerate()
                    .filter_map(|(i, c)| (c.first < stop && c.stop > start).then_some(i));
                let first = hits.next().ok_or("sweep range contains no body glyphs")?;
                first..hits.next_back().unwrap_or(first) + 1
            };
            let [x, _, w, _] = geometry.bounds(range, None);
            self.last_range = Some(SweepRange {
                characters: range,
                siblings,
                axis: [x, w],
            });
        }
        let measured = self.last_range.as_ref().unwrap();
        let ([x, w], region) = if let (Some([left, width]), Some(axis)) =
            (cell.projected, geometry.projected(range, cell.slot))
        {
            // Adjacent slanted glyphs can be crossed simultaneously.
            (axis, [left.max(axis[0]), (left + width).min(axis[0] + axis[1])])
        } else {
            let arrival = Arrival {
                cells: &geometry.cells,
                ordered: geometry.ordered,
                length: geometry.length,
                siblings: measured.siblings.clone(),
                host: measured.axis,
                drawing: measured.axis,
                automatic: true,
                rtl: geometry.rtl,
                studio: geometry.studio,
            };
            let Some(region) = arrival.region(cell.slot)? else {
                return Ok(Vec::new());
            };
            (measured.axis, region)
        };
        let repeated = local.is_none() && clock.timing.len() > 1;
        Ok(parts
            .chunks(round_size(parts, repeated))
            .enumerate()
            .filter_map(|(round, group)| {
                let passes = group.iter().map(|&[start, end, a, b]| {
                    let [a, b] = if self.wipe.reverse {
                        [1. - a, 1. - b]
                    } else {
                        [a, b]
                    };
                    [start, end, x + w * a, x + w * b]
                });
                match crossings(region, passes) {
                    [Some(enter), Some(center), Some(complete)] => Some(Crossing {
                        range,
                        round,
                        window: [group[0][0], group.last()?[1]],
                        times: [enter, center, complete],
                    }),
                    _ => None,
                }
            })
            .collect())
    }
}
struct Passes<'a> {
    parts: &'a [[f64; 4]],
    axis: [f64; 2],
    repeated: bool,
    range: [usize; 2],
    projected: Option<[f64; 2]>,
}

impl<'a> Passes<'a> {
    fn local(
        sweep: &'a local_wipes::Sweep,
        geometry: &Geometry<'_>,
        vertical: bool,
        slot: Option<usize>,
    ) -> Self {
        Self {
            parts: &sweep.parts,
            axis: axis(geometry.bounds(sweep.range, None), vertical),
            repeated: false,
            range: sweep.range,
            projected: slot.and_then(|i| geometry.projected(sweep.range, i)),
        }
    }
}

#[derive(Clone, Copy)]
pub(super) enum Layer {
    Face,
    Glow,
    SecondaryOutline,
}

#[derive(Clone, Copy)]
struct Channel {
    target: local_wipes::Target,
    color: Option<u32>,
}
fn axis([x, y, w, h]: [f64; 4], vertical: bool) -> [f64; 2] {
    if vertical { [y, h] } else { [x, w] }
}

pub(super) fn glow_mix(
    draw_at: impl FnOnce(Brush) -> Draw,
    before: Brush,
    after: Brush,
    front: Vec<[f64; 2]>,
    axis: [f64; 2],
    origin: f64,
    sigma: f64,
) -> Option<Draw> {
    let alphas =
        [before, after].map(|brush| brush.opacity * crate::records::color_opacity(brush.color));
    let opacity = alphas[0].max(alphas[1]);
    if opacity <= 0. {
        return None;
    }
    let color = before.color & !255;
    let mut draw = draw_at(Brush {
        color,
        outline_color: color,
        opacity,
        ..before
    });
    let shape = std::rc::Rc::make_mut(draw.shape.as_mut().unwrap());
    std::rc::Rc::make_mut(&mut shape.paint).solid_backing = true;
    draw.materials.push(
        crate::material::Clip::glow_mix(
            front,
            axis,
            origin,
            sigma,
            [before.color, after.color],
            alphas.map(|alpha| alpha / opacity),
        )
        .into(),
    );
    Some(draw)
}

pub(super) fn feather(
    draw: &mut Draw,
    width: f64,
    before: Brush,
    before_gradient: Option<crate::gradient::Gradient>,
    front_color: Option<u32>,
) -> Result<(), &'static str> {
    if [before.opacity, draw.opacity]
        .iter()
        .any(|opacity| !(0. ..=1.).contains(opacity))
    {
        return Err("invalid wipe opacity");
    }
    let opacity = before.opacity.max(draw.opacity);
    if opacity == 0. {
        return Ok(());
    }
    draw.sweep = Some(crate::portable_scene::Sweep {
        width,
        edge: None,
        before_color: before.color,
        before_outline_color: before.outline_color,
        before_gradient,
        front_color,
        before_opacity: before.opacity / opacity,
        after_opacity: draw.opacity / opacity,
    });
    // Retain enough layer opacity to draw either endpoint in the feather.
    draw.opacity = opacity;
    Ok(())
}

struct GlyphParticles<'a, 'b> {
    ruby: bool,
    fonts: &'b [&'b Font<'b>],
    wake: Option<&'a mut stipple_wake::Emission<'b>>,
    dissolve: Option<&'a mut stipple_dissolve::Emission<'b>>,
}

impl Wipe {
    pub fn line(
        &self,
        plan: &TrackLayout,
        line: &TrackLine,
        ([body, reading], layer): ([&Role; 2], Layer),
        (bands, bindings, fonts): (
            Option<&super::scanline::Bands>,
            &local_wipes::Bindings,
            &[&Font],
        ),
        copies: &mut [Vec<Draw>],
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let mut wake = self
            .wake
            .as_ref()
            .filter(|_| matches!(layer, Layer::Face))
            .map(|spec| stipple_wake::Emission::new(spec, line));
        let mut dissolve = self
            .dissolve
            .as_ref()
            .filter(|_| matches!(layer, Layer::Face))
            .map(|spec| stipple_dissolve::Emission::new(spec, line));
        let layout = &line.layout;
        let geometry = Geometry::new(&layout.body, plan);
        let mut cells = layout.body.cells.iter().enumerate().peekable();
        let mut readings = layout.readings.iter().peekable();
        for (unit, clock) in layout.clocks.iter().enumerate() {
            let range = layout.range(unit);
            let bounds = geometry.bounds(range, None);
            let mut passes = Passes {
                parts: self.parts(clock),
                axis: axis(bounds, plan.vertical),
                repeated: clock.timing.len() > 1,
                projected: None,
                range,
            };
            while let Some((i, c)) = cells.next_if(|(_, c)| c.unit == Some(unit)) {
                passes.projected = geometry.projected(range, i);
                let rect = if plan.vertical {
                    bounds
                } else {
                    geometry.bounds(range, Some(&geometry.cells[i]))
                };
                if let Some(ink) = copies.get_mut(c.slot) {
                    draws.append(ink);
                }
                self.paint_glyph(
                    body,
                    c,
                    Some(&geometry.cells[i]),
                    line,
                    &passes,
                    rect,
                    &geometry,
                    plan.vertical,
                    bands,
                    bindings,
                    layer,
                    GlyphParticles {
                        ruby: false,
                        fonts,
                        wake: wake.as_mut(),
                        dissolve: dissolve.as_mut(),
                    },
                    draws,
                )?;
            }
            while let Some(row) = readings.next_if(|r| r.unit == unit) {
                let g = Geometry::new(&row.row, plan);
                for (i, c) in row.row.cells.iter().enumerate() {
                    let [a, b] = c.timing.unwrap();
                    let parts = [[a, b, 0., 1.]];
                    let own = Passes {
                        parts: &parts,
                        axis: passes.axis,
                        repeated: false,
                        range: [c.start, c.end],
                        projected: g.projected([c.start, c.end], i),
                    };
                    let rect = if plan.vertical {
                        c.ink.unwrap_or(c.bounds)
                    } else {
                        g.bounds([c.start, c.end], Some(&g.cells[i]))
                    };
                    self.paint_glyph(
                        reading,
                        c,
                        None,
                        line,
                        &own,
                        rect,
                        &geometry,
                        plan.vertical,
                        bands,
                        bindings,
                        layer,
                        GlyphParticles {
                            ruby: true,
                            fonts,
                            wake: wake.as_mut().filter(|wake| wake.spec.include_ruby),
                            dissolve: dissolve.as_mut().filter(|d| d.spec.include_ruby),
                        },
                        draws,
                    )?;
                }
            }
        }
        if let Some(wake) = wake {
            draws.extend(wake.draw(plan, line, self)?);
        }
        if let Some(dissolve) = dissolve {
            draws.extend(dissolve.draw(plan, Some(line), (self.color, self.front_color))?);
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn paint_glyph(
        &self,
        role: &Role,
        cell: &PlacedCell,
        body_cell: Option<&Cell>,
        line: &TrackLine,
        passes: &Passes,
        rect: [f64; 4],
        geometry: &Geometry<'_>,
        vertical: bool,
        bands: Option<&super::scanline::Bands>,
        bindings: &local_wipes::Bindings,
        layer: Layer,
        mut particles: GlyphParticles<'_, '_>,
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let Some(local) = bindings.get(line.record, cell.slot) else {
            return self.glyph(
                role, cell, line, passes, rect, vertical, bands, None, particles, draws,
            );
        };
        let local_passes = |s| Passes::local(s, geometry, vertical, body_cell.map(|_| cell.slot));
        let local_rect = |s: &local_wipes::Sweep| {
            geometry.bounds(s.range, (!vertical).then_some(body_cell).flatten())
        };
        if !matches!(layer, Layer::Face) {
            let sweep = match layer {
                Layer::Glow => local.fill.as_ref(),
                Layer::SecondaryOutline => local.outline.as_ref(),
                Layer::Face => unreachable!(),
            };
            let own = sweep.map(local_passes);
            return self.glyph(
                role,
                cell,
                line,
                own.as_ref().unwrap_or(passes),
                sweep.map_or(rect, local_rect),
                vertical,
                bands,
                None,
                particles,
                draws,
            );
        }
        for (target, sweep) in [
            (local_wipes::Target::Outline, local.outline.as_ref()),
            (local_wipes::Target::Fill, local.fill.as_ref()),
        ] {
            if matches!(target, local_wipes::Target::Outline) && role.base.border == 0. {
                continue;
            }
            let channel = Channel {
                target,
                color: sweep.map(|s| s.color),
            };
            let own = sweep.map(local_passes);
            self.glyph(
                role,
                cell,
                line,
                own.as_ref().unwrap_or(passes),
                sweep.map_or(rect, local_rect),
                vertical,
                None,
                Some(channel),
                GlyphParticles {
                    ruby: particles.ruby,
                    fonts: particles.fonts,
                    wake: particles
                        .wake
                        .take_if(|_| matches!(target, local_wipes::Target::Fill)),
                    dissolve: particles
                        .dissolve
                        .take_if(|_| matches!(target, local_wipes::Target::Fill)),
                },
                draws,
            )?;
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn glyph(
        &self,
        role: &Role,
        cell: &PlacedCell,
        line: &TrackLine,
        passes: &Passes,
        rect: [f64; 4],
        vertical: bool,
        bands: Option<&super::scanline::Bands>,
        channel: Option<Channel>,
        mut particles: GlyphParticles<'_, '_>,
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let paint = |waiting| {
            let (mut brush, mut gradient) = role.face_paint(cell, line, waiting);
            if let Some(channel) = channel {
                match channel.target {
                    local_wipes::Target::Fill => {
                        if brush.border > 0. {
                            brush.shadow = [0.; 2];
                        }
                        brush.border = 0.;
                        if let Some(g) = &mut gradient {
                            g.outline = None;
                        }
                        if let Some(color) = channel.color.filter(|_| !waiting) {
                            brush.color = color;
                            gradient = None;
                        }
                    }
                    local_wipes::Target::Outline => {
                        brush.filled = false;
                        if let Some(g) = &mut gradient {
                            g.fill = None;
                        }
                        if let Some(color) = channel.color.filter(|_| !waiting) {
                            brush.outline_color = color;
                            gradient = None;
                        }
                    }
                }
                gradient = gradient.filter(|g| g.fill.is_some() || g.outline.is_some());
            }
            (brush, gradient)
        };
        let painted = |display, waiting| {
            let (brush, gradient) = paint(waiting);
            let mut draw = role.draw(cell, line, display, brush);
            draw.wipe_waiting = waiting;
            draw.gradient = gradient;
            if let Some(bands) = bands.filter(|_| role.scanline && role.base.filled) {
                bands.paint(cell.slot, &mut draw);
            }
            draw
        };
        let [origin, width] = passes.axis;
        let angle = self
            .angle
            .unwrap_or(if cell.italic && !vertical { 19. } else { 0. });
        if angle.abs() >= 90. || (vertical && angle != 0.) {
            return Err("wipe angle requires horizontal lyrics and -90 < angle < 90".into());
        }
        let tilt = angle.to_radians().tan();
        let [sx, sy] = [role.style.scale_x / 100., role.style.scale_y / 100.];
        let slope = tilt * sy / sx;
        let pivot_y = cell.bounds[3] / sy / 2.;
        let pivot = cell.position[1] + pivot_y * sy;
        let expand = slope.abs() * sx / sy
            * (rect[1] - pivot)
                .abs()
                .max((rect[1] + rect[3] - pivot).abs());
        let [left, draw_width] = passes.projected
            .or_else(|| cell.guide_sweep(passes.range, slope, pivot_y, &role.style))
            .unwrap_or_else(|| {
                let [left, width] = axis(rect, vertical);
                [left - expand, width + 2. * expand]
            });
        if passes.parts.is_empty() || width == 0. || draw_width == 0. {
            draws.push(painted(line.display, true));
            return Ok(());
        }
        let local_y = vertical && cell.rotation == 0.;
        let scale = if local_y { sy } else { sx };
        let flags = u32::from(self.reverse) | (u32::from(local_y) << 2);
        // Repeated body notes restart the front. Contiguous reading checkpoints
        // run on one clock and retain their position through rests.
        let round_size = round_size(passes.parts, passes.repeated);
        let mut display = line.display;
        let mut points = None;
        let projection = [slope, pivot_y];
        let peel = self
            .dissolve
            .as_ref()
            .filter(|spec| !particles.ruby || spec.include_ruby);
        for (i, parts) in passes.parts.chunks(round_size).enumerate() {
            display[1] = passes
                .parts
                .get((i + 1) * round_size)
                .map_or(line.display[1], |p| p[0])
                .min(line.display[1]);
            if display[0] < display[1] {
                let edge = if passes.repeated {
                    0.
                } else {
                    self.edge_duration
                };
                let mut input = vec![
                    display[0],
                    0.,
                    origin,
                    width,
                    left,
                    left + draw_width,
                    cell.position[usize::from(vertical)],
                    scale,
                    role.margin * (1. + tilt.abs()) / sx,
                    0.,
                    edge,
                ];
                for &[a, b, _, release] in parts {
                    let q = if self.reverse { 1. - release } else { release };
                    input.extend([a, b, origin + width * q]);
                }
                let before = if channel.is_some() {
                    paint(true).0
                } else {
                    role.base
                };
                let after = if channel.is_some() {
                    paint(false).0
                } else {
                    role.after.unwrap()
                };
                if role.blend
                    && !passes.repeated
                    && before.blur > 0.
                    && before.blur == after.blur
                    && before.border == after.border
                    && (before.color != after.color || before.opacity != after.opacity)
                    && parts[0][0] < parts.last().unwrap()[1]
                {
                    let sigma = before.blur * 2. / 256f64.ln().sqrt() / scale;
                    input[8] += 2. * sigma;
                    let path = WipePath::new(&input, flags)?;
                    let front = path.projected_front()?;
                    let sign = if self.reverse { -1. } else { 1. };
                    let axis = if local_y {
                        [0., sign]
                    } else {
                        [sign, sign * slope]
                    };
                    let origin = if local_y { 0. } else { sign * slope * pivot_y };
                    if let Some(mut draw) = glow_mix(
                        |brush| role.draw(cell, line, display, brush),
                        before,
                        after,
                        front,
                        axis,
                        origin,
                        sigma,
                    ) {
                        draw.paint = peel.and_then(|spec| {
                            spec.peel_paint(&path.peel_segments(), projection, local_y)
                        });
                        draws.push(draw);
                    }
                    display[0] = display[1];
                    continue;
                }
                let width = if vertical || passes.repeated {
                    0.
                } else {
                    role.feather / sx
                };
                input[8] += width;
                input[9] = width;
                let wipe = WipePath::new(&input, flags)?;
                let segments = peel.map(|_| wipe.peel_segments());
                if particles.wake.is_some() || particles.dissolve.is_some() {
                    if points.is_none() {
                        let mut wake_points = Vec::new();
                        let mut dissolve_points = Vec::new();
                        if let Some(raster) = glyph_raster(role, cell, line, particles.fonts)? {
                            if let Some(wake) = &mut particles.wake {
                                wake_points = wake.samples.edges(&raster);
                            }
                            if let Some(dissolve) = &mut particles.dissolve {
                                let step = if particles.ruby { 2.8 } else { 3.6 };
                                dissolve_points = dissolve.samples.interior(
                                    &raster,
                                    step / dissolve.spec.density.sqrt().clamp(0.6, 1.8),
                                );
                            }
                        }
                        points = Some((wake_points, dissolve_points));
                    }
                    if let Some((wake_points, dissolve_points)) = &points {
                        let sweep = Sweep {
                            peel_duration: peel.map_or(0., |spec| spec.feather),
                            projection,
                            local_y,
                            ruby: particles.ruby,
                            display,
                            transform: Sweep::placement(role, cell, line),
                        };
                        if let Some(wake) = &mut particles.wake {
                            wake.samples
                                .collect(wake_points, sweep, |coord| wipe.crossing(coord));
                        }
                        if let (Some(dissolve), Some(segments)) =
                            (&mut particles.dissolve, &segments)
                        {
                            let delay = dissolve.spec.delay;
                            dissolve.samples.collect(dissolve_points, sweep, |coord| {
                                stipple_dissolve::arrival(segments, coord).map(|time| time + delay)
                            });
                        }
                    }
                }
                for waiting in [true, false] {
                    let mut draw = painted(display, waiting);
                    draw.clip = Some(
                        wipe.clip(waiting, (slope != 0.).then_some([slope, pivot_y]))
                            .into(),
                    );
                    if !waiting && width > 0. {
                        let front_color =
                            self.front_color.filter(|_| role.scanline && before.filled);
                        feather(&mut draw, width, before, paint(true).1, front_color)?;
                    }
                    if !waiting {
                        if let Some((spec, segments)) = peel.zip(segments.as_deref()) {
                            draw.paint = spec.peel_paint(segments, projection, local_y);
                        }
                    }
                    if let Some(at) = line.underpaint(cell).filter(|&t| waiting && t < display[1]) {
                        if at > display[0] {
                            draw.stop = at;
                            draws.push(draw);
                        }
                        draws.push(painted([at.max(display[0]), display[1]], waiting));
                    } else {
                        draws.push(draw);
                    }
                }
            }
            display[0] = display[1];
        }
        Ok(())
    }
}
