//! Skyline-packed coverage texture shared by WebGL and standalone Hook exports.
use std::collections::HashMap;

const INITIAL_WIDTH: usize = 2048;
pub(super) const MAX_SIZE: usize = 8192;
type MaskLocations = HashMap<Box<[u8]>, usize>;

#[derive(Debug, PartialEq, Eq)]
pub(super) enum Error {
    InvalidMask,
    Storage,
    Capacity {
        width: usize,
        height: usize,
        masks: usize,
    },
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Storage => {
                f.write_str("coverage and data textures are full; export a shorter interval")
            }
            Self::InvalidMask => f.write_str("invalid coverage mask"),
            Self::Capacity {
                width,
                height,
                masks,
            } => write!(
                f,
                "coverage atlas capacity exceeded ({width}×{height} px mask, \
                 {MAX_SIZE}×{MAX_SIZE} px limit, {masks} unique masks collected)"
            ),
        }
    }
}

#[derive(Default)]
pub struct Atlas {
    masks: HashMap<(usize, usize), MaskLocations>,
    sizes: Vec<Mask>,
    area: usize,
}

struct Mask {
    w: usize,
    h: usize,
    direct: bool,
}

pub(super) struct Packed {
    pub width: usize,
    pub pixels: Vec<u8>,
    pub overflow_words: usize,
}

// Both halves of the mask index fit exactly in float records. The same
// encoding with a Y bias distinguishes KARADATA addresses from texture UVs.
fn token(id: usize) -> [u32; 2] {
    [(id % MAX_SIZE) as u32, (id / MAX_SIZE) as u32]
}

impl Atlas {
    pub(super) fn add(&mut self, w: usize, h: usize, data: &[u8]) -> Result<[u32; 2], Error> {
        self.insert(w, h, data, false)
    }

    // Particle programs sample normalized texture coordinates directly.
    pub(super) fn particle(&mut self, size: usize, data: &[u8]) -> Result<[u32; 2], Error> {
        self.insert(size, size, data, true)
    }

    fn insert(&mut self, w: usize, h: usize, data: &[u8], direct: bool) -> Result<[u32; 2], Error> {
        if w == 0 || h == 0 || w.checked_mul(h) != Some(data.len()) {
            return Err(Error::InvalidMask);
        }
        let id = self.sizes.len();
        if w > MAX_SIZE || h > MAX_SIZE {
            return Err(Error::Capacity {
                width: w,
                height: h,
                masks: id,
            });
        }
        let masks = self.masks.entry((w, h)).or_default();
        if let Some(&existing) = masks.get(data) {
            self.sizes[existing].direct |= direct;
            return Ok(token(existing));
        }
        self.area += data.len();
        if self.area > MAX_SIZE * MAX_SIZE + 3 * crate::records::CAPACITY {
            return Err(Error::Storage);
        }
        self.sizes.push(Mask { w, h, direct });
        masks.insert(data.into(), id);
        Ok(token(id))
    }

    fn layout(&self, limit: usize) -> Result<Placement, Error> {
        // Preserve insertion order whenever everything fits. Repack rectangles
        // without rebuilding any contours, strokes or blur levels.
        let mut positions = vec![[0; 2]; self.sizes.len()];
        for width in [INITIAL_WIDTH, 4096, MAX_SIZE] {
            if width > limit || self.area > width * limit {
                continue;
            }
            let mut layout = Layout::new(width, limit);
            if self.sizes.iter().zip(&mut positions).all(|(m, pos)| {
                if let Some(uv) = layout.place(m.w, m.h) {
                    *pos = uv;
                    true
                } else {
                    false
                }
            }) {
                return Ok(Placement {
                    layout,
                    positions,
                    words: 0,
                });
            }
        }
        // Keep hardware-only shapes resident first. Tall rectangles are
        // harder to place, so pack those before filling the remaining gaps.
        let mut order: Vec<_> = (0..self.sizes.len()).collect();
        order.sort_by_key(|&i| (!self.sizes[i].direct, std::cmp::Reverse(self.sizes[i].h)));
        let mut layout = Layout::new(limit, limit);
        let mut words = 0;
        for id in order {
            let Mask { w, h, direct } = self.sizes[id];
            positions[id] = if let Some(uv) = layout.place(w, h) {
                uv
            } else if direct {
                return Err(Error::Capacity {
                    width: w,
                    height: h,
                    masks: self.sizes.len(),
                });
            } else {
                let offset = words;
                words += (w * h).div_ceil(3);
                [offset, MAX_SIZE]
            };
        }
        Ok(Placement {
            layout,
            positions,
            words,
        })
    }

