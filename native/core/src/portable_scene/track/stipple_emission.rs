//! Sample glyphs once and project their particles onto a wipe time and line position.
use super::{Error, Font, PlacedCell, Role, Source, TrackLine, cell_placement};
use crate::{
    path,
    portable_scene::stipple::{Raster, SplitMix64, stratified},
};

pub(super) struct Candidate {
    pub x: f32,
    pub y: f32,
    pub time: f64,
    pub ruby: bool,
    pub peel_duration: f64,
}

struct Reservoir<T> {
    seen: usize,
    limit: usize,
    picks: Vec<T>,
}

impl<T> Reservoir<T> {
    fn new(limit: usize) -> Self {
        Self {
            seen: 0,
            limit,
            picks: Vec::with_capacity(limit),
        }
    }

    fn add(&mut self, item: T, rng: &mut SplitMix64) {
        self.seen += 1;
        if self.picks.len() < self.limit {
            self.picks.push(item);
        } else {
            let slot = rng.index(self.seen);
            if slot < self.limit {
                self.picks[slot] = item;
            }
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Sweep {
    pub projection: [f64; 2],
    pub local_y: bool,
    pub ruby: bool,
    pub peel_duration: f64,
    pub display: [f64; 2],
    pub transform: [f64; 6],
}

impl Sweep {
    pub(super) fn placement(role: &Role, cell: &PlacedCell, line: &TrackLine) -> [f64; 6] {
        cell_placement(cell, line, &role.style, &[], false).0
    }
}

pub(super) fn glyph_raster(
    role: &Role,
    cell: &PlacedCell,
    line: &TrackLine,
    fonts: &[&Font],
) -> Result<Option<Raster>, Error> {
    let draw = role.draw(cell, line, line.display, role.base);
    let Some(shape) = draw.shape else {
        return Ok(None);
    };
    let contours = match &shape.source {
        Source::Text(text) => text.contours(fonts).map_err(Error::Message)?,
        Source::Guide(path) => path.to_vec(),
        _ => return Ok(None),
    };
    let bounds = path::bounds(&contours);
    if bounds[2] <= 0. || bounds[3] <= 0. {
        return Ok(None);
    }
    Raster::new(&contours, bounds).map(Some)
}

pub(super) struct Samples {
    candidates: Reservoir<Candidate>,
    rng: SplitMix64,
}

impl Samples {
    pub(super) fn new(limit: usize, seed: u64) -> Self {
        Self {
            candidates: Reservoir::new(limit),
            rng: SplitMix64::new(seed),
        }
    }

    pub(super) fn edges(&mut self, raster: &Raster) -> Vec<[f64; 2]> {
        let mut points = Reservoir::new(self.candidates.limit.min(256));
        for (i, xy) in raster.pixels().filter(|(i, _)| raster.filled(*i)) {
            for _ in 0..if raster.edge(i) { 3 } else { 1 } {
                points.add(xy, &mut self.rng);
            }
        }
        points.picks
    }

    pub(super) fn interior(&mut self, raster: &Raster, cell_size: f64) -> Vec<[f64; 2]> {
        let pixels = raster
            .pixels()
            .filter(|(i, _)| raster.filled(*i))
            .map(|(_, xy)| (xy.map(|v| (v / cell_size).floor() as i32), xy));
        stratified(pixels, &mut self.rng)
    }

    pub(super) fn collect(
        &mut self,
        points: &[[f64; 2]],
        sweep: Sweep,
        arrival: impl Fn(f64) -> Option<f64>,
    ) {
        let Sweep {
            projection: [slope, pivot],
            local_y,
            ruby,
            peel_duration,
            display: [first, stop],
            transform: [a, b, c, d, tx, ty],
        } = sweep;
        for &point @ [x, y] in points {
            let coord = point[usize::from(local_y)] + slope * (y - pivot);
            let Some(time) = arrival(coord)
                .map(|t| first + t)
                .filter(|t| (first..stop).contains(t))
            else {
                continue;
            };
            self.candidates.add(
                Candidate {
                    x: (a * x + c * y + tx) as f32,
                    y: (b * x + d * y + ty) as f32,
                    time,
                    ruby,
                    peel_duration,
                },
                &mut self.rng,
            );
        }
    }

    pub(super) fn finish(self) -> (Vec<Candidate>, SplitMix64) {
        (self.candidates.picks, self.rng)
    }
}
