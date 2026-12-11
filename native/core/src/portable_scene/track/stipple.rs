//! Stipple particle-flow transitions between two displayed lyric rows.
use super::morph::{Glyph, Row};
use super::{Brush, Draw, Error};
use crate::{
    path,
    portable_scene::{GlslProgram, Plane, ShaderPaint, Shape},
};
use std::collections::HashMap;

const MAX_DOTS: usize = 620;
const DOT_INDEX_BITS: u32 = 10;
const _: () = assert!(MAX_DOTS <= 1 << DOT_INDEX_BITS);
const MIN_DOTS: usize = 64;
const MAX_BANDS: usize = 10;
const RASTER_BUDGET: usize = 4_000_000;
const WAVE_FEATHER: f32 = 0.22;
const TIME_BINS: usize = 8;
const MAX_GRID_SIZE: [usize; 2] = [16, 8];
const TILE_SIZE: f32 = 24.;
const CURL: [f32; 2] = [30., 52.];

struct SplitMix64(u64);

impl SplitMix64 {
    fn new(seed: u64) -> Self {
        Self(seed ^ 0x9e37_79b9_7f4a_7c15)
    }

    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    fn next_f32(&mut self) -> f32 {
        ((self.next_u64() >> 40) as f32) * (1.0 / ((1u32 << 24) as f32))
    }

    fn uniform(&mut self, lo: f32, hi: f32) -> f32 {
        lo + (hi - lo) * self.next_f32()
    }

    fn approx_normal(&mut self, sigma: f32) -> f32 {
        // Sum of 4 uniform variables gives a fast, bounded bell curve (std ≈ 0.577).
        let s = self.next_f32() + self.next_f32() + self.next_f32() + self.next_f32() - 2.0;
        s * sigma * 1.732_050_8
    }

    fn index(&mut self, len: usize) -> usize {
        (self.next_u64() % len as u64) as usize
    }

    fn shuffle<T>(&mut self, slice: &mut [T]) {
        for i in (1..slice.len()).rev() {
            let j = self.index(i + 1);
            slice.swap(i, j);
        }
    }
}

#[derive(Clone, Copy)]
struct SamplePoint {
    x: f32,
    y: f32,
    color_idx: u32,
}

fn color_rgba(color: u32) -> [f32; 4] {
    let [r, g, b, t] = color.to_be_bytes();
    [
        f32::from(r) / 255.,
        f32::from(g) / 255.,
        f32::from(b) / 255.,
        1. - f32::from(t) / 255.,
    ]
}

fn row_bounds(row: &Row) -> Option<[f64; 4]> {
    let mut min_x = f64::INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for glyph in row.glyphs.iter().flatten() {
        let [x, y, w, h] = glyph.bounds;
        if w <= 0. || h <= 0. {
            continue;
        }
        min_x = min_x.min(x);
        min_y = min_y.min(y);
        max_x = max_x.max(x + w);
        max_y = max_y.max(y + h);
    }
    (min_x < max_x && min_y < max_y).then_some([min_x, min_y, max_x - min_x, max_y - min_y])
}

fn reference_height(source: &Row, target: &Row) -> f64 {
    let mut heights: Vec<f64> = source.glyphs[0]
        .iter()
        .chain(&target.glyphs[0])
        .map(|g| g.bounds[3])
        .filter(|&h| h > 0.)
        .collect();
    if heights.is_empty() {
        heights.extend(
            source.glyphs[1]
                .iter()
                .chain(&target.glyphs[1])
                .map(|g| g.bounds[3])
                .filter(|&h| h > 0.),
        );
    }
    if heights.is_empty() {
        return 76.0;
    }
    heights.sort_by(f64::total_cmp);
    heights[heights.len() / 2].clamp(24.0, 200.0)
}

