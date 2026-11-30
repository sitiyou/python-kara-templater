//! Schedule lyric particle bursts against the placed row and its original body notes.
use serde::{Deserialize, Serialize};
type Result<T> = std::result::Result<T, &'static str>;
const TRANSITIONS: [&str; 8] = [
    "sparkle",
    "assemble_in",
    "dissolve_out",
    "ripple",
    "note",
    "petal",
    "snow",
    "snow_solid",
];

pub(crate) fn transition_kind(name: &str) -> Option<&'static str> {
    TRANSITIONS.iter().copied().find(|kind| *kind == name)
}

#[derive(Default, Clone, Copy)]
pub(crate) struct Phases {
    pub entry: (&'static str, f64),
    pub exit: (&'static str, f64),
    pub stagger: f64,
    pub seed: u32,
}
impl Phases {
    pub fn active(&self) -> bool {
        [self.entry, self.exit]
            .iter()
            .any(|(k, t)| *t > 0. && transition_kind(k).is_some())
    }
}
fn transition(
    kind: &str,
    total: f64,
    enter: bool,
    display: [f64; 2],
    last: f64,
    stagger: f64,
    cell: [usize; 2],
) -> [f64; 2] {
    let [i, count] = cell;
    let window = (total * 1000.).round_ties_even().max(1.);
    let scale = window / 600.;
    let [mut start, end] = display.map(|t| (t * 1000.).round_ties_even());
    let done = (last * 1000.).round_ties_even();
    let (birth, duration) = match kind {
        "sparkle" if enter => (start, (700. * scale).trunc()),
        "sparkle" => {
            let b = (end - 120.).min(done.max(end - window));
            (b, end - b)
        }
        "snow" | "snow_solid" => {
            let (birth, finish) = if enter {
                (
                    start - (200. * scale).trunc(),
                    start + window + (250. * scale).trunc(),
                )
            } else {
                ((end - window).max(done), end + (300. * scale).trunc())
            };
            (birth, finish - birth)
        }
        _ => {
            let life = match kind {
                "petal" => 900.,
                "note" => 800.,
                "ripple" => 600.,
                _ => 320.,
            };
            let spread = 600. * stagger;
            let gaps = count.saturating_sub(1).max(1) as f64;
            let mut step = ((spread / gaps).floor() * scale).trunc();
            let travel = (life * scale).trunc().max(1.);
            if !enter {
                start = done.max(end - ((spread + life) * scale).trunc());
                if kind != "dissolve_out" {
                    start = start.min(end - 120.);
                }
                step = step.min(((end - start - travel).max(0.) / gaps).floor());
                if kind == "ripple" {
                    step = (step * scale).trunc();
                }
            }
            (start + i as f64 * step, travel)
        }
    };
    [birth / 1000., duration / 1000.]
}

fn decoration(kind: &str) -> Result<(f64, usize)> {
    Ok(match kind {
        "ripple" => (0.60, 3),
        "twinkle" => (0.70, 7),
        "twinkle_classic" => (0.70, 3),
        "note" => (0.80, 3),
        "petal" => (0.90, 4),
        "snow" | "snow_solid" => (1.10, 4),
        _ => return Err("unknown lyric particle decoration"),
    })
}

fn seed(kind: &str, enter: bool, index: usize) -> usize {
    let (a, b) = match kind {
        "sparkle" => return if enter { 1 } else { 3 },
        "ripple" => (2, 4),
        "note" => (6, 8),
        "assemble_in" | "dissolve_out" => (7, 9),
        "petal" => (10, 11),
        _ => (12, 13),
    };
    index + if enter { a } else { b }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Settings {
    pub entry: (String, f64),
    pub exit: (String, f64),
    pub display: [f64; 2],
    pub stagger: f64,
    pub decoration: String,
    pub rate: Option<f64>,
    pub max_particles: usize,
}
#[derive(Serialize)]
pub(crate) struct Burst<'a>(
    pub usize,
    pub &'a str,
    pub f64,
    pub f64,
    pub usize,
    pub &'static str,
    pub usize,
);

// None is a nontext target. Some(false) keeps entrance/exit bursts for a blank glyph.
pub(crate) type Glyph = (Option<bool>, f64, Vec<[f64; 2]>);
impl Settings {
    pub fn schedule<'a>(&'a self, glyphs: &[Glyph]) -> Result<Vec<Burst<'a>>> {
        let [start, stop] = self.display;
        if stop < start
            || self.max_particles == 0
            || !(0. ..1.).contains(&self.stagger)
            || self.rate.is_some_and(|r| r <= 0.)
        {
            return Err("invalid lyric particle schedule");
        }
        let last = glyphs
            .iter()
            .flat_map(|(_, delay, notes)| notes.iter().map(move |n| n[1] + delay))
            .reduce(f64::max)
            .unwrap_or(start);
        let timing = if self.decoration == "none" {
            None
        } else {
            Some(decoration(&self.decoration)?)
        };
        let mut out = Vec::new();
        let mut remaining = self.max_particles;
        let mut push = |burst: Burst<'a>| -> Result<()> {
            remaining = remaining
                .checked_sub(burst.4)
                .ok_or("karaoke particle budget exceeded before construction")?;
            out.push(burst);
            Ok(())
        };
        for (i, (visible, delay, notes)) in glyphs.iter().enumerate() {
            let Some(visible) = visible else { continue };
            for (enter, (kind, total)) in [(true, &self.entry), (false, &self.exit)] {
                if *total <= 0.
                    || !TRANSITIONS.contains(&kind.as_str())
                    || kind == "sparkle" && i != 0
                {
                    continue;
                }
                let [birth, duration] = transition(
                    kind,
                    *total,
                    enter,
                    self.display,
                    last,
                    self.stagger,
                    [i, glyphs.len()],
                );
                let count = match kind.as_str() {
                    "sparkle" => 14,
                    "assemble_in" | "dissolve_out" => 7,
                    _ => 3,
                };
                push(Burst(
                    i,
                    kind,
                    birth,
                    duration,
                    count,
                    if enter { "entry" } else { "exit" },
                    seed(kind, enter, i),
                ))?;
            }
            if let Some((duration, default_count)) = timing.filter(|_| *visible) {
                for &[a, b] in notes {
                    if b <= a {
                        continue;
                    }
                    let count = self
                        .rate
                        .filter(|_| self.decoration != "ripple")
                        .map_or(default_count, |rate| {
                            ((b - a) * rate).ceil().max(1.) as usize
                        });
                    push(Burst(
                        i,
                        &self.decoration,
                        a + delay,
                        duration,
                        count,
                        "timing",
                        i + 5,
                    ))?;
                }
            }
        }
        Ok(out)
    }
}

#[derive(Deserialize)]
struct Request {
    #[serde(flatten)]
    settings: Settings,
    glyphs: Vec<Glyph>,
}
/// # Safety
/// ptr spans len bytes. Free the returned status-prefixed JSON with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_particle_schedule(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| {
            serde_json::to_value(r.settings.schedule(&r.glyphs).map_err(str::to_owned)?)
                .map_err(|e| e.to_string())
        });
    crate::ass::response(result, &mut *out)
}
