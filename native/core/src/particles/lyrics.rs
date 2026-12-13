//! Attach note-triggered ornament flights to the body glyphs before row allocation.
use super::{schedule, stars, Kind, Plan, Request};
use crate::ruby_layout::source::{EventLayout, Style};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Preset {
    #[serde(default = "none")]
    pub kind: String,
    #[serde(default = "size")]
    size: f64,
    rate: Option<f64>,
    #[serde(default)]
    seed: Option<i64>,
    #[serde(default = "stars::budget")]
    max_particles: usize,
    colors: Option<Vec<u32>>,
    #[serde(default)]
    pub(crate) reserve_lifetime: bool,
}
fn size() -> f64 {
    0.40
}

fn none() -> String {
    "none".into()
}
impl Default for Preset {
    fn default() -> Self {
        Self {
            kind: none(),
            size: size(),
            rate: None,
            seed: None,
            max_particles: stars::budget(),
            colors: None,
            reserve_lifetime: false,
        }
    }
}

pub(crate) struct Flight {
    pub birth: f64,
    pub slot: usize,
    pub timed: bool,
    pub position: [f64; 2],
    pub color: Option<u32>,
    pub plan: Plan,
}
impl Flight {
    pub fn window(&self) -> [f64; 2] {
        let first = self.birth + self.plan.delay;
        [first, first + self.plan.duration]
    }
}

impl Preset {
    pub fn flights(
        &self,
        layout: &EventLayout,
        style: &Style,
        line: usize,
        display: [f64; 2],
        phases: schedule::Phases,
        transition_clocks: Option<&[Option<[f64; 2]>]>,
    ) -> Result<Vec<Flight>, &'static str> {
        if self.size <= 0. || self.colors.as_ref().is_some_and(Vec::is_empty) {
            return Err("invalid lyric particle size or palette");
        }
        let mut colors = self.colors.as_deref().unwrap_or(&[]);
        if colors.len() == 2 && colors[0] == colors[1] {
            colors = &colors[..1];
        }
        let palette = colors.len().max(1);
        let glyphs: Vec<_> = layout
            .body
            .cells
            .iter()
            .map(|c| {
                let notes = c
                    .unit
                    .into_iter()
                    .flat_map(|i| &layout.projection.units[i].2)
                    .map(|(s, _)| [s.3, s.4])
                    .collect();
                (
                    Some(!c.text.trim_matches(crate::ass::whitespace).is_empty()),
                    0.,
                    notes,
                )
            })
            .collect();
        let settings = schedule::Settings {
            entry: (phases.entry.0.into(), phases.entry.1),
            exit: (phases.exit.0.into(), phases.exit.1),
            stagger: phases.stagger,
            display,
            decoration: self.kind.clone(),
            rate: self.rate,
            max_particles: self.max_particles,
        };
        let mut flights = Vec::new();
        let transitions = transition_clocks.is_some();
        let post = transition_clocks.unwrap_or_default();
        for schedule::Burst(i, kind, birth, duration, count, phase, offset) in
            settings.schedule(&glyphs, post)?
        {
            let entering = phase == "entry";
            let exiting = phase == "exit";
            if (entering || exiting) != transitions {
                continue;
            }
            let cell = &layout.body.cells[i];
            let line_burst = kind == "sparkle" && (!exiting || post.is_empty());
            let [x, y, w, h] = if line_burst {
                layout.body.bounds
            } else {
                cell.bounds
            };
            let [cx, cy] = cell.local_center(style);
            let [sx, sy] = cell.scale(style);
            let position = if line_burst {
                [x + w / 2., y + h / 2.]
            } else {
                [cell.position[0] + cx * sx, cell.position[1] + cy * sy]
            };
            let seed = self
                .seed
                .map_or(phases.seed, |n| n as u32)
                .wrapping_add(((line & 0xffff) as u32) * 0x9e37)
                .wrapping_add(offset as u32);
            let size = cell.em * self.size;
            let mut add = |variant, plan| {
                flights.push(Flight {
                    birth,
                    slot: if line_burst { usize::MAX } else { i },
                    timed: !transitions,
                    position,
                    color: colors.get(variant).copied(),
                    plan,
                })
            };
            if let Some(kind) = stars::Kind::named(kind) {
                let burst = stars::Burst {
                    kind,
                    seed: i64::from(seed),
                    count,
                    max_particles: self.max_particles,
                    bounds: [w, h],
                    size,
                    duration,
                    exiting,
                };
                for star in burst.stars(palette)? {
                    add(star.variant, star.plan);
                }
            } else {
                let kind = Kind::named(kind).ok_or("unknown lyric particle decoration")?;
                for variant in 0..palette.min(count) {
                    for index in 0..(count - variant).div_ceil(palette) {
                        let seed = seed
                            .wrapping_add(index as u32)
                            .wrapping_add((variant as u32).wrapping_mul(0x9e37));
                        let request = Request {
                            kind,
                            seed: i64::from(seed),
                            index,
                            size,
                            em: cell.em,
                            bounds: [w, h],
                            duration,
                            entering,
                            exiting,
                        };
                        if let Some(plan) = request.plan()? {
                            add(variant, plan);
                        }
                    }
                }
            }
        }
        Ok(flights)
    }
}
