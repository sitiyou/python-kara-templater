//! Project a lyric unit's note intervals onto each body or reading glyph.
use super::{Draw, Error, Role, TrackLayout, TrackLine};
use crate::parameters::Parameter;
use crate::{
    clips::WipePath,
    ruby_layout::source::{Clock, EventLayout, PlacedCell, PlacedRow},
    text_bounds::{self, Cell},
};
use serde::Deserialize;

fn shoulder() -> f64 {
    0.02
}
fn one_level() -> u32 {
    1
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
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
    pub reading_units: bool,
    #[serde(default = "shoulder")]
    pub edge_duration: f64,
    pub angle: Option<f64>,
    pub pulse: Option<super::pulse::Preset>,
    #[serde(default = "one_level")]
    pub curve_level: u32,
    pub scanline: Option<super::scanline::Settings>,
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
        c.parts(self.reading_units)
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

pub(super) struct Geometry {
    pub(super) cells: Vec<Cell>,
    ordered: bool,
    length: usize,
    studio: bool,
    rtl: bool,
}
impl Geometry {
    pub(super) fn new(row: &PlacedRow, plan: &TrackLayout) -> Self {
        let cells = row.measured();
        Self {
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
}
struct Passes<'a> {
    parts: &'a [[f64; 4]],
    axis: [f64; 2],
    repeated: bool,
    range: [usize; 2],
}
fn axis([x, y, w, h]: [f64; 4], vertical: bool) -> [f64; 2] {
    if vertical {
        [y, h]
    } else {
        [x, w]
    }
}

impl Wipe {
    pub fn line(
        &self,
        plan: &TrackLayout,
        line: &TrackLine,
        [body, reading]: [&Role; 2],
        bands: Option<&super::scanline::Bands>,
        copies: &mut [Vec<Draw>],
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let layout = &line.layout;
        let geometry = Geometry::new(&layout.body, plan);
        let mut cells = layout.body.cells.iter().enumerate().peekable();
        let mut readings = layout.readings.iter().peekable();
        for (unit, clock) in layout.clocks.iter().enumerate() {
            let range = layout.range(unit);
            let bounds = geometry.bounds(range, None);
            let passes = Passes {
                parts: self.parts(clock),
                axis: axis(bounds, plan.vertical),
                repeated: clock.timing.len() > 1,
                range,
            };
            while let Some((i, c)) = cells.next_if(|(_, c)| c.unit == Some(unit)) {
                let rect = if plan.vertical {
                    bounds
                } else {
                    geometry.bounds(range, Some(&geometry.cells[i]))
                };
                if let Some(ink) = copies.get_mut(c.slot) {
                    draws.append(ink);
                }
                self.glyph(body, c, line, &passes, rect, plan.vertical, bands, draws)?;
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
                    };
                    let rect = if plan.vertical {
                        c.ink.unwrap_or(c.bounds)
                    } else {
                        g.bounds([c.start, c.end], Some(&g.cells[i]))
                    };
                    self.glyph(reading, c, line, &own, rect, plan.vertical, bands, draws)?;
                }
            }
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
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let painted = |display, waiting| {
            let mut draw = role.face_draw(cell, line, display, waiting);
            if let Some(bands) = bands.filter(|_| role.scanline) {
                bands.paint(cell.slot, !role.base.filled, &mut draw);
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
        let [left, draw_width] = cell
            .guide_sweep(passes.range, slope, pivot_y, &role.style)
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
        let round_size = if passes.repeated {
            1
        } else {
            passes.parts.len()
        };
        let mut display = line.display;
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
                let after = role.after.unwrap();
                let before = role.base;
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
                    let front = WipePath::paint_front(&input, flags)?;
                    let sign = if self.reverse { -1. } else { 1. };
                    let axis = if local_y {
                        [0., sign]
                    } else {
                        [sign, sign * slope]
                    };
                    let origin = if local_y { 0. } else { sign * slope * pivot_y };
                    let alphas =
                        [before, after].map(|b| b.opacity * (1. - f64::from(b.color & 255) / 255.));
                    let opacity = alphas[0].max(alphas[1]);
                    if opacity > 0. {
                        let mut brush = before;
                        brush.color &= !255;
                        brush.outline_color = brush.color;
                        brush.opacity = opacity;
                        let mut draw = role.draw(cell, line, display, brush);
                        // This glyph was just constructed for its halo.
                        let shape = std::rc::Rc::make_mut(draw.shape.as_mut().unwrap());
                        std::rc::Rc::make_mut(&mut shape.paint).solid_backing = true;
                        draw.materials.push(
                            crate::material::Clip::glow_mix(
                                front,
                                axis,
                                origin,
                                sigma,
                                [before.color, after.color],
                                alphas.map(|a| a / opacity),
                            )
                            .into(),
                        );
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
                for waiting in [true, false] {
                    let mut draw = painted(display, waiting);
                    draw.clip = Some(
                        wipe.clip(waiting, (slope != 0.).then_some([slope, pivot_y]))
                            .into(),
                    );
                    if !waiting && width > 0. && before.opacity > 0. {
                        draw.sweep = Some(crate::portable_scene::Sweep {
                            width,
                            edge: None,
                            before_color: before.color,
                            before_outline_color: before.outline_color,
                            before_gradient: role.gradients.get(line, cell, true),
                            front_color: if role.scanline && before.filled {
                                self.front_color
                            } else {
                                None
                            },
                        });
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
