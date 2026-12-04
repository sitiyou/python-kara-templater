//! Schedule the portable fade and affine glyph transitions against allocated rows.
use super::{durations, Anchor, Binding, Clock, Request};
use crate::particles::schedule::{transition_kind, Phases};
use crate::ruby_layout::source::{EventLayout, PlacedCell, Style};
use crate::timeline::Rate;
use serde::Deserialize;

fn none() -> String {
    "none".into()
}
fn seconds() -> f64 {
    0.3
}
fn stagger() -> f64 {
    7. / 12.
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Preset {
    #[serde(default = "none")]
    entry: String,
    pub(crate) morph: Option<f64>,
    #[serde(default = "none")]
    exit: String,
    #[serde(default = "seconds")]
    entry_duration: f64,
    #[serde(default = "seconds")]
    exit_duration: f64,
    #[serde(default = "stagger")]
    stagger: f64,
    #[serde(default)]
    entry_unit: Unit,
    #[serde(default)]
    exit_unit: Unit,
    #[serde(default)]
    seed: i64,
}
#[derive(Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Unit {
    #[default]
    Preset,
    Character,
}

pub(crate) struct Playback {
    pub effect: &'static str,
    pub start: f64,
    pub duration: f64,
    pub parameters: Vec<f64>,
    pub progress: [f64; 2],
    pub rate: Rate,
    pub pivot: Option<[f64; 2]>,
}
#[derive(Default)]
pub(crate) struct PlaybackSet {
    pub line: Vec<Playback>,
    pub releases: Vec<f64>,
    pub scale_border: bool,
    pub pulse_resume: Option<f64>,
    pub pulse_end: Option<f64>,
    glyphs: Vec<Vec<Playback>>,
}
impl PlaybackSet {
    pub(crate) fn push(&mut self, slot: usize, rule: Playback) {
        if self.glyphs.len() <= slot {
            self.glyphs.resize_with(slot + 1, Vec::new);
        }
        self.glyphs[slot].push(rule);
    }
    pub fn glyph(&self, slot: usize) -> &[Playback] {
        self.glyphs.get(slot).map_or(&[], Vec::as_slice)
    }
}
#[derive(Default)]
pub(crate) struct Schedule {
    pub enter: f64,
    pub exit: f64,
    pub authored: [f64; 2],
    pub required: Option<[f64; 2]>,
    pulse_resume: Option<f64>,
    rules: Vec<(Binding, &'static str)>,
    adaptive: bool,
    zoom: bool,
    underpaint: Option<super::ornament::Underpaint>,
    pub phases: Phases,
}
impl Preset {
    pub fn has_particles(&self) -> bool {
        transition_kind(&self.entry).is_some() || transition_kind(&self.exit).is_some()
    }
    pub(crate) fn schedule(
        &self,
        layout: &EventLayout,
        timing: [f64; 2],
        display: [f64; 2],
        [adaptive, vertical, zoom]: [bool; 3],
        edges: [bool; 2],
    ) -> Result<Schedule, &'static str> {
        let kind = |name: &str, entering: bool| {
            if let Some(k) = transition_kind(name) {
                super::window(k, 0., entering)?;
                return Ok(if vertical { "none" } else { k });
            }
            Ok(match name {
                "none" => "none",
                "fade" => "fade",
                "rise" => "rise",
                "slide_in" if entering => "slide_in",
                "four_way_in" if entering => "four_way_in",
                "slide_out" if !entering => "slide_out",
                "wave_in" if entering && !vertical => "wave_in",
                "tracking_in" if entering && !vertical => "tracking_in",
                "wave_in" | "tracking_in" if vertical && entering => "none",
                "stretch_in" if entering => {
                    if vertical {
                        "none"
                    } else {
                        "stretch_in"
                    }
                }
                "stretch_out" if !entering => {
                    if vertical {
                        "none"
                    } else {
                        "stretch_out"
                    }
                }
                "glow_in" if entering => {
                    if vertical {
                        "none"
                    } else {
                        "glow_in"
                    }
                }
                "glow_out" if !entering => {
                    if vertical {
                        "none"
                    } else {
                        "glow_out"
                    }
                }
                "utopia" if vertical => "none",
                "utopia" => "utopia",
                "scatter_out" | "converge_out" if vertical && !entering => "none",
                "scatter_out" if !entering => "scatter_out",
                "converge_out" if !entering => "converge_out",
                "char_fade" if !vertical => "char_fade",
                "char_drip" if !vertical => "char_drip",
                "tilt_pop" if entering && !vertical => "tilt_pop",
                "spin_flip" if !vertical => "spin_flip",
                "char_drip" | "char_fade" | "spin_flip" | "tilt_pop" if vertical => "none",
                _ => return Err("unsupported source track transition"),
            })
        };
        let entry = kind(if edges[0] { &self.entry } else { "none" }, true)?;
        let exit = kind(if edges[1] { &self.exit } else { "none" }, false)?;
        let [entrance, departure, release] = durations(&Clock {
            entry: entry.into(),
            exit: exit.into(),
            entry_duration: self.entry_duration,
            exit_duration: self.exit_duration,
            zoom,
            timing: Some(timing),
        })?;
        let authored = [
            display[0].min((timing[0] - entrance).max(0.)),
            display[1].max(timing[1] + release + departure),
        ];
        let departures = exit == "utopia" && self.exit_unit == Unit::Preset && departure > 0.;
        let mut glyphs = Vec::new();
        let mut hosts = vec![None; layout.clocks.len()];
        for cell in &layout.body.cells {
            let mut done = None;
            if let Some(unit) = cell.unit {
                hosts[unit].get_or_insert(cell.slot);
                if departures {
                    done = layout.projection.units[unit]
                        .2
                        .iter()
                        .map(|(span, _)| span.4)
                        .reduce(f64::max);
                }
            }
            glyphs.push((
                false,
                cell.slot,
                cell.unit,
                done,
                departures && !cell.text.trim_matches(crate::ass::whitespace).is_empty(),
            ));
        }
        for row in &layout.readings {
            let host = hosts[row.unit].ok_or("missing body host for reading")?;
            glyphs.extend(
                row.row
                    .cells
                    .iter()
                    .map(|_| (true, host, Some(row.unit), None, false)),
            );
        }
        let underpaint = super::ornament::Underpaint::new(
            (exit, departure),
            self.exit_unit == Unit::Character,
            glyphs.iter().map(|g| (g.0, g.1)),
        )?;
        let rules = Request {
            entry: (entry.into(), entrance, self.entry_unit == Unit::Character),
            exit: (exit.into(), departure, self.exit_unit == Unit::Character),
            first: timing[0],
            display: authored,
            stagger: self.stagger,
            release,
            adaptive,
            glyphs,
        }
        .bindings()?;
        let mut schedule = Schedule {
            authored,
            phases: Phases {
                entry: (entry, entrance),
                exit: (exit, departure),
                stagger: self.stagger,
                seed: self.seed as u32,
            },
            pulse_resume: (timing[0] < entrance).then_some(authored[0] + entrance + 0.01),
            adaptive,
            zoom,
            underpaint,
            ..Default::default()
        };
        for rule in rules {
            let Binding(_, entering, _, at, duration, offset, ..) = rule;
            match at {
                Anchor::Display("enter") => schedule.enter = schedule.enter.max(offset + duration),
                Anchor::Display(_) => schedule.exit = schedule.exit.max(duration - offset),
                Anchor::Time(t) if !adaptive => {
                    let span = [t + offset, t + offset + duration];
                    schedule.required = Some(
                        schedule
                            .required
                            .map_or(span, |[a, b]| [a.min(span[0]), b.max(span[1])]),
                    );
                }
                _ => (),
            }
            schedule
                .rules
                .push((rule, if entering { entry } else { exit }));
        }
        Ok(schedule)
    }
}

