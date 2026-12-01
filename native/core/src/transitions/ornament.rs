//! Copies and clocks for the horizontal glow echo and stretch contour bands.
use serde::{Deserialize, Serialize};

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