fn collect_row_samples(
    row: &Row,
    cell_size: f32,
    seed: u64,
    palette: &mut Vec<[f32; 4]>,
    palette_map: &mut HashMap<u32, u32>,
) -> Result<(Vec<SamplePoint>, Vec<SamplePoint>), Error> {
    let mut rng = SplitMix64::new(seed);
    let mut interior = Vec::new();
    for glyph in row.glyphs.iter().flatten() {
        let [bx, by, bw, bh] = glyph.bounds;
        if bw <= 0. || bh <= 0. {
            continue;
        }
        let color_idx = *palette_map.entry(glyph.brush.color).or_insert_with(|| {
            let idx = (palette.len() * 4) as u32;
            palette.push(color_rgba(glyph.brush.color));
            idx
        });
        let left = bx.floor() - 1.0;
        let top = by.floor() - 1.0;
        let width = ((bx + bw).ceil() + 1.0 - left).max(1.0) as usize;
        let height = ((by + bh).ceil() + 1.0 - top).max(1.0) as usize;
        let raster = path::raster_fill(&glyph.path, left, top, width, height, RASTER_BUDGET)?;
        let pixels = &raster[1..];
        for py in 0..height {
            let row_off = py * width;
            let wy = (top + py as f64 + 0.5) as f32;
            for px in 0..width {
                if pixels[row_off + px] > 100 {
                    interior.push(SamplePoint {
                        x: (left + px as f64 + 0.5) as f32,
                        y: wy,
                        color_idx,
                    });
                }
            }
        }
    }
    if interior.is_empty() {
        return Ok((Vec::new(), Vec::new()));
    }
    rng.shuffle(&mut interior);
    let inv_cell = 1.0 / cell_size.max(1.0);
    let mut grid = HashMap::<(i32, i32), SamplePoint>::with_capacity(interior.len().min(2048));
    let mut blue_noise = Vec::with_capacity(interior.len().min(1024));
    for &pt in &interior {
        let key = (
            (pt.x * inv_cell).floor() as i32,
            (pt.y * inv_cell).floor() as i32,
        );
        grid.entry(key).or_insert_with(|| {
            let jittered = SamplePoint {
                x: pt.x + rng.uniform(-0.5, 0.5),
                y: pt.y + rng.uniform(-0.5, 0.5),
                color_idx: pt.color_idx,
            };
            blue_noise.push(jittered);
            jittered
        });
    }
    Ok((blue_noise, interior))
}

fn select_and_band(
    mut blue_noise: Vec<SamplePoint>,
    interior: &[SamplePoint],
    count: usize,
    n_bands: usize,
    seed: u64,
) -> Vec<SamplePoint> {
    let mut rng = SplitMix64::new(seed);
    let mut pts = if blue_noise.len() >= count {
        rng.shuffle(&mut blue_noise);
        blue_noise.truncate(count);
        blue_noise
    } else {
        let mut out = blue_noise;
        if !interior.is_empty() {
            while out.len() < count {
                let idx = rng.index(interior.len());
                let mut pt = interior[idx];
                pt.x += rng.uniform(-0.5, 0.5);
                pt.y += rng.uniform(-0.5, 0.5);
                out.push(pt);
            }
        }
        out
    };
    pts.sort_by(|a, b| a.x.total_cmp(&b.x).then_with(|| a.y.total_cmp(&b.y)));
    let bands = n_bands.max(1).min(pts.len().max(1));
    let band_size = pts.len() / bands;
    for b in 0..bands {
        let lo = b * band_size;
        let hi = if b + 1 == bands {
            pts.len()
        } else {
            (b + 1) * band_size
        };
        pts[lo..hi].sort_by(|a, b| a.y.total_cmp(&b.y).then_with(|| a.x.total_cmp(&b.x)));
    }
    pts
}