impl Schedule {
    pub(crate) fn stationary(authored: [f64; 2]) -> Self {
        Self {
            authored,
            ..Self::default()
        }
    }

    pub fn fitted_phases(&self, timing: [f64; 2], display: [f64; 2]) -> Phases {
        let mut phases = self.phases;
        let [enter, exit] = self.fit(timing, display);
        phases.entry.1 *= enter;
        phases.exit.1 *= exit;
        phases
    }
    pub fn fit(&self, timing: [f64; 2], display: [f64; 2]) -> [f64; 2] {
        crate::track_window::transition_fit(timing, display, [self.enter, self.exit], self.adaptive)
    }
    pub(crate) fn playback(
        &self,
        layout: &EventLayout,
        [style, ruby]: [&Style; 2],
        script_height: u32,
        timing: [f64; 2],
        display: [f64; 2],
        row: usize,
    ) -> PlaybackSet {
        if self.rules.is_empty() {
            return PlaybackSet::default();
        }
        let mut cells: Vec<(&PlacedCell, &Style, Option<f64>)> =
            layout.body.cells.iter().map(|c| (c, style, None)).collect();
        let mut bounds = vec![None::<[f64; 4]>; layout.clocks.len()];
        for c in &layout.body.cells {
            if let Some(unit) = c.unit {
                let [x, y, w, h] = c.bounds;
                let rect = [x, y, x + w, y + h];
                bounds[unit] = Some(bounds[unit].map_or(rect, |[a, b, r, t]| {
                    [a.min(x), b.min(y), r.max(x + w), t.max(y + h)]
                }));
            }
        }
        let mut edges: Vec<_> = bounds
            .iter()
            .map(|b| b.map_or([f64::INFINITY, f64::NEG_INFINITY], |[x, _, r, _]| [x, r]))
            .collect();
        for row in &layout.readings {
            let [x, _, w, _] = row.row.bounds;
            let edge = &mut edges[row.unit];
            *edge = [edge[0].min(x), edge[1].max(x + w)];
        }
        let mut pivots: Vec<_> = layout.body.cells.iter().map(|c| c.unit).collect();
        for row in &layout.readings {
            let [x, r] = edges[row.unit];
            for cell in &row.row.cells {
                cells.push((cell, ruby, Some((x + r) / 2.)));
                pivots.push(Some(row.unit));
            }
        }
        let [enter, exit] = self.fit(timing, display);
        let entry_phase = (self.phases.entry.0, self.phases.entry.1 * enter);
        let exit_phase = (self.phases.exit.0, self.phases.exit.1 * exit);
        let mut out = PlaybackSet {
            scale_border: super::ornament::scales_border(entry_phase, exit_phase),
            releases: self
                .underpaint
                .as_ref()
                .filter(|_| exit_phase.1 > 0.)
                .map_or_else(Vec::new, |p| {
                    p.times(display[1], exit_phase.1, self.phases.stagger)
                }),
            line: Vec::new(),
            pulse_resume: self.pulse_resume,
            pulse_end: self
                .adaptive
                .then_some(timing[1].max(display[1] - self.exit * exit)),
            glyphs: (0..cells.len()).map(|_| Vec::new()).collect(),
        };
        let window = crate::bindings::FitWindow {
            scales: [enter, exit],
            display: display[1],
            timing: timing[1],
            release: display[1] - self.exit * exit,
            adaptive: self.adaptive,
        };
        for (
            Binding(
                target,
                entering,
                hide,
                at,
                duration,
                offset,
                host,
                individual,
                shared_edges,
                fit_end,
            ),
            kind,
        ) in &self.rules
        {
            let Some(fitted) = window.fit(*at, *duration, *offset, false, *fit_end, true) else {
                continue;
            };
            let [start, duration] = fitted.absolute(display);
            let target = usize::try_from(*target).ok();
            let body_len = layout.body.cells.len();
            let (em, ordinal, count) = host.or(target).map_or((layout.em, 0, 1), |i| {
                let (ordinal, count) = if i < body_len {
                    (i, body_len)
                } else {
                    (i - body_len, cells.len() - body_len)
                };
                (cells[i].0.em, ordinal, count)
            });
            let (em, ordinal) = if *kind == "four_way_in" {
                // All body and ruby glyphs in one unit share a direction and travel.
                (
                    layout.em,
                    target.and_then(|slot| pivots[slot]).unwrap_or(ordinal),
                )
            } else {
                (em, ordinal)
            };
            let mut center = [0.; 2];
            let mut baseline = center;
            let mut shared_center = None;
            let mut right = 0.;
            let mut body_delta = None;
            if let Some(slot) = target {
                let (cell, style, shared) = cells[slot];
                center = cell.local_center(style);
                baseline = cell.baseline_pivot;
                let sx = style.scale_x / 100.;
                shared_center = shared
                    .filter(|_| *shared_edges)
                    .map(|x| (x - cell.position[0]) / sx);
                let [x, _, w, _] = cell.bounds;
                let edge = pivots[slot]
                    .filter(|_| *shared_edges)
                    .map_or(x + w, |unit| edges[unit][1]);
                right = (edge - cell.position[0]) / sx;
                if slot < body_len {
                    let [left, _, width, _] = layout.body.bounds;
                    body_delta = Some((left + width / 2.) - (x + w / 2.));
                }
            }
            let motion = super::motion::Target {
                kind,
                entering: *entering,
                hide: *hide,
                center,
                baseline,
                centered: *individual || self.zoom,
                shared_center,
                right,
                body_delta,
                em,
                ordinal,
                count,
                height: script_height.into(),
                seed: self.phases.seed,
                row,
            }
            .motion();
            let group = match target {
                Some(slot) => &mut out.glyphs[slot],
                None => &mut out.line,
            };
            group.push(Playback {
                effect: motion.effect,
                start,
                duration,
                parameters: motion.parameters,
                pivot: target
                    .and_then(|slot| bounds[pivots[slot]?])
                    .map(|[x, y, r, b]| [x + (r - x) / 2., y + (b - y) / 2.]),
                progress: [0., 1.],
                rate: motion.rate,
            });
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use crate::{font::Font, pages::source::Track};
    use serde_json::json;

    #[test]
    fn four_way_entry_moves_whole_lyric_units_and_their_readings_together() {
        let font = Font::new(
            include_bytes!("../../../../tests/fonts/KaraTestPrimary.ttf"),
            0,
        )
        .unwrap();
        let source = r"[Script Info]
PlayResX: 320
PlayResY: 180
[Events]
Format: Start, End, Text
Dialogue: 0:00:01.00,0:00:02.00,{\k25}AA|AA{\k25}A{\k25}A{\k25}A";
        let track: Track = serde_json::from_value(json!({
            "source": source,
            "layout": {"size": 32},
            "transitions": {"entry": "four_way_in", "entryDuration": 0.6}
        }))
        .unwrap();
        let plan = track
            .prepare(&[&font], &[&font], |_, timing| timing)
            .unwrap();
        let line = &plan.lines[0];
        let playback = line.schedule.playback(
            &line.layout,
            [&plan.style, &plan.ruby_style],
            plan.height,
            [1., 2.],
            [0.8, 2.],
            0,
        );
        let directions = [[-1., 0.], [0., -1.], [0., 1.], [1., 0.]];
        assert_eq!(line.layout.body.cells.len(), 5);
        assert_eq!(line.layout.readings.len(), 1);
        assert_eq!(line.layout.readings[0].row.cells.len(), 2);
        let cells = line
            .layout
            .body
            .cells
            .iter()
            .chain(line.layout.readings.iter().flat_map(|row| &row.row.cells));
        for (cell, unit) in cells.zip([0, 0, 1, 2, 3, 0, 0]) {
            let [slide] = playback.glyph(cell.slot) else {
                panic!("each glyph needs one slide");
            };
            assert_eq!(slide.effect, "Slide");
            assert!((slide.start - 0.8).abs() < 1e-9);
            assert!((slide.duration - 0.2).abs() < 1e-9);
            let [x, y] = directions[unit];
            assert_eq!(
                slide.parameters,
                [x * 0.6 * line.layout.em, y * 0.85 * line.layout.em, 1., 0.]
            );
        }
    }

    #[test]
    fn handoff_refits_the_waiting_mask_on_the_allocated_glyph_clock() {
        let font = Font::new(
            include_bytes!("../../../../tests/fonts/KaraTestPrimary.ttf"),
            0,
        )
        .unwrap();
        let source = r"[Script Info]
PlayResX: 320
PlayResY: 180
[Events]
Format: Start, End, Text
Dialogue: 0:00:01.00,0:00:02.00,{\k50}A|AA{\k25}A{\k25}A";
        let track: Track = serde_json::from_value(json!({
            "source": source, "layout": {"size": 32},
            "transitions": {"entry": "none", "exit": "spin_flip", "stagger": 0.5}
        }))
        .unwrap();
        let plan = track.prepare(&[&font], &[&font], |_, _| [0.; 2]).unwrap();
        let line = &plan.lines[0];
        assert_eq!(line.layout.body.cells.len(), 3);
        assert_eq!(line.layout.readings[0].row.cells.len(), 2);
        let play = |room: f64| {
            line.schedule.playback(
                &line.layout,
                [&plan.style, &plan.ruby_style],
                plan.height,
                [1., 2.],
                [1., 2. + room],
                0,
            )
        };
        // A .4272 s allocation gives a .2136 s stagger spread and a .107 s
        // preset step. Scaling the previously rounded steps gives .1068 s.
        let playback = play(0.4272);
        assert!(playback.scale_border);
        let first = 2.4272 - 0.4272 * 0.5;
        let offsets = [-0.214, -0.107, 0., -0.214, -0.214];
        assert_eq!(playback.releases.len(), offsets.len());
        for (time, offset) in playback.releases.iter().zip(offsets) {
            assert!((time - (first + offset)).abs() < 1e-12, "{time}");
        }
        let cropped = play(0.);
        assert!(cropped.releases.is_empty());
        assert!(!cropped.scale_border);
    }
}