    pub(super) fn finish(self, table: &mut crate::records::Table) -> Result<Packed, Error> {
        let placement = self.layout(MAX_SIZE)?;
        self.write(table, placement)
    }

    fn write(
        self,
        table: &mut crate::records::Table,
        placement: Placement,
    ) -> Result<Packed, Error> {
        let Placement {
            layout,
            positions,
            words,
        } = placement;
        let start = table.values.len();
        let base = table.end();
        if words > crate::records::CAPACITY - base {
            return Err(Error::Storage);
        }
        table.resolve_masks(|[lo, hi]| {
            let [x, y] = positions[lo + hi * MAX_SIZE];
            if y == MAX_SIZE {
                let [a, b] = token(base + x);
                [a as usize, MAX_SIZE + b as usize]
            } else {
                [x, y]
            }
        });
        table.values.resize(start + words, 0);
        let width = layout.width;
        let mut pixels = vec![0; width * layout.height.max(1)];
        for ((w, _), masks) in self.masks {
            for (data, id) in masks {
                let [x, y] = positions[id];
                if y == MAX_SIZE {
                    // Every unsigned 24-bit integer survives an f32 round trip.
                    for (dst, src) in table.values[start + x..].iter_mut().zip(data.chunks(3)) {
                        let mut bytes = [0; 4];
                        bytes[..src.len()].copy_from_slice(src);
                        *dst = (u32::from_le_bytes(bytes) as f32).to_bits();
                    }
                } else {
                    for (i, src) in data.chunks_exact(w).enumerate() {
                        let dest = (y + i) * width + x;
                        pixels[dest..dest + w].copy_from_slice(src);
                    }
                }
            }
        }
        Ok(Packed {
            width,
            pixels,
            overflow_words: words,
        })
    }
}

struct Placement {
    layout: Layout,
    positions: Vec<[usize; 2]>,
    words: usize,
}

struct Layout {
    width: usize,
    height: usize,
    limit: usize,
    // (exclusive right edge, first free y) for each horizontal run.
    runs: Vec<(usize, usize)>,
}

impl Layout {
    fn new(width: usize, limit: usize) -> Self {
        Self {
            width,
            height: 0,
            limit,
            runs: vec![(width, 0)],
        }
    }

