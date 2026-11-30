//! Skyline-packed coverage texture shared by WebGL and standalone Hook exports.
use std::{collections::HashMap, slice};

const WIDTH: usize = 2048;
const HEIGHT: usize = 8192;
type MaskLocations = HashMap<Box<[u8]>, i32>;

#[derive(Default)]
pub struct Atlas {
    pub(super) pixels: Vec<u8>,
    masks: HashMap<(usize, usize), MaskLocations>,
    // (exclusive right edge, first free y) for each horizontal run.
    skyline: Vec<(usize, usize)>,
}

impl Atlas {
    pub(super) fn add(&mut self, w: usize, h: usize, data: &[u8]) -> i32 {
        if w > WIDTH {
            return -1;
        }
        if h > HEIGHT {
            return -2;
        }
        if data.len() != w * h || w == 0 || h == 0 {
            return -3;
        }
        let masks = self.masks.entry((w, h)).or_default();
        if let Some(&address) = masks.get(data) {
            return address;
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
            return -2;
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
        let address = (y * WIDTH + x) as i32;
        masks.insert(data.into(), address);
        address
    }
}

#[no_mangle]
pub extern "C" fn kara_atlas_new() -> *mut Atlas {
    Box::into_raw(Box::default())
}

/// # Safety
/// atlas must be a unique live atlas handle, and ptr readable for len bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_atlas_add(
    atlas: *mut Atlas,
    w: u32,
    h: u32,
    ptr: *const u8,
    len: usize,
) -> i32 {
    (&mut *atlas).add(w as usize, h as usize, slice::from_raw_parts(ptr, len))
}

/// # Safety
/// atlas must be live. The returned bytes are borrowed until the next
/// insertion or release. len points to a writable usize.
#[no_mangle]
pub unsafe extern "C" fn kara_atlas_pixels(atlas: *const Atlas, len: *mut usize) -> *const u8 {
    let atlas = &*atlas;
    *len = atlas.pixels.len();
    atlas.pixels.as_ptr()
}

/// # Safety
/// Release the unique handle once after all borrows have ended.
#[no_mangle]
pub unsafe extern "C" fn kara_atlas_free(atlas: *mut Atlas) {
    drop(Box::from_raw(atlas));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shorter_neighbor_can_grow_without_moving_existing_masks() {
        let mut atlas = Atlas::default();
        let w = WIDTH / 2;
        let tall = vec![1; w * 10];
        assert_eq!(atlas.add(w, 10, &tall), 0);
        assert_eq!(atlas.add(w, 2, &vec![2; w * 2]), w as i32);
        assert_eq!(atlas.add(w, 8, &vec![3; w * 8]), (2 * WIDTH + w) as i32);
        assert_eq!(atlas.add(w, 10, &tall), 0);
        assert_eq!(atlas.pixels.len(), 10 * WIDTH);
        for (y, row) in atlas.pixels.chunks_exact(WIDTH).enumerate() {
            assert!(row[..w].iter().all(|&v| v == 1));
            assert!(row[w..].iter().all(|&v| v == if y < 2 { 2 } else { 3 }));
        }
        assert_eq!(atlas.add(WIDTH, HEIGHT, &vec![0; WIDTH * HEIGHT]), -2);
    }
}