fn wave_draw(
    glyph: &Glyph,
    [first, stop]: [f64; 2],
    [draw_first, draw_stop]: [f64; 2],
    [min_x, span_x]: [f32; 2],
    incoming: bool,
    brush: Brush,
    gradient: Option<crate::gradient::Gradient>,
) -> Draw {
    let [a, _, c, _, tx, _] = glyph.pose;
    let params = vec![
        (stop - first) as f32,
        min_x,
        span_x,
        WAVE_FEATHER,
        f32::from(incoming),
        a as f32,
        c as f32,
        tx as f32,
    ];
    Draw {
        first: draw_first,
        stop: draw_stop,
        transform: glyph.pose,
        opacity: brush.opacity,
        _nested: (),
        lyric_cell: None,
        wipe_waiting: false,
        fragment_clip: None,
        ancestry: Default::default(),
        layer_refs: None,
        layer_stack: None,
        material_refs: None,
        clock_start: Some(first),
        clip_ref: None,
        shape_ref: None,
        band: None,
        sweep: None,
        shape: Some(
            Shape {
                source: glyph.shape.source.clone(),
                paint: brush.appearance(glyph.shape.scale_border).into(),
            }
            .into(),
        ),
        gradient,
        clip: None,
        motion: None,
        materials: Vec::new(),
        planes: Vec::new(),
        paint: Some(ShaderPaint {
            program: GlslProgram {
                source: include_str!("../../../shaders/stipple_wave.glsl").into(),
                functions: String::new(),
            },
            parameters: params.into(),
            mask: None,
            border: 0.,
        }),
    }
}

fn wave_draws(
    draws: &mut Vec<Draw>,
    row: &Row,
    bounds: [f64; 4],
    window: [f64; 2],
    incoming: bool,
) {
    let [first, stop] = window;
    let fade = (stop - first) * 0.44;
    let display = if incoming {
        [stop - fade, stop]
    } else {
        [first, first + fade]
    };
    let span = [bounds[0] as f32, bounds[2] as f32];
    let mut layers = [Vec::new(), Vec::new(), Vec::new()];
    for glyph in row.glyphs.iter().flatten() {
        let mut face = glyph.brush;
        let glow = face.glow(Some(glyph.glow));
        let rim = face.rim(Some(glyph.rim));
        for (layer, brush, gradient) in [
            (0, glow, None),
            (1, rim, None),
            (2, face, glyph.gradient.clone()),
        ] {
            if brush.opacity > 0. {
                layers[layer].push(wave_draw(
                    glyph, window, display, span, incoming, brush, gradient,
                ));
            }
        }
    }
    draws.extend(layers.into_iter().flatten());
}

fn row_seed(row: &Row, salt: u64) -> u64 {
    let mut h = salt ^ (row.time.to_bits());
    for g in row.glyphs.iter().flatten() {
        for v in g.bounds {
            h = h.wrapping_mul(0x100_0000_01b3) ^ v.to_bits();
        }
    }
    h
}

struct Dot {
    src: SamplePoint,
    dst: SamplePoint,
    drift: [f32; 2],
    delay: f32,
    radius: f32,
    tone: f32,
}

impl Dot {
    fn packed(&self) -> [f32; 11] {
        [
            self.src.x,
            self.src.y,
            self.dst.x,
            self.dst.y,
            self.drift[0],
            self.drift[1],
            self.delay,
            self.radius,
            self.tone,
            self.src.color_idx as f32,
            self.dst.color_idx as f32,
        ]
    }

    fn bounds(&self, [first, stop]: [f32; 2], scale: f32) -> Option<[[f32; 2]; 2]> {
        let start = first - self.delay;
        let end = stop - self.delay;
        if end < -0.080001 || start > 0.700001 {
            return None;
        }
        // The flight easing is monotone. Its sine peaks at eased progress 0.5.
        let smooth = |time: f32| {
            let u = (time / 0.62).clamp(0., 1.);
            (u * u * u * (u * (u * 6. - 15.) + 10.)).clamp(0., 1.)
        };
        let a = smooth(start);
        let b = smooth(end);
        let lift = (std::f32::consts::PI * 0.5f32.clamp(a, b.max(a))).sin();
        let src = [self.src.x, self.src.y];
        let dst = [self.dst.x, self.dst.y];
        Some(std::array::from_fn(|axis| {
            let start = src[axis] + (dst[axis] - src[axis]) * a;
            let end = src[axis] + (dst[axis] - src[axis]) * b;
            let pad =
                lift * (CURL[axis] * scale + self.drift[axis].abs()) + self.radius * 1.22 + 1.;
            [start.min(end) - pad, start.max(end) + pad]
        }))
    }
}

struct Grid {
    origin: [f32; 2],
    size: [f32; 2],
    count: [usize; 2],
    inv_cell: [f32; 2],
}

