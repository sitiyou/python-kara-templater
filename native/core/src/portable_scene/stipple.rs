//! Compile sampled particles into the spatial and temporal lookup used by stipple paints.
use super::{Draw, Error, GlslProgram, Motion, Plane, ShaderPaint};
use crate::path;
use std::collections::{BTreeMap, HashMap};

pub(super) const DOT_INDEX_BITS: u32 = 10;
pub(super) const TIME_BINS: usize = 8;
const TILE_SIZE: f32 = 24.;
const MAX_GRID_SIZE: [usize; 2] = [16, 8];
const RASTER_BUDGET: usize = 4_000_000;

pub(super) type Bounds = [[f32; 2]; 2];

pub(super) enum Shader {
    Wave,
    Swarm,
    Ambient,
    Vignette,
    Wake,
    Dissolve,
    Peel,
}

impl Shader {
    pub(super) fn program(self) -> GlslProgram {
        const LIBRARY: &str = include_str!(concat!(env!("OUT_DIR"), "/stipple.glsl"));
        macro_rules! particles {
            ($entry:literal) => {
                concat!(
                    "vec4 col = kara_effect_stipple_",
                    $entry,
                    "(data, local, time); ",
                    "coverage = col.a; ink = col.rgb / max(col.a, 1e-8);"
                )
            };
        }
        let source = match self {
            Self::Wave => "coverage *= kara_effect_stipple_wave(data, local, time);",
            Self::Swarm => particles!("swarm"),
            Self::Ambient => particles!("ambient"),
            Self::Vignette => particles!("vignette"),
            Self::Wake => particles!("wake"),
            Self::Dissolve => particles!("dissolve"),
            Self::Peel => "coverage *= kara_effect_stipple_peel(data, local, time);",
        };
        GlslProgram {
            source: source.into(),
            functions: LIBRARY.into(),
        }
    }
}

/// Pick one point per cell without storing every covered pixel.
pub(super) fn stratified<T: Copy>(
    pixels: impl Iterator<Item = ([i32; 2], T)>,
    rng: &mut SplitMix64,
) -> Vec<T> {
    let mut cells = BTreeMap::new();
    for (key, point) in pixels {
        let (seen, pick) = cells.entry(key).or_insert((0, point));
        *seen += 1;
        if rng.index(*seen) == 0 {
            *pick = point;
        }
    }
    cells.into_values().map(|(_, p)| p).collect()
}

pub(super) fn color_rgba(color: u32) -> [f32; 4] {
    let [r, g, b, t] = color.to_be_bytes();
    [
        f32::from(r) / 255.,
        f32::from(g) / 255.,
        f32::from(b) / 255.,
        1. - f32::from(t) / 255.,
    ]
}

fn shader_index(value: usize) -> Result<f32, Error> {
    if value > 0x00ff_ffff {
        return Err("stipple buffer exceeds the shader index range".into());
    }
    Ok(value as f32)
}

pub(super) fn sort_in_bands<T>(points: &mut [T], bands: usize, position: impl Fn(&T) -> [f32; 2]) {
    let by_axes = |a: &T, b: &T, axes: [usize; 2]| {
        let a = position(a);
        let b = position(b);
        a[axes[0]]
            .total_cmp(&b[axes[0]])
            .then_with(|| a[axes[1]].total_cmp(&b[axes[1]]))
    };
    points.sort_by(|a, b| by_axes(a, b, [0, 1]));
    let bands = bands.min(points.len().max(1));
    let size = points.len() / bands;
    for band in 0..bands {
        let end = if band + 1 == bands {
            points.len()
        } else {
            (band + 1) * size
        };
        points[band * size..end].sort_by(|a, b| by_axes(a, b, [1, 0]));
    }
}

pub(super) struct Raster {
    origin: [f64; 2],
    width: usize,
    pixels: Vec<u8>,
}