    fn place(&mut self, w: usize, h: usize) -> Option<[usize; 2]> {
        let mut best = None;
        let mut lowest = self.limit.checked_sub(h)? + 1;
        let mut x = 0;
        for (i, &(edge, level)) in self.runs.iter().enumerate() {
            if x + w > self.width {
                break;
            }
            if level < lowest {
                let mut y = level;
                let mut j = i;
                while self.runs[j].0 < x + w && y < lowest {
                    j += 1;
                    y = y.max(self.runs[j].1);
                }
                if y < lowest {
                    best = Some((x, y, i, j));
                    lowest = y;
                    if y == 0 {
                        break;
                    }
                }
            }
            x = edge;
        }
        let (x, y, first, last) = best?;
        let right = x + w;
        // Replace the covered runs; preserve the uncovered tail of the last one.
        let stop = last + usize::from(self.runs[last].0 == right);
        self.runs.splice(first..stop, [(right, y + h)]);
        if first + 1 < self.runs.len() && self.runs[first + 1].1 == y + h {
            self.runs.remove(first);
        }
        if first > 0 && self.runs[first - 1].1 == y + h {
            self.runs.remove(first - 1);
        }
        self.height = self.height.max(y + h);
        Some([x, y])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::records::Table;

    #[test]
    fn shorter_neighbor_can_grow_without_moving_existing_masks() {
        let mut atlas = Atlas::default();
        let w = INITIAL_WIDTH / 2;
        let tall = vec![1; w * 10];
        assert_eq!(atlas.add(w, 10, &tall), Ok(token(0)));
        assert_eq!(atlas.add(w, 2, &vec![2; w * 2]), Ok(token(1)));
        assert_eq!(atlas.add(w, 8, &vec![3; w * 8]), Ok(token(2)));
        assert_eq!(atlas.add(w, 10, &tall), Ok(token(0)));
        let atlas = atlas.finish(&mut Table::new(7)).unwrap();
        assert_eq!(atlas.width, INITIAL_WIDTH);
        assert_eq!(atlas.pixels.len(), 10 * INITIAL_WIDTH);
        for (y, row) in atlas.pixels.chunks_exact(INITIAL_WIDTH).enumerate() {
            assert!(row[..w].iter().all(|&v| v == 1));
            assert!(row[w..].iter().all(|&v| v == if y < 2 { 2 } else { 3 }));
        }
    }

    #[test]
    fn late_growth_relinks_only_tagged_pairs_and_preserves_duplicates() {
        let mut atlas = Atlas::default();
        let mut table = Table::new(7);
        atlas.add(2000, 1, &[1; 2000]).unwrap();
        let second = atlas.add(100, 1, &[2; 100]).unwrap();
        assert_eq!(atlas.layout(MAX_SIZE).unwrap().positions[1], [0, 1]);
        let words = second.map(|n| (n as f32).to_bits());
        table
            .add(&words, &[crate::records::MASK_UV, 0], false)
            .unwrap();
        table.add(&words, &[], false).unwrap();
        atlas.add(3000, 1, &[3; 3000]).unwrap();
        assert_eq!(atlas.layout(MAX_SIZE).unwrap().layout.width, 4096);
        atlas.add(5000, 1, &[4; 5000]).unwrap();
        assert_eq!(atlas.add(100, 1, &[2; 100]), Ok(second));
        let packed = atlas.finish(&mut table).unwrap();
        assert_eq!(packed.width, 8192);
        assert_eq!(packed.pixels.len(), 2 * 8192);
        assert_eq!(&packed.pixels[2000..2100], &[2; 100]);
        assert_eq!(table.values, [2000f32.to_bits(), 0, words[0], words[1]]);
    }

    #[test]
    fn height_pressure_grows_width_and_reports_the_final_limit() {
        let mut atlas = Atlas::default();
        atlas.add(1, MAX_SIZE, &[1; MAX_SIZE]).unwrap();
        atlas.add(INITIAL_WIDTH, 1, &[2; INITIAL_WIDTH]).unwrap();
        assert_eq!(atlas.layout(MAX_SIZE).unwrap().layout.width, 4096);
        assert_eq!(atlas.layout(MAX_SIZE).unwrap().positions[1], [1, 0]);
        atlas.add(MAX_SIZE, 1, &[3; MAX_SIZE]).unwrap();
        assert_eq!(atlas.layout(MAX_SIZE).unwrap().words, MAX_SIZE.div_ceil(3));
        for (w, h) in [(MAX_SIZE + 1, 1), (1, MAX_SIZE + 1)] {
            assert!(matches!(
                atlas.add(w, h, &[0; MAX_SIZE + 1]),
                Err(Error::Capacity { .. })
            ));
        }
        assert_eq!(atlas.add(1, 1, &[]), Err(Error::InvalidMask));
        assert_eq!(atlas.add(0, 1, &[]), Err(Error::InvalidMask));
    }

    #[test]
    fn overflow_keeps_particle_shapes_and_packs_exact_bytes() {
        let mut atlas = Atlas::default();
        let mut table = Table::new(7);
        let data = [255, 255, 255, 42, 0, 128, 7, 8];
        let id = atlas.add(4, 2, &data).unwrap();
        table
            .add(
                &id.map(|x| (x as f32).to_bits()),
                &[crate::records::MASK_UV, 0],
                false,
            )
            .unwrap();
        atlas.particle(4, &[13; 16]).unwrap();
        let layout = atlas.layout(4).unwrap();
        let packed = atlas.write(&mut table, layout).unwrap();
        assert_eq!(packed.pixels, [13; 16]);
        assert_eq!(packed.overflow_words, 3);
        let words: Vec<_> = table
            .values
            .into_iter()
            .map(|bits| f32::from_bits(bits) as u32)
            .collect();
        assert_eq!(words, [9, MAX_SIZE as u32, 0xffffff, 0x80002a, 0x0807]);
    }
}
