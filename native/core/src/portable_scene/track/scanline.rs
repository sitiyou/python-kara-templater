//! Paint a traveling band across body and reading glyphs in script pixels.
use super::{
    local_wipes,
    wipe::{Geometry, Wipe},
    Draw, Error, Rim, TrackLayout, TrackLine,
};
use crate::parameters::Parameter;
use crate::scanline::paint::{InkGeometry, Mode, Paint};
use crate::{
    material::Clip,
    ruby_layout::source::{EventLayout, PlacedCell, Style},
    scanline::row::{Glyph, Input, Unit},
};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Settings {
    color: u32,
    width: Option<Parameter>,
    softness: Option<Parameter>,
    #[serde(default = "super::opaque")]
    strength: f64,
    #[serde(default)]
    reading_only: bool,
}

#[derive(Clone, Copy)]
pub(super) struct Brush {
    pub color: u32,
    pub style: [f64; 3],
}

impl Settings {
    pub(super) fn brush(&self, style: &Style, height: u32) -> Result<Brush, Error> {
        let ratio = f64::from(height) / 1080.;
        let resolve = |field: &Option<Parameter>, default| -> Result<f64, Error> {
            field.as_ref().map_or(Ok(default), |v| {
                v.pixels(style.size, height).map_err(Error::Message)
            })
        };
        let width = resolve(&self.width, (16. * ratio).round_ties_even().max(1.))?;
        let softness = resolve(&self.softness, (8. * ratio).round_ties_even())?;
        if width <= 0. || softness < 0. || !(0. ..=1.).contains(&self.strength) {
            return Err("invalid scanline width, softness or strength".into());
        }
        Ok(Brush {
            color: self.color,
            style: [width, softness, self.strength * crate::records::color_opacity(self.color)],
        })
    }

    pub(super) fn reading_only(&self, layout: &EventLayout, unit: usize) -> bool {
        self.reading_only
            && layout.segments(unit).iter().all(|(_, r)| r.is_some())
            && layout.readings.iter().any(|r| {
                r.unit == unit && !r.row.text.trim_matches(crate::ass::whitespace).is_empty()
            })
    }
}

struct GlyphBand {
    style: [f64; 3],
    keys: Vec<Vec<[f64; 3]>>,
    axis: [f64; 2],
    rows: [f64; 2],
    overlay: bool,
    hard_rim: bool,
    pen: f64,
    pivot_y: f64,
}
pub(super) struct Bands {
    strength: f64,
    color: u32,
    transformed: bool,
    glyphs: Vec<GlyphBand>,
}
impl Bands {
    pub(super) fn overlay_above_faces(&self) -> bool {
        self.strength != 1.
    }

    pub(super) fn paint(&self, slot: usize, rim: bool, draw: &mut Draw) {
        self.paint_at(slot, rim, draw, draw.first);
    }

    pub(super) fn paint_at(&self, slot: usize, rim: bool, draw: &mut Draw, source_origin: f64) {
        let shift = draw.clock_start.unwrap_or(draw.first) - source_origin;
        let g = &self.glyphs[slot];
        if g.overlay && !(rim && g.hard_rim && !self.transformed) {
            return;
        }
        for keys in &g.keys {
            if keys[0][0] + shift < draw.stop && keys.last().unwrap()[0] + shift > draw.first {
                draw.materials.push(
                    Clip::scanline(
                        keys,
                        source_origin,
                        g.axis,
                        g.rows,
                        g.style,
                        self.color,
                        false,
                    )
                    .into(),
                );
            }
        }
    }
    pub(super) fn overlays(
        &self,
        line: &TrackLine,
        body: &super::Role,
        reading: &super::Role,
        rim: bool,
        palettes: &mut crate::portable_scene::band::ScanlinePalettes,
        draws: &mut Vec<Draw>,
    ) {
        let glyphs = line.layout.body.cells.iter().map(|c| (c, body)).chain(
            line.layout
                .readings
                .iter()
                .flat_map(|r| r.row.cells.iter().map(|c| (c, reading))),
        );
        for (c, role) in glyphs {
            let g = &self.glyphs[c.slot];
            let [width, softness, strength] = g.style;
            let count = crate::scanline::strips::count(width, softness);
            let half = width / 2.;
            if !g.overlay
                || (rim && (!g.hard_rim || !self.transformed))
                || c.text.trim_matches(crate::ass::whitespace).is_empty()
                || g.rows[0] >= g.rows[1]
            {
                continue;
            }
            for keys in &g.keys {
                let display = [
                    keys[0][0].max(line.display[0]),
                    keys.last().unwrap()[0].min(line.display[1]),
                ];
                if display[0] >= display[1] {
                    continue;
                }
                let mut brush = role.base;
                if !rim {
                    brush.border = g.pen;
                }
                brush.blur = 0.;
                brush.shadow = [0.; 2];
                if strength != 1. {
                    let mut draw = role.draw(c, line, display, brush);
                    // This overlay uses the waiting brush and has no wipe clip of its own.
                    draw.wipe_waiting = true;
                    draw.materials.push(
                        Clip::scanline(keys, display[0], g.axis, g.rows, g.style, self.color, true)
                            .into(),
                    );
                    draws.push(draw);
                    continue;
                }
                brush.color = self.color;
                brush.outline_color = self.color;
                let mut draw = role.draw(c, line, display, brush);
                if count > 1 {
                    draw.band = Some(crate::portable_scene::band::Band::scanline(
                        keys,
                        display[0],
                        g.rows,
                        (g.axis[0] != 0.).then_some([g.axis[0], g.pivot_y]),
                        width,
                        palettes.get(self.color, width, softness),
                    ));
                } else {
                    draw.clip = Some(
                        crate::clips::Clip::band_strip(
                            keys,
                            [-half, half],
                            g.rows,
                            g.axis[0],
                            g.pivot_y,
                            display[0],
                        )
                        .into(),
                    );
                }
                draws.push(draw);
            }
        }
    }
}