impl Raster {
    pub(super) fn new(contours: &[path::Contour], [x, y, w, h]: [f64; 4]) -> Result<Self, Error> {
        let origin = [x.floor() - 1., y.floor() - 1.];
        let width = ((x + w).ceil() + 1. - origin[0]) as usize;
        let height = ((y + h).ceil() + 1. - origin[1]) as usize;
        let pixels =
            path::raster_fill(contours, origin[0], origin[1], width, height, RASTER_BUDGET)?;
        Ok(Self {
            origin,
            width,
            pixels,
        })
    }

    pub(super) fn pixels(&self) -> impl Iterator<Item = (usize, [f64; 2])> + '_ {
        self.pixels[1..].iter().enumerate().map(|(i, _)| {
            let [x, y] = self.origin;
            (
                i,
                [
                    x + (i % self.width) as f64 + 0.5,
                    y + (i / self.width) as f64 + 0.5,
                ],
            )
        })
    }

    pub(super) fn filled(&self, index: usize) -> bool {
        self.pixels[index + 1] > 100
    }

    pub(super) fn edge(&self, index: usize) -> bool {
        if index < self.width
            || index >= self.pixels.len() - 1 - self.width
            || index.is_multiple_of(self.width)
            || (index + 1).is_multiple_of(self.width)
        {
            return true;
        }
        [index - 1, index + 1, index - self.width, index + self.width]
            .into_iter()
            .any(|i| !self.filled(i))
    }
}

pub(super) struct Grid {
    origin: [f32; 2],
    size: [f32; 2],
    count: [usize; 2],
    inv_cell: [f32; 2],
    bins: usize,
    cells: Vec<Vec<usize>>,
}

impl Grid {
    pub(super) fn new<T>(
        dots: &[T],
        bins: usize,
        bounds: impl Fn(&T, [f32; 2]) -> Option<Bounds>,
    ) -> Result<Self, Error> {
        if dots.len() > 1 << DOT_INDEX_BITS {
            return Err("too many stipple particles in one draw".into());
        }
        let mut low = [f32::INFINITY; 2];
        let mut high = [f32::NEG_INFINITY; 2];
        for b in dots.iter().filter_map(|dot| bounds(dot, [0., 1.])) {
            for axis in 0..2 {
                low[axis] = low[axis].min(b[axis][0]);
                high[axis] = high[axis].max(b[axis][1]);
            }
        }
        let origin = low.map(f32::floor);
        let size: [f32; 2] = std::array::from_fn(|axis| high[axis].ceil() - origin[axis]);
        if size
            .iter()
            .any(|&v| v <= 0. || v >= u32::MAX as f32 || !v.is_finite())
        {
            return Err("invalid stipple particle bounds".into());
        }
        let count = std::array::from_fn(|axis| {
            ((size[axis] / TILE_SIZE).ceil() as usize).clamp(1, MAX_GRID_SIZE[axis])
        });
        let inv_cell = std::array::from_fn(|axis| count[axis] as f32 / size[axis]);
        let mut grid = Self {
            origin,
            size,
            count,
            inv_cell,
            bins,
            cells: vec![Vec::new(); bins * count[0] * count[1]],
        };
        for (index, dot) in dots.iter().enumerate() {
            for bin in 0..bins {
                let phase = [bin, bin + 1].map(|i| i as f32 / bins as f32);
                let Some([x, y]) = bounds(dot, phase) else {
                    continue;
                };
                for row in grid.cell(1, y[0])..=grid.cell(1, y[1]) {
                    for col in grid.cell(0, x[0])..=grid.cell(0, x[1]) {
                        grid.cells[(bin * count[1] + row) * count[0] + col].push(index);
                    }
                }
            }
        }
        Ok(grid)
    }

    pub(super) fn cell(&self, axis: usize, position: f32) -> usize {
        (((position - self.origin[axis]) * self.inv_cell[axis]).floor() as usize)
            .min(self.count[axis] - 1)
    }

