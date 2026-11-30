//! Copies and clocks for the horizontal glow echo and stretch contour bands.
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

const HALO: [[f64; 2]; 5] = [
    [0.10, 0.42],
    [0.22, 0.24],
    [0.38, 0.14],
    [0.58, 0.08],
    [0.82, 0.045],
];

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Kind {
    Glow,
    Stretch,
}
impl Kind {
    pub fn of(name: &str) -> Option<Self> {
        match name {
            "glow_in" | "glow_out" => Some(Self::Glow),
            "stretch_in" | "stretch_out" => Some(Self::Stretch),
            _ => None,
        }
    }
    pub fn copies(self) -> Vec<[f64; 2]> {
        match self {
            Self::Glow => (-14_i32..0)
                .chain(1..=14)
                .map(|i| [f64::from(i), 0.82_f64.powf(f64::from(i.abs()))])
                .collect(),
            Self::Stretch => HALO.to_vec(),
        }
    }
    pub fn clock(
        self,
        display: [f64; 2],
        entering: bool,
        total: f64,
        stagger: f64,
        index: usize,
        count: usize,
    ) -> [f64; 2] {
        let start = if entering {
            display[0]
        } else {
            display[1] - total
        };
        let offset = match self {
            Self::Glow => 0.,
            Self::Stretch => total * stagger * index as f64 / count.saturating_sub(1).max(1) as f64,
        };
        [start + offset, total * (1. - stagger)]
    }
}

pub(crate) fn scales_border(entry: (&str, f64), exit: (&str, f64)) -> bool {
    [entry, exit].iter().any(|&(kind, duration)| {
        duration > 0.
            && matches!(
                kind,
                "char_drip" | "spin_flip" | "stretch_in" | "stretch_out"
            )
    })
}

/// The preset clock follows each reading's body host. Individual staggering
/// uses a separate ordinal sequence for body and ruby.
pub(crate) struct Underpaint {
    body: usize,
    individual: bool,
    positions: Vec<(usize, usize)>,
}
impl Underpaint {
    pub fn new(
        exit: (&str, f64),
        individual: bool,
        glyphs: impl Iterator<Item = (bool, usize)> + Clone,
    ) -> Result<Option<Self>, &'static str> {
        if exit.1 <= 0. || !matches!(exit.0, "char_fade" | "spin_flip") {
            return Ok(None);
        }
        let mut counts = [0usize; 2];
        for (reading, _) in glyphs.clone() {
            counts[usize::from(reading)] += 1;
        }
        let mut ordinals = [0; 2];
        let mut positions = Vec::with_capacity(counts.iter().sum());
        for (reading, host) in glyphs {
            let role = usize::from(reading);
            if individual {
                positions.push((ordinals[role], counts[role]));
                ordinals[role] += 1;
            } else if host < counts[0] {
                positions.push((host, counts[0]));
            } else {
                return Err("invalid ornament body host");
            }
        }
        Ok(Some(Self {
            body: counts[0],
            individual,
            positions,
        }))
    }

    pub fn times(&self, end: f64, duration: f64, ratio: f64) -> Vec<f64> {
        let stagger = super::Stagger::new(duration * ratio, self.body);
        let first = end - duration * (1. - ratio);
        self.positions
            .iter()
            .map(|&(index, count)| first + stagger.offset(index, count, true, self.individual))
            .collect()
    }
}

pub(crate) struct Phase {
    pub entering: bool,
    pub kind: Kind,
    pub total: f64,
    pub copies: Vec<[f64; 2]>,
}
pub(crate) fn phases<'a>(
    entry: (&'a str, f64),
    exit: (&'a str, f64),
) -> impl Iterator<Item = Phase> + 'a {
    [(true, entry), (false, exit)]
        .into_iter()
        .filter_map(|(entering, (name, total))| {
            let kind = Kind::of(name)?;
            (total > 0.).then(|| Phase {
                entering,
                kind,
                total,
                copies: kind.copies(),
            })
        })
}

/// Plan decorations after row allocation. Reading glyphs may be interleaved
/// with body glyphs. Each reading names its body host, including silent cells.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Row {
    display: [f64; 2],
    entry: (String, f64),
    exit: (String, f64),
    stagger: f64,
    individual_exit: bool,
    glyphs: Vec<(bool, usize)>,
}
impl Row {
    pub fn plan(&self) -> Result<Value, &'static str> {
        let entry = (self.entry.0.as_str(), self.entry.1);
        let exit = (self.exit.0.as_str(), self.exit.1);
        super::window(entry.0, entry.1, true)?;
        super::window(exit.0, exit.1, false)?;
        if self.display[1] < self.display[0] || !(0. ..1.).contains(&self.stagger) {
            return Err("invalid ornament row clock");
        }
        let body = self.glyphs.iter().filter(|g| !g.0).count();
        let release = Underpaint::new(exit, self.individual_exit, self.glyphs.iter().copied())?;
        let releases = release.map(|p| p.times(self.display[1], exit.1, self.stagger));
        let passes: Vec<_> = phases(entry, exit)
            .map(|p| {
                let clocks: Vec<_> = (0..body)
                    .map(|i| p.kind.clock(self.display, p.entering, p.total, self.stagger, i, body))
                    .collect();
                json!({"kind": p.kind, "entering": p.entering, "clocks": clocks, "copies": p.copies})
            })
            .collect();
        let scale_border = scales_border(entry, exit);
        Ok(json!({
            "scaleBorder": scale_border,
            "releases": releases,
            "passes": passes,
        }))
    }
}

#[derive(Deserialize)]
pub(super) struct Request {
    ornament: Kind,
    clock: Option<([f64; 2], bool, f64, f64, usize, usize)>,
}
impl Request {
    pub fn resolve(self) -> Result<Value, &'static str> {
        match self.clock {
            Some((display, enter, total, stagger, index, count)) => {
                if display[1] < display[0]
                    || total < 0.
                    || !(0. ..1.).contains(&stagger)
                    || index >= count
                {
                    return Err("invalid transition ornament clock");
                }
                Ok(json!(self
                    .ornament
                    .clock(display, enter, total, stagger, index, count)))
            }
            None => Ok(json!(self.ornament.copies())),
        }
    }
}
#[no_mangle]
pub extern "C" fn kara_stretch_pen(entering: u32, p: f64, width: f64) -> f64 {
    stretch_pen(entering != 0, p, width)
}

pub(crate) fn stretch_pen(entering: bool, p: f64, width: f64) -> f64 {
    let q = p * p * (3. - 2. * p);
    width
        * if entering {
            1.2 - 0.5 * q
        } else {
            0.7 + 0.8 * q
        }
}

pub(crate) const FLASH_SECONDS: f64 = 0.24;

pub(crate) fn flash_ink(width: f64, window: f64, p: f64) -> [f64; 2] {
    let level = (1. - p * window / FLASH_SECONDS).max(0.);
    [0.85 * level, width * (0.5 + 0.3 * level)]
}

/// # Safety
/// out refers to space for two doubles (opacity and contour pen).
#[no_mangle]
pub unsafe extern "C" fn kara_flash_ink(
    width: f64,
    window: f64,
    progress: f64,
    out: *mut [f64; 2],
) {
    *out = flash_ink(width, window, progress);
}