struct Axis {
    tilt: f64,
    pivot_y: f64,
    slope: f64,
    center_y: f64,
}
impl Axis {
    fn new(wipe: &Wipe, c: &PlacedCell, style: &Style) -> Self {
        let tilt = wipe
            .angle
            .unwrap_or(if c.italic { 19. } else { 0. })
            .to_radians()
            .tan();
        let [sx, sy] = [style.scale_x / 100., style.scale_y / 100.];
        let slope = tilt * sy / sx;
        let pivot_y = c.bounds[3] / sy / 2.;
        Self {
            tilt,
            pivot_y,
            slope,
            center_y: c.position[1] + pivot_y * sy,
        }
    }
    fn ink(&self, cell: &PlacedCell, style: &Style) -> InkGeometry {
        InkGeometry {
            ink: cell.ink.unwrap_or(cell.bounds),
            cell_top: cell.bounds[1],
            scale: [style.scale_x / 100., style.scale_y / 100.],
            center_y: self.center_y,
            tilt: self.tilt,
        }
    }
    fn bounds(&self, [x, y, w, h]: [f64; 4]) -> [f64; 2] {
        let expand = self.tilt.abs() * (y - self.center_y).abs().max((y + h - self.center_y).abs());
        [x - expand, w + 2. * expand]
    }
}

