//! Skyline-packed coverage texture shared by WebGL and standalone Hook exports.
use std::collections::HashMap;

pub(super) const WIDTH: usize = 2048;
pub(super) const HEIGHT: usize = 8192;
type MaskLocations = HashMap<Box<[u8]>, usize>;

#[derive(Debug, PartialEq, Eq)]
pub(super) enum Error {
    InvalidMask,
    Capacity { height: usize, masks: usize },
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InvalidMask => f.write_str("invalid coverage mask"),
            Self::Capacity { height, masks } => write!(
                f,
                "coverage atlas capacity exceeded ({WIDTH}×{height} px currently allocated, \
                 {WIDTH}×{HEIGHT} px limit, {masks} unique masks packed)"
            ),
        }
    }
}

#[derive(Default)]
pub struct Atlas {
    pub(super) pixels: Vec<u8>,
    masks: HashMap<(usize, usize), MaskLocations>,
    // (exclusive right edge, first free y) for each horizontal run.
    skyline: Vec<(usize, usize)>,
}

impl Atlas {
    pub(super) fn add(&mut self, w: usize, h: usize, data: &[u8]) -> Result<usize, Error> {
        if w == 0 || h == 0 || w.checked_mul(h) != Some(data.len()) {
            return Err(Error::InvalidMask);
        }
        if w > WIDTH || h > HEIGHT {
            return Err(self.capacity_error());
        }
        if let Some(&address) = self.masks.get(&(w, h)).and_then(|masks| masks.get(data)) {
            return Ok(address);
        }
        if self.skyline.is_empty() {
            self.skyline.push((WIDTH, 0));
        }
        let mut best = None;
        let mut lowest = HEIGHT - h + 1;
        let mut x = 0;
        for (i, &(edge, level)) in self.skyline.iter().enumerate() {
            if x + w > WIDTH {
                break;
            }
            if level < lowest {
                let mut y = level;
                let mut j = i;
                while self.skyline[j].0 < x + w && y < lowest {
                    j += 1;
                    y = y.max(self.skyline[j].1);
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
        let Some((x, y, first, last)) = best else {
            return Err(self.capacity_error());
        };
        let right = x + w;
        // Replace the covered runs; preserve the uncovered tail of the last one.
        let stop = last + usize::from(self.skyline[last].0 == right);
        self.skyline.splice(first..stop, [(right, y + h)]);
        if first + 1 < self.skyline.len() && self.skyline[first + 1].1 == y + h {
            self.skyline.remove(first);
        }
        if first > 0 && self.skyline[first - 1].1 == y + h {
            self.skyline.remove(first - 1);
        }
        let size = (y + h) * WIDTH;
        if self.pixels.len() < size {
            self.pixels.resize(size, 0);
        }
        for (i, src) in data.chunks_exact(w).enumerate() {
            let dest = (y + i) * WIDTH + x;
            self.pixels[dest..dest + w].copy_from_slice(src);
        }
        let address = y * WIDTH + x;
        self.masks
            .entry((w, h))
            .or_default()
            .insert(data.into(), address);
        Ok(address)
    }

    fn capacity_error(&self) -> Error {
        Error::Capacity {
            height: self.pixels.len() / WIDTH,
            masks: self.masks.values().map(HashMap::len).sum(),
        }
    }
}





#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shorter_neighbor_can_grow_without_moving_existing_masks() {
        let mut atlas = Atlas::default();
        let w = WIDTH / 2;
        let tall = vec![1; w * 10];
        assert_eq!(atlas.add(w, 10, &tall), Ok(0));
        assert_eq!(atlas.add(w, 2, &vec![2; w * 2]), Ok(w));
        assert_eq!(atlas.add(w, 8, &vec![3; w * 8]), Ok(2 * WIDTH + w));
        assert_eq!(atlas.add(w, 10, &tall), Ok(0));
        assert_eq!(atlas.pixels.len(), 10 * WIDTH);
        for (y, row) in atlas.pixels.chunks_exact(WIDTH).enumerate() {
            assert!(row[..w].iter().all(|&v| v == 1));
            assert!(row[w..].iter().all(|&v| v == if y < 2 { 2 } else { 3 }));
        }
        let capacity = Err(Error::Capacity {
            height: 10,
            masks: 3,
        });
        assert_eq!(atlas.add(WIDTH, HEIGHT, &vec![0; WIDTH * HEIGHT]), capacity);
        assert_eq!(atlas.add(WIDTH + 1, 1, &vec![0; WIDTH + 1]), capacity);
        assert_eq!(atlas.add(WIDTH + 1, 1, &[]), Err(Error::InvalidMask));
        assert_eq!(atlas.add(0, 1, &[]), Err(Error::InvalidMask));
    }
}
