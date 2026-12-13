//! Body transition copies in painter order, on the placed character's clock.
use super::{scanline::Bands, Brush, Draw, Error, Font, Role, TrackLine};
use crate::portable_scene::{shapes::Source, GlslProgram, Plane, ShaderPaint};
use crate::{
    timeline::Rate,
    transitions::{ornament::Kind, preset::Playback},
};
use std::rc::Rc;

pub(super) fn shine(color: u32) -> u32 {
    (crate::gradient::ramp::mix_rgb(color >> 8, 0xffffff, 0.8) << 8) | (color & 255)
}

struct Stroke {
    plane: Plane,
    grid: Rc<[f32]>,
}
impl Stroke {
    fn new(source: &Source, pad: f64, fonts: &[&Font], color: u32) -> Result<Option<Self>, Error> {
        let text;
        let path = match source {
            Source::Text(t) => {
                text = t.contours(fonts).map_err(Error::Message)?;
                &text
            }
            Source::Guide(g) => g.as_ref(),
            _ => return Err("a lyric contour stroke needs a text or guide shape".into()),
        };
        if path.is_empty() {
            return Ok(None);
        }
        let geometry = crate::path::grid(path, pad + 1., false)?;
        let plane = Plane {
            x: geometry[0],
            y: geometry[1],
            width: geometry[2] as u32,
            height: geometry[3] as u32,
            offset: 0,
            length: 0,
            solid: true,
            color,
            kind: 1,
        };
        Ok(Some(Self {
            plane,
            grid: geometry[4..].iter().map(|&n| n as f32).collect(),
        }))
    }
    fn paint(&self, draw: &mut Draw) {
        draw.shape = None;
        draw.planes.push(self.plane);
        draw.paint = Some(ShaderPaint {
            program: GlslProgram {
                source: include_str!("../../../shaders/contour_stroke.glsl").into(),
                functions: Default::default(),
            },
            parameters: self.grid.clone(),
            mask: None,
            border: 0.,
        });
    }
}

pub(super) fn row(
    role: &Role,
    line: &TrackLine,
    bands: Option<&Bands>,
    color: u32,
    fonts: &[&Font],
) -> Result<Vec<Vec<Draw>>, Error> {
    let phases = line
        .schedule
        .fitted_phases(line.occupancy.singing, line.display);
    let styles: Vec<_> = crate::transitions::ornament::phases(phases.entry, phases.exit).collect();
    if styles.is_empty() {
        return Ok(Vec::new());
    }
    let cells = &line.layout.body.cells;
    let mut row = Vec::with_capacity(cells.len());
    for (index, cell) in cells.iter().enumerate() {
        let mut draws = Vec::new();
        let mut stroke = None;
        let [x, y] = cell.local_center(&role.style);
        let pivot = line
            .transitions
            .glyph(cell.slot)
            .iter()
            .find_map(|r| r.pivot);
        for phase in &styles {
            let (enter, kind, total, copies) =
                (phase.entering, phase.kind, phase.total, &phase.copies);
            if cell.text.trim_matches(crate::ass::whitespace).is_empty() {
                break;
            }
            let [start, duration] = if !enter && line.schedule.post_sweep.is_some() {
                let Some(clock) = line.transitions.post[cell.slot] else {
                    continue;
                };
                clock
            } else {
                kind.clock(
                    line.display,
                    enter,
                    total,
                    phases.stagger,
                    index,
                    cells.len(),
                )
            };
            let display = [
                start.max(line.display[0]),
                (start + duration).min(line.display[1]),
            ];
            if display[0] >= display[1] {
                continue;
            }
            for &[weight, opacity] in copies {
                let (effect, param) = match kind {
                    Kind::Glow => ("glow_echo", cell.em * 0.12 * weight),
                    Kind::Stretch => ("stretch_halo", cell.em * weight / 2.),
                };
                let rule = Playback {
                    effect,
                    start,
                    duration,
                    parameters: vec![x, y, f64::from(enter), param],
                    progress: [0., 1.],
                    rate: Rate::Linear,
                    pivot,
                };
                let brush = Brush {
                    color,
                    outline_color: color,
                    border: 0.,
                    blur: 0.,
                    opacity,
                    filled: true,
                    shadow: [0.; 2],
                    shadow_color: 0,
                };
                let mut draw = role.draw_rules(cell, line, display, brush, &[rule], false);
                draw.clock_start = Some(start);
                if matches!(kind, Kind::Stretch) {
                    if stroke.is_none() {
                        let max_width = copies.iter().map(|v| v[0]).fold(0., f64::max);
                        stroke = Stroke::new(
                            &draw.shape.as_ref().unwrap().source,
                            0.75 * cell.em * max_width,
                            fonts,
                            color,
                        )?;
                    }
                    let Some(ink) = &stroke else { break };
                    ink.paint(&mut draw);
                }
                if let Some(bands) = bands {
                    bands.paint_at(cell.slot, false, &mut draw, line.schedule.authored[0]);
                }
                draws.push(draw);
            }
        }
        row.push(draws);
    }
    Ok(row)
}

pub(super) fn flashes(
    role: &Role,
    line: &TrackLine,
    color: u32,
    fonts: &[&Font],
    draws: &mut Vec<Draw>,
) -> Result<(), Error> {
    for cell in &line.layout.body.cells {
        let Some(unit) = cell.unit else { continue };
        if cell.text.trim_matches(crate::ass::whitespace).is_empty() {
            continue;
        }
        let width = (2. * role.style.border).max(cell.em * 0.03);
        let mut stroke = None;
        for &[onset, _] in &line.layout.clocks[unit].timing {
            let end = (onset + crate::transitions::ornament::FLASH_SECONDS)
                .min(line.schedule.authored[1]);
            let display = [onset.max(line.display[0]), end.min(line.display[1])];
            if display[0] >= display[1] {
                continue;
            }
            let duration = end - onset;
            let rule = Playback {
                effect: "stroke_flash",
                start: onset,
                duration,
                parameters: vec![width, duration],
                progress: [0., 1.],
                rate: Rate::Linear,
                pivot: None,
            };
            let mut draw = role.draw_rules(cell, line, display, role.base, &[rule], false);
            if stroke.is_none() {
                stroke = Stroke::new(
                    &draw.shape.as_ref().unwrap().source,
                    0.8 * width,
                    fonts,
                    color,
                )?;
            }
            let Some(ink) = &stroke else { break };
            ink.paint(&mut draw);
            draws.push(draw);
        }
    }
    Ok(())
}