impl Grid {
    fn new(dots: &[Dot], scale: f32) -> Result<Self, Error> {
        let mut low = [f32::INFINITY; 2];
        let mut high = [f32::NEG_INFINITY; 2];
        for dot in dots {
            let bounds = dot
                .bounds([0., 1.], scale)
                .expect("dot crosses the transition");
            for axis in 0..2 {
                low[axis] = low[axis].min(bounds[axis][0]);
                high[axis] = high[axis].max(bounds[axis][1]);
            }
        }
        let origin = low.map(f32::floor);
        let size: [f32; 2] = std::array::from_fn(|axis| high[axis].ceil() - origin[axis]);
        if size
            .iter()
            .any(|&length| length <= 0. || length >= u32::MAX as f32 || !length.is_finite())
        {
            return Err("invalid stipple morph bounds".into());
        }
        let count = std::array::from_fn(|axis| {
            ((size[axis] / TILE_SIZE).ceil() as usize).clamp(1, MAX_GRID_SIZE[axis])
        });
        let inv_cell = std::array::from_fn(|axis| count[axis] as f32 / size[axis]);
        Ok(Self {
            origin,
            size,
            count,
            inv_cell,
        })
    }

    fn cell(&self, axis: usize, position: f32) -> usize {
        (((position - self.origin[axis]) * self.inv_cell[axis]).floor() as usize)
            .min(self.count[axis] - 1)
    }

    fn pack(&self, dots: &[Dot], scale: f32, data: &mut Vec<f32>) {
        let [width, height] = self.count;
        let mut cells = vec![Vec::new(); TIME_BINS * width * height];
        for (dot_index, dot) in dots.iter().enumerate() {
            for (bin, cells) in cells.chunks_exact_mut(width * height).enumerate() {
                let phase = [bin, bin + 1].map(|i| i as f32 / TIME_BINS as f32);
                let Some([x, y]) = dot.bounds(phase, scale) else {
                    continue;
                };
                for row in self.cell(1, y[0])..=self.cell(1, y[1]) {
                    for col in self.cell(0, x[0])..=self.cell(0, x[1]) {
                        cells[row * width + col].push(dot_index);
                    }
                }
            }
        }

        let directory = data.len();
        data.resize(directory + cells.len(), 0.);
        // Share identical lists, including the empty cells outside the swarm.
        let mut lists = HashMap::new();
        for (index, cell) in cells.iter().enumerate() {
            let offset = *lists.entry(cell.as_slice()).or_insert_with(|| {
                let offset = data.len();
                data.push(cell.len() as f32);
                data.extend(cell.chunks(2).map(|pair| {
                    let high = pair.get(1).copied().unwrap_or(0);
                    (pair[0] | (high << DOT_INDEX_BITS)) as f32
                }));
                offset
            });
            data[directory + index] = offset as f32;
        }
    }
}