pub(super) fn prepare(
    wipe: &Wipe,
    settings: &Settings,
    line: &TrackLine,
    plan: &TrackLayout,
    rims: [Option<Rim>; 2],
    feathers: [f64; 2],
    bindings: &local_wipes::Bindings,
) -> Result<Bands, Error> {
    let color_opacity = crate::records::color_opacity(settings.color);
    let brushes = [
        settings.brush(&plan.style, plan.height)?.style,
        settings.brush(&plan.ruby_style, plan.height)?.style,
    ];
    let strength = brushes[0][2];
    let rim_widths = rims.map(|r| r.map_or(0., |r| r.width));
    let pens = [(&plan.style, false), (&plan.ruby_style, true)].map(|(style, reading)| {
        let softness = brushes[usize::from(reading)][1];
        let paint = Paint {
            mode: Mode::Color,
            brightness: 1.,
            border: style.border,
            opacity: color_opacity,
            rims: rim_widths.map(|w| (w > 0.).then_some([style.border + w, 1.])),
            host: None,
            feather: feathers[usize::from(reading)],
            softness,
            keyed_pair: true,
            face_compatible: true,
            rim_compatible: true,
            solid_face: true,
            solid_rim: true,
            adjustable: false,
            shader: strength != 1.,
        };
        let pen = paint.source_pen(plan.style.border, rim_widths, reading);
        (paint, pen)
    });
    let layout = &line.layout;
    let geometry = Geometry::new(&layout.body, plan);
    let local = |c: &PlacedCell| bindings.get(line.record, c.slot);
    let fill = |c: &PlacedCell| local(c).and_then(|s| s.fill.as_ref());
    let fill_axis = |s: &local_wipes::Sweep| {
        let [x, _, width, _] = geometry.bounds(s.range, None);
        [x, width]
    };
    let mut units = Vec::with_capacity(layout.clocks.len());
    let mut glyphs = Vec::new();
    let mut spatial = Vec::new();
    let transformed = wipe.pulse.is_some();
    let mut body = layout.body.cells.iter().enumerate().peekable();
    for (u, clock) in layout.clocks.iter().enumerate() {
        let range = layout.range(u);
        let parts = wipe.parts(clock);
        while let Some((i, c)) = body.next_if(|(_, c)| c.unit == Some(u)) {
            let axis = Axis::new(wipe, c, &plan.style);
            let rect = geometry.bounds(range, Some(&geometry.cells[i]));
            let independent = fill(c);
            glyphs.push(Glyph {
                unit: u,
                reading: false,
                axis: independent.map_or_else(
                    || {
                        c.guide_sweep(range, axis.slope, axis.pivot_y, &plan.style)
                            .unwrap_or_else(|| axis.bounds(rect))
                    },
                    fill_axis,
                ),
                delay: 0.,
                parts: independent.map_or(parts, |s| &s.parts).to_vec(),
            });
            spatial.push((c, &plan.style, axis));
        }
        units.push(Unit {
            reading_only: settings.reading_only(layout, u),
        });
    }
    for reading in &layout.readings {
        let geom = Geometry::new(&reading.row, plan);
        for (i, c) in reading.row.cells.iter().enumerate() {
            let axis = Axis::new(wipe, c, &plan.ruby_style);
            let mut rect = geom.bounds([c.start, c.end], Some(&geom.cells[i]));
            if transformed {
                rect[0] = c.position[0];
                rect[2] = c.font_advance.unwrap_or(c.bounds[2]);
            }
            let [a, b] = c.timing.unwrap();
            let independent = fill(c);
            glyphs.push(Glyph {
                unit: reading.unit,
                reading: true,
                axis: independent.map_or_else(|| axis.bounds(rect), fill_axis),
                delay: 0.,
                parts: independent.map_or_else(|| vec![[a, b, 0., 1.]], |s| s.parts.to_vec()),
            });
            spatial.push((c, &plan.ruby_style, axis));
        }
    }
    let row = Input {
        reverse: wipe.reverse,
        transformed,
        units,
        glyphs,
    }
    .plan()?;
    let mut glyphs = Vec::with_capacity(spatial.len());
    for (c, style, axis) in spatial {
        let sx = style.scale_x / 100.;
        let reading = c.slot >= layout.body.cells.len();
        let [width, softness, _] = brushes[usize::from(reading)];
        let (paint, pen) = &pens[usize::from(reading)];
        let (bounds, rows) = axis.ink(c, style).bounds(width, pen.padding, transformed);
        let mut pulses = Vec::new();
        for pulse in line
            .transitions
            .glyph(c.slot)
            .iter()
            .filter(|p| matches!(p.effect, "ScalePulse" | "ZoomPulse"))
        {
            if pulse.effect == "ZoomPulse" {
                let p = &pulse.parameters;
                pulses.extend([
                    1.,
                    pulse.start - pulse.progress[0] * p[9],
                    p[9],
                    p[8],
                    p[8],
                    p[10],
                ]);
                continue;
            }
            let duration = pulse.duration / pulse.progress[1];
            let start = pulse.start - pulse.progress[0] * duration;
            let peak = pulse.parameters[3];
            pulses.extend([
                if matches!(pulse.rate, crate::timeline::Rate::Smooth) {
                    2.
                } else {
                    0.
                },
                start,
                duration,
                duration * peak,
                peak,
                pulse.parameters[2],
            ]);
        }
        let (keys_disjoint, keys) = row.bands(
            c.slot,
            [bounds[0], bounds[1], 0., c.position[0], sx],
            line.transitions.pulse_resume,
            width,
            &pulses,
        )?;
        let layers = paint.layers(*pen, transformed, keys_disjoint);
        let face = layers.last().unwrap();
        let independent = local(c).is_some();
        let overlay = independent || !face.paired;
        let rows = if !transformed && face.paired {
            [-65536., 65536.]
        } else {
            rows
        };
        glyphs.push(GlyphBand {
            style: brushes[usize::from(reading)],
            keys,
            axis: [axis.slope, axis.slope * axis.pivot_y],
            rows,
            overlay,
            hard_rim: !independent && softness == 0. && layers[0].rim,
            pen: pen.replacement.unwrap_or(style.border),
            pivot_y: axis.pivot_y,
        });
    }
    Ok(Bands {
        glyphs,
        strength,
        color: settings.color,
        transformed,
    })
}