    pub(super) fn header(&self) -> [f32; 7] {
        let [x, y] = self.origin;
        let [sx, sy] = self.inv_cell;
        let [cols, rows] = self.count.map(|n| n as f32);
        [x, y, sx, sy, cols, rows, self.bins as f32]
    }

    pub(super) fn pack(&self, data: &mut Vec<f32>) -> Result<(), Error> {
        let directory = data.len();
        data.resize(directory + self.cells.len(), 0.);
        // Empty cells and neighboring cells commonly refer to the same particles.
        let mut lists = HashMap::new();
        for (index, cell) in self.cells.iter().enumerate() {
            let offset = *lists.entry(cell.as_slice()).or_insert_with(|| {
                let offset = data.len();
                data.push(cell.len() as f32);
                data.extend(cell.chunks(2).map(|pair| {
                    let high = pair.get(1).copied().unwrap_or(0);
                    (pair[0] | (high << DOT_INDEX_BITS)) as f32
                }));
                offset
            });
            data[directory + index] = shader_index(offset)?;
        }
        Ok(())
    }

    pub(super) fn draw(&self, paint: Paint<'_>) -> Result<Draw, Error> {
        let Paint {
            window: [first, stop],
            transform,
            motion,
            shader,
            mut data,
            offsets: [grid, mask_slot],
            mask,
        } = paint;
        data[grid] = shader_index(data.len())?;
        self.pack(&mut data)?;
        if mask.is_some() {
            data[mask_slot] = shader_index(data.len())?;
        }
        Ok(Draw {
            first,
            stop,
            transform,
            motion,
            _nested: (),
            animated_border: false,
            lyric_cell: None,
            wipe_waiting: false,
            fragment_clip: None,
            ancestry: Default::default(),
            layer_refs: None,
            layer_stack: None,
            clip_ref: None,
            shape_ref: None,
            material_refs: None,
            band: None,
            sweep: None,
            opacity: 1.,
            shape: None,
            gradient: None,
            clip: None,
            materials: Vec::new(),
            clock_start: Some(first),
            planes: vec![Plane {
                x: f64::from(self.origin[0]),
                y: f64::from(self.origin[1]),
                width: self.size[0] as u32,
                height: self.size[1] as u32,
                offset: 0,
                length: 0,
                solid: true,
                color: 0xffff_ff00,
                kind: 0,
            }],
            paint: Some(ShaderPaint {
                program: shader.program(),
                parameters: data.into(),
                mask: mask.cloned(),
                border: 0.,
            }),
        })
    }
}

pub(super) struct Paint<'a> {
    pub window: [f64; 2],
    pub transform: [f64; 6],
    pub motion: Option<Motion>,
    pub shader: Shader,
    pub data: Vec<f32>,
    pub offsets: [usize; 2],
    pub mask: Option<&'a path::ParticleShape>,
}

pub(super) struct SplitMix64(u64);

impl SplitMix64 {
    pub(super) fn new(seed: u64) -> Self {
        Self(seed ^ 0x9e37_79b9_7f4a_7c15)
    }

    pub(super) fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    pub(super) fn next_f32(&mut self) -> f32 {
        ((self.next_u64() >> 40) as f32) * (1.0 / ((1u32 << 24) as f32))
    }

    pub(super) fn uniform(&mut self, lo: f32, hi: f32) -> f32 {
        lo + (hi - lo) * self.next_f32()
    }

    pub(super) fn approx_normal(&mut self, sigma: f32) -> f32 {
        // Sum of 4 uniform variables gives a fast, bounded bell curve (std ≈ 0.577).
        let s = self.next_f32() + self.next_f32() + self.next_f32() + self.next_f32() - 2.0;
        s * sigma * 1.732_050_8
    }

    pub(super) fn index(&mut self, len: usize) -> usize {
        (self.next_u64() % len as u64) as usize
    }

    pub(super) fn shuffle<T>(&mut self, slice: &mut [T]) {
        for i in (1..slice.len()).rev() {
            let j = self.index(i + 1);
            slice.swap(i, j);
        }
    }
}