pub(super) fn transition(
    source: &Row,
    target: &Row,
    window: [f64; 2],
    accent: Option<u32>,
    particle_shape: Option<path::ParticleShape>,
) -> Result<Vec<Draw>, Error> {
    let mut draws = Vec::new();
    let src_box = row_bounds(source);
    let dst_box = row_bounds(target);
    if let Some(bounds) = src_box {
        wave_draws(&mut draws, source, bounds, window, false);
    }
    if let Some(bounds) = dst_box {
        wave_draws(&mut draws, target, bounds, window, true);
    }
    let (Some(src_box), Some(dst_box)) = (src_box, dst_box) else {
        return Ok(draws);
    };

    let h_ref = reference_height(source, target);
    let scale = (h_ref / 76.0).clamp(0.65, 2.2) as f32;
    let cell_size = (h_ref * 0.045).clamp(2.0, 6.0) as f32;
    let mut palette = Vec::new();
    let mut palette_map = HashMap::new();
    let src_seed = row_seed(source, 0x51a7_0101);
    let dst_seed = row_seed(target, 0x51a7_0202);
    let (src_bn, src_all) =
        collect_row_samples(source, cell_size, src_seed, &mut palette, &mut palette_map)?;
    let (dst_bn, dst_all) =
        collect_row_samples(target, cell_size, dst_seed, &mut palette, &mut palette_map)?;
    if src_all.is_empty() || dst_all.is_empty() {
        return Ok(draws);
    }

    let n_dots = src_bn.len().max(dst_bn.len()).clamp(MIN_DOTS, MAX_DOTS);
    let n_bands = MAX_BANDS.min(n_dots);
    let src_pts = select_and_band(src_bn, &src_all, n_dots, n_bands, src_seed ^ 0x1111);
    let dst_pts = select_and_band(dst_bn, &dst_all, n_dots, n_bands, dst_seed ^ 0x2222);

    let all_min_x = src_box[0].min(dst_box[0]) as f32;
    let all_min_y = src_box[1].min(dst_box[1]) as f32;
    let all_max_x = (src_box[0] + src_box[2]).max(dst_box[0] + dst_box[2]) as f32;
    let all_max_y = (src_box[1] + src_box[3]).max(dst_box[1] + dst_box[3]) as f32;
    let domain_w = (all_max_x - all_min_x).max((h_ref * 6.) as f32);
    let domain_h = (all_max_y - all_min_y).max((h_ref * 2.5) as f32);

    let mut rng = SplitMix64::new(src_seed ^ dst_seed ^ 0x7777);
    let src_min_x = src_box[0] as f32;
    let src_inv_w = 1. / (src_box[2] as f32).max(1.);
    let max_drift = 22. * scale;
    let dots: Vec<_> = src_pts
        .into_iter()
        .zip(dst_pts)
        .map(|(src, dst)| {
            let xn = ((src.x - src_min_x) * src_inv_w).clamp(0., 1.);
            let delay = (xn * 0.34 + rng.uniform(-0.04, 0.04)).clamp(0., 0.38);
            let radius = rng.uniform(1.35, 2.05) * scale;
            let drift = std::array::from_fn(|_| {
                rng.approx_normal(7.5 * scale).clamp(-max_drift, max_drift)
            });
            let color = rng.next_f32();
            let tone = if color < 0.60 {
                0.
            } else if color < 0.78 {
                1.
            } else {
                2.
            };
            Dot {
                src,
                dst,
                drift,
                delay,
                radius,
                tone,
            }
        })
        .collect();
    let grid = Grid::new(&dots, scale)?;

    let [first, stop] = window;
    let [r, g, b, a] = accent.map_or([0., 0., 0., -1.], color_rgba);
    // The header points to packed dots, the palette, the grid and the optional atlas entry.
    let mut data = vec![
        (stop - first) as f32,
        all_min_x,
        all_min_y,
        domain_w.recip(),
        domain_h.recip(),
        scale,
        r,
        g,
        b,
        a,
        grid.origin[0],
        grid.origin[1],
        grid.inv_cell[0],
        grid.inv_cell[1],
        grid.count[0] as f32,
        grid.count[1] as f32,
        TIME_BINS as f32,
        0.,
        0.,
        0.,
    ];
    data.extend(dots.iter().flat_map(Dot::packed));
    data[17] = data.len() as f32;
    data.extend(palette.iter().flatten().copied());
    data[18] = data.len() as f32;
    grid.pack(&dots, scale, &mut data);
    if particle_shape.is_some() {
        data[19] = data.len() as f32;
    }
    draws.push(Draw {
        first,
        stop,
        transform: crate::portable_scene::identity(),
        opacity: 1.,
        _nested: (),
        lyric_cell: None,
        wipe_waiting: false,
        fragment_clip: None,
        ancestry: Default::default(),
        layer_refs: None,
        layer_stack: None,
        material_refs: None,
        clock_start: Some(first),
        clip_ref: None,
        shape_ref: None,
        band: None,
        sweep: None,
        shape: None,
        gradient: None,
        clip: None,
        motion: None,
        materials: Vec::new(),
        planes: vec![Plane {
            x: f64::from(grid.origin[0]),
            y: f64::from(grid.origin[1]),
            width: grid.size[0] as u32,
            height: grid.size[1] as u32,
            offset: 0,
            length: 0,
            solid: true,
            color: 0xffffff00,
            kind: 0,
        }],
        paint: Some(ShaderPaint {
            program: GlslProgram {
                source: include_str!("../../../shaders/stipple_swarm.glsl").into(),
                functions: String::new(),
            },
            parameters: data.into(),
            mask: particle_shape,
            border: 0.,
        }),
    });
    Ok(draws)
}

