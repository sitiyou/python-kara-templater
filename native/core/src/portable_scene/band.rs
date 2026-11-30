//! A scanline's adjacent color strips share geometry and a moving boundary track.
use crate::{clips::Clip, gradient::Gradient};
use serde::Deserialize;
use std::{rc::Rc, slice};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Strip {
    #[serde(default = "super::white")]
    color: u32,
    #[serde(default)]
    outline_color: u32,
    #[serde(default)]
    shadow_color: u32,
    #[serde(default = "super::one")]
    opacity: f64,
    gradient: Option<Gradient>,
}

/// Source tracks reuse the same brush across glyphs, drawing layers and rows.
#[derive(Default)]
pub(super) struct ScanlinePalettes(std::collections::HashMap<(u32, u64, u64), Rc<[Strip]>>);
impl ScanlinePalettes {
    pub(super) fn get(&mut self, color: u32, width: f64, softness: f64) -> Rc<[Strip]> {
        self.0
            .entry((color, width.to_bits(), softness.to_bits()))
            .or_insert_with(|| {
                crate::scanline::strips::cells(width, softness)
                    .map(|(_, _, weight)| Strip {
                        color,
                        outline_color: color,
                        shadow_color: 0,
                        opacity: weight,
                        gradient: None,
                    })
                    .collect()
            })
            .clone()
    }
}

#[derive(Deserialize)]
pub(super) struct Band {
    keys: Vec<(f64, Vec<f64>)>,
    #[serde(default)]
    strips: Rc<[Strip]>,
    #[serde(rename = "paletteRef")]
    palette_ref: Option<usize>,
    projection: Option<[f64; 2]>,
}
impl Band {
    pub(super) fn bind_palette(&mut self, palettes: &[Rc<[Strip]>]) -> super::Result<()> {
        if let Some(index) = self.palette_ref.take() {
            if !self.strips.is_empty() {
                return Err("a color band accepts either strips or paletteRef");
            }
            self.strips = palettes
                .get(index)
                .ok_or("invalid band palette index")?
                .clone();
        }
        if self.strips.is_empty() {
            return Err("empty color band");
        }
        Ok(())
    }

    pub(super) fn scanline(
        path: &[[f64; 3]],
        origin: f64,
        rows: [f64; 2],
        projection: Option<[f64; 2]>,
        width: f64,
        strips: Rc<[Strip]>,
    ) -> Self {
        let count = strips.len();
        let half = width / 2.;
        let step = width / count as f64;
        let keys = path
            .iter()
            .map(|&[t, x, per_pixel]| {
                let mut edges = rows.to_vec();
                edges.extend((0..=count).map(|i| x + (i as f64 * step - half) * per_pixel));
                (t - origin, edges)
            })
            .collect();
        Self {
            keys,
            strips,
            palette_ref: None,
            projection,
        }
    }
    pub fn clip(&self) -> super::Result<Clip> {
        if self.keys.is_empty() || self.strips.is_empty() {
            return Err("empty color band");
        }
        for s in self.strips.iter() {
            if !(0. ..=1.).contains(&s.opacity) {
                return Err("invalid color band opacity");
            }
            if let Some(g) = &s.gradient {
                g.validate()?;
            }
        }
        let mut bounds = Vec::with_capacity(self.keys.len());
        for (t, edges) in &self.keys {
            if edges.len() != self.strips.len() + 3
                || edges[1] < edges[0]
                || edges[2..].windows(2).any(|p| p[1] < p[0])
            {
                return Err("invalid color band boundaries");
            }
            bounds.push((*t, [edges[2], edges[0], edges[edges.len() - 1], edges[1]]));
        }
        Clip::local_keys(bounds)
    }
    pub fn encode(&self, origin: f64, out: &mut Vec<u8>) {
        out.extend((12 + u32::from(self.projection.is_some())).to_le_bytes());
        out.extend((self.keys.len() as u32).to_le_bytes());
        out.extend(((self.strips.len() + 3) as u32).to_le_bytes());
        for (t, edges) in &self.keys {
            out.extend(((origin + t) as f32).to_le_bytes());
            for &v in edges {
                out.extend((v as f32).to_le_bytes());
            }
        }
        if let Some(axis) = self.projection {
            for v in axis {
                out.extend(v.to_le_bytes());
            }
        }
    }
    pub fn paint(&self, kind: u32, face: f64, out: &mut Vec<u8>) -> bool {
        out.extend((self.strips.len() as u32).to_le_bytes());
        out.extend(1u32.to_le_bytes()); // strip opacity multiplies the common pose
        let mut gradient = false;
        for s in self.strips.iter() {
            out.extend(
                (match kind {
                    0 => s.color,
                    1 => s.outline_color,
                    _ => s.shadow_color,
                })
                .to_le_bytes(),
            );
            out.extend(face.to_le_bytes());
            if let Some(g) = &s.gradient {
                gradient |= g.write(kind, out);
            } else {
                out.extend([0; 8]);
            }
            out.extend((s.opacity as f32).to_le_bytes());
            out.extend(1f32.to_le_bytes());
        }
        gradient
    }
}

/// # Safety
/// Input contains strips * keys little-endian rectangle records, grouped by strip. Order has
/// room for strips indices, and rows has room for keys * (strips + 4) doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_merge_color_strips(
    input: *const u8,
    strips: usize,
    keys: usize,
    order: *mut u32,
    rows: *mut f64,
) -> i32 {
    if strips < 2 || keys == 0 {
        return 0;
    }
    let input = crate::packed::records::<5>(slice::from_raw_parts(input, strips * keys * 40));
    if input
        .chunks_exact(keys)
        .any(|track| crate::clips::validate_rectangles(track) != 0)
    {
        return -1;
    }
    let Some(sample) = input[..keys].iter().position(|k| k[1] < k[3]) else {
        return 0;
    };
    let order = slice::from_raw_parts_mut(order, strips);
    for (i, slot) in order.iter_mut().enumerate() {
        *slot = i as u32;
    }
    let left = |i: u32| input[i as usize * keys + sample][1];
    order.sort_by(|&a, &b| left(a).partial_cmp(&left(b)).unwrap());
    let width = strips + 4;
    let rows = slice::from_raw_parts_mut(rows, keys * width);
    for (k, row) in rows.chunks_exact_mut(width).enumerate() {
        let [time, left, top, _, bottom] = input[order[0] as usize * keys + k];
        row[..4].copy_from_slice(&[time, top, bottom, left]);
        for (i, &strip) in order.iter().enumerate() {
            let [t, x, y, right, b] = input[strip as usize * keys + k];
            if t != time || y != top || b != bottom || x != row[3 + i] {
                return 0;
            }
            row[4 + i] = right;
        }
    }
    1
}
