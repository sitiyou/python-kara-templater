//! Resolve local lyric ramps against undecorated layout before generating paint layers.
use super::{Error, PlacedCell, Style, TrackLayout, TrackLine};
use crate::gradient::{Axis, Gradient, Stop, StopColor};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

#[derive(Deserialize)]
struct Unit {
    text: String,
    reading: Option<String>,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Channel {
    #[default]
    Fill,
    Outline,
    Both,
}
fn vertical() -> Axis {
    Axis::Y
}

#[derive(Deserialize)]
pub(super) struct Settings {
    colors: Vec<StopColor>,
    positions: Option<Vec<f64>>,
    #[serde(default = "vertical")]
    axis: Axis,
    #[serde(default)]
    channel: Channel,
    units: Option<Vec<Unit>>,
}

impl Settings {
    fn validate(&self) -> Result<(), Error> {
        if self.colors.len() < 2 {
            return Err("lyric gradient needs at least two colors".into());
        }
        if self.positions.as_ref().is_some_and(|p| {
            p.len() != self.colors.len()
                || p.iter().any(|v| !(0. ..=1.).contains(v))
                || p.windows(2).any(|w| w[0] >= w[1])
        }) {
            return Err("lyric gradient needs an increasing position in [0, 1] per color".into());
        }
        Ok(())
    }

    fn ramp(&self, left: f64, width: f64) -> Vec<Stop> {
        self.colors
            .iter()
            .enumerate()
            .map(|(i, &color)| {
                let offset = self.positions.as_ref().map_or_else(
                    || width * i as f64 / (self.colors.len() - 1) as f64,
                    |p| width * p[i],
                );
                (left + offset, color.rgba())
            })
            .collect()
    }

    pub(super) fn cue(
        &self,
        size: [f64; 2],
        offset: [f64; 2],
        fill_override: bool,
        outline_override: bool,
    ) -> Option<Gradient> {
        if self.units.is_some() {
            return None;
        }
        let axis = usize::from(self.axis == Axis::Y);
        let ramp = || self.ramp(-offset[axis], size[axis]);
        let fill = !fill_override && !matches!(self.channel, Channel::Outline);
        let outline = !outline_override && !matches!(self.channel, Channel::Fill);
        (size[axis] > 0. && (fill || outline))
            .then(|| Gradient::local(self.axis, fill.then(ramp), outline.then(ramp)))
    }

    fn gradient(
        &self,
        cell: &PlacedCell,
        style: &Style,
        span: [f64; 2],
    ) -> Result<Gradient, Error> {
        let [sx, sy] = [style.scale_x / 100., style.scale_y / 100.];
        let [left, width] = match self.axis {
            Axis::Y => [0., cell.bounds[3] / sy],
            Axis::X => {
                let local = span.map(|x| (x - cell.position[0]) / sx);
                [local[0], local[1] - local[0]]
            }
        };
        if width <= 0. {
            return Err("lyric gradient needs a positive measured extent".into());
        }
        let ramp = self.ramp(left, width);
        let local_fill = || {
            if matches!(self.axis, Axis::X) {
                let [x, _, w, _] = cell.ink.unwrap_or(cell.bounds);
                let origin = cell.position[0];
                crate::gradient::ramp::restrict(
                    &ramp,
                    [(x - origin) / sx - 1., ((x + w) - origin) / sx + 1.],
                )
            } else {
                ramp.clone()
            }
        };
        let (fill, outline) = match self.channel {
            Channel::Fill => (Some(local_fill()), None),
            Channel::Outline => (None, Some(ramp)),
            Channel::Both => (Some(local_fill()), Some(ramp)),
        };
        Ok(Gradient::local(self.axis, fill, outline))
    }
}

type GlyphPaints = HashMap<(usize, usize), [Option<Gradient>; 2]>;

#[derive(Clone, Default)]
pub(super) struct Paints(Option<Rc<GlyphPaints>>);

impl Paints {
    pub(super) fn prepare(
        plan: &TrackLayout,
        states: [Option<&Settings>; 2],
    ) -> Result<Self, Error> {
        if states.iter().all(Option::is_none) {
            return Ok(Self::default());
        }
        for s in states.iter().flatten() {
            s.validate()?;
        }
        let mut paints = HashMap::new();
        for line in &plan.lines {
            let layout = &line.layout;
            let span = layout
                .body
                .cells
                .iter()
                .filter_map(|c| c.ink)
                .filter(|r| r[2] > 0.)
                .map(|[x, _, w, _]| [x, x + w])
                .reduce(|a, b| [a[0].min(b[0]), a[1].max(b[1])])
                .unwrap_or([
                    layout.body.bounds[0],
                    layout.body.bounds[0] + layout.body.bounds[2],
                ]);
            let chars: Vec<_> = layout.body.text.chars().collect();
            let mut cells = layout.body.cells.iter().peekable();
            let mut readings = layout.readings.iter().peekable();
            for unit in 0..layout.clocks.len() {
                let [a, b] = layout.range(unit);
                let text: String = chars[a..b].iter().collect();
                let rows: Vec<_> =
                    std::iter::from_fn(|| readings.next_if(|r| r.unit == unit)).collect();
                let reading: String = rows.iter().map(|r| r.row.text.as_str()).collect();
                let selected = states.map(|s| {
                    s.filter(|s| {
                        s.units.as_ref().is_none_or(|units| {
                            units.iter().any(|u| {
                                u.text == text && u.reading.as_ref().is_none_or(|r| *r == reading)
                            })
                        })
                    })
                });
                let body = std::iter::from_fn(|| cells.next_if(|c| c.unit == Some(unit)))
                    .map(|c| (c, &plan.style));
                let ruby = rows
                    .iter()
                    .flat_map(|r| &r.row.cells)
                    .map(|c| (c, &plan.ruby_style));
                for (cell, style) in body.chain(ruby) {
                    if selected.iter().any(Option::is_some)
                        && !cell.text.chars().all(crate::ass::whitespace)
                    {
                        let [before, after] =
                            selected.map(|s| s.map(|s| s.gradient(cell, style, span)).transpose());
                        paints.insert((line.record, cell.slot), [before?, after?]);
                    }
                }
            }
        }
        Ok(Self(Some(Rc::new(paints))))
    }

    pub(super) fn get(
        &self,
        line: &TrackLine,
        cell: &PlacedCell,
        waiting: bool,
    ) -> Option<Gradient> {
        self.0.as_ref()?.get(&(line.record, cell.slot))?[usize::from(!waiting)].clone()
    }
}