#[cfg(test)]
mod tests {
    use super::{select_and_band, Dot, Grid, SamplePoint, DOT_INDEX_BITS, TIME_BINS};

    #[test]
    fn particle_mask_preserves_proportions_and_has_transparent_padding() {
        use crate::path::ParticleShape;
        let mask = |x, y, width, height| -> ParticleShape {
            serde_json::from_value(serde_json::json!([{
                "start": [x, y],
                "segments": [[x + width, y], [x + width, y + height], [x, y + height]],
                "closed": true
            }]))
            .unwrap()
        };
        let pixels = mask(0., 0., 4., 1.).0;
        assert_eq!(pixels, mask(20., -9., 8., 2.).0);
        let size = ParticleShape::SIZE;
        assert!(pixels.chunks_exact(size).all(|row| row[0] == 0 && row[size - 1] == 0));
        let filled_rows = pixels.chunks_exact(size).filter(|row| row[size / 2] > 0).count();
        assert!((5..=7).contains(&filled_rows));
        let middle = &pixels[size * (size / 2)..][..size];
        assert_eq!(middle.iter().filter(|&&pixel| pixel == 255).count(), size - 2);
    }

    #[test]
    fn grid_keeps_particles_through_their_flight_and_excludes_distant_ones() {
        let point = |x, y| SamplePoint { x, y, color_idx: 0 };
        let dots = [
            Dot {
                src: point(210., 190.),
                dst: point(24., 62.),
                drift: [-22., 21.],
                delay: 0.,
                radius: 3.,
                tone: 0.,
            },
            Dot {
                src: point(320., 180.),
                dst: point(420., 260.),
                drift: [21., -22.],
                delay: 0.36,
                radius: 2.,
                tone: 1.,
            },
        ];
        let grid = Grid::new(&dots, 1.).unwrap();
        let mut packed = Vec::new();
        grid.pack(&dots, 1., &mut packed);
        let [width, height] = grid.count;
        let bucket = |bin, x, y| {
            let i = grid.cell(0, x) + width * (grid.cell(1, y) + height * bin);
            let offset = packed[i] as usize;
            (0..packed[offset] as usize)
                .map(|index| {
                    let word = packed[offset + 1 + index / 2] as usize;
                    (word >> (DOT_INDEX_BITS * (index as u32 % 2))) & ((1 << DOT_INDEX_BITS) - 1)
                })
                .collect::<Vec<_>>()
        };
        assert_eq!(bucket(0, 210., 190.), [0]);
        assert!(bucket(0, 320., 180.).is_empty());
        for (index, dot) in dots.iter().enumerate() {
            for frame in 0..=256 {
                let phase = frame as f32 / 256.;
                let Some([x, y]) = dot.bounds([phase; 2], 1.) else {
                    continue;
                };
                let bin = ((phase * TIME_BINS as f32) as usize).min(TIME_BINS - 1);
                for x in x {
                    for y in y {
                        assert!(bucket(bin, x, y).contains(&index));
                    }
                }
            }
        }
    }

    #[test]
    fn banded_selection_preserves_count_and_spatial_order() {
        let mut pts = Vec::new();
        for x in 0..20 {
            for y in 0..10 {
                pts.push(SamplePoint {
                    x: x as f32 * 5.0,
                    y: y as f32 * 5.0,
                    color_idx: 0,
                });
            }
        }
        let banded = select_and_band(pts.clone(), &pts, 100, 10, 42);
        assert_eq!(banded.len(), 100);
        // Each band of 10 points is sorted by Y.
        for band in banded.chunks_exact(10) {
            for pair in band.windows(2) {
                assert!(pair[0].y <= pair[1].y);
            }
        }
        // First band lies to the left of the last band.
        let left_mean: f32 = banded[..10].iter().map(|p| p.x).sum::<f32>() / 10.0;
        let right_mean: f32 = banded[90..].iter().map(|p| p.x).sum::<f32>() / 10.0;
        assert!(left_mean < right_mean);
    }
}
