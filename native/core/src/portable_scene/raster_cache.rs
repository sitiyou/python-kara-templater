//! Reuse local coverage across exports that edit paint, timing or placement.
use crate::{
    masks::Mask,
    path::{Contour, Paint},
};
use std::{
    cell::RefCell,
    collections::{BTreeMap, HashMap},
    rc::Rc,
};

const LIMIT: usize = 64 * 1024 * 1024;

pub(super) struct Raster {
    pub masks: Vec<Mask>,
    pub grid: Option<std::sync::Arc<[u32]>>,
}
struct Entry {
    value: Rc<Raster>,
    stamp: u64,
    size: usize,
}
#[derive(Default)]
struct Cache {
    entries: HashMap<Rc<[u8]>, Entry>,
    ages: BTreeMap<u64, Rc<[u8]>>,
    stamp: u64,
    bytes: usize,
}
impl Cache {
    fn get(&mut self, key: &[u8]) -> Option<Rc<Raster>> {
        let entry = self.entries.get_mut(key)?;
        let key = self.ages.remove(&entry.stamp).unwrap();
        self.stamp += 1;
        entry.stamp = self.stamp;
        self.ages.insert(self.stamp, key);
        Some(entry.value.clone())
    }
    fn insert(&mut self, key: Vec<u8>, value: Rc<Raster>, limit: usize) {
        let size = key.len()
            + value.grid.as_ref().map_or(0, |g| g.len() * 4)
            + value
                .masks
                .iter()
                .map(|m| m.pixels.capacity() + size_of::<Mask>())
                .sum::<usize>()
            + 256;
        if size > limit {
            return;
        }
        while self.bytes + size > limit {
            let (_, key) = self.ages.pop_first().unwrap();
            self.bytes -= self.entries.remove(&key).unwrap().size;
        }
        self.stamp += 1;
        let key: Rc<[u8]> = key.into();
        self.ages.insert(self.stamp, key.clone());
        self.entries.insert(
            key,
            Entry {
                value,
                stamp: self.stamp,
                size,
            },
        );
        self.bytes += size;
    }
}

thread_local! {static CACHE:RefCell<Cache>=RefCell::default();}

fn cache_key(path: &[Contour], paint: &Paint) -> Vec<u8> {
    // Include the contour bytes themselves: identical font IDs or path names in
    // two requests can refer to completely different outlines.
    let mut key = crate::path::encode(path);
    key.extend(paint.flags.to_le_bytes());
    for v in [paint.border, paint.blur, paint.sweep[0], paint.sweep[1]] {
        key.extend(v.to_le_bytes());
    }
    key
}

fn render(path: &[Contour], paint: &Paint) -> super::Result<Raster> {
    let masks = crate::path::paint(path, paint, 16 * 1024 * 1024)?;
    let grid = if paint.flags & 16 != 0 && !path.is_empty() {
        Some(
            crate::path::grid(path, 1., true)?
                .into_iter()
                .skip(4)
                .map(|v| (v as f32).to_bits())
                .collect(),
        )
    } else {
        None
    };
    Ok(Raster { masks, grid })
}

pub(super) fn rasterize(path: &[Contour], paint: &Paint) -> super::Result<Rc<Raster>> {
    let key = cache_key(path, paint);
    if let Some(value) = CACHE.with_borrow_mut(|c| c.get(&key)) {
        return Ok(value);
    }
    let value = Rc::new(render(path, paint)?);
    CACHE.with_borrow_mut(|c| c.insert(key, value.clone(), LIMIT));
    Ok(value)
}

#[cfg(not(target_arch = "wasm32"))]
pub(super) fn prefetch<'a>(candidates: impl Iterator<Item = (&'a [Contour], Paint)>) {
    use std::{
        collections::HashSet,
        sync::{
            atomic::{AtomicUsize, Ordering},
            mpsc,
        },
        thread,
    };
    let mut seen = HashSet::new();
    let mut jobs = Vec::new();
    let mut keys = Vec::new();
    let mut key_bytes = 0;
    for (path, paint) in candidates {
        if !seen.insert((
            path.as_ptr(),
            path.len(),
            paint.flags,
            paint.border.to_bits(),
            paint.blur.to_bits(),
            paint.sweep.map(f64::to_bits),
        )) {
            continue;
        }
        let key = cache_key(path, &paint);
        if CACHE.with_borrow(|c| c.entries.contains_key(key.as_slice())) {
            continue;
        }
        let [_, _, w, h] = crate::path::bounds(path);
        let pad = 2. * (paint.border + 4. * paint.blur + 3.);
        // Large masks retain the ordinary serial per-glyph allocation budget.
        if (w + pad + paint.sweep[0].abs()) * (h + pad + paint.sweep[1].abs()) > 256. * 1024. {
            continue;
        }
        key_bytes += key.len();
        if key_bytes > LIMIT {
            break;
        }
        jobs.push((path, paint));
        keys.push(key);
    }
    if jobs.len() < 16 {
        return;
    }
    let workers = thread::available_parallelism()
        .map_or(1, usize::from)
        .min(8)
        .min(jobs.len());
    if workers <= 1 {
        return;
    }
    let next = AtomicUsize::new(0);
    thread::scope(|scope| {
        let (tx, rx) = mpsc::sync_channel(0);
        for _ in 0..workers {
            let (tx, jobs, next) = (tx.clone(), &jobs, &next);
            let worker = thread::Builder::new().spawn_scoped(scope, move || loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                let Some((path, paint)) = jobs.get(i) else {
                    break;
                };
                if let Ok(value) = render(path, paint) {
                    if tx.send((i, value)).is_err() {
                        break;
                    }
                }
            });
            if worker.is_err() {
                break;
            }
        }
        drop(tx);
        for (i, value) in rx {
            let key = std::mem::take(&mut keys[i]);
            CACHE.with_borrow_mut(|c| {
                if !c.entries.contains_key(key.as_slice()) {
                    c.insert(key, Rc::new(value), LIMIT);
                }
            });
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reuse_and_evict_by_last_access() {
        let mut cache = Cache::default();
        let raster = Rc::new(Raster {
            masks: vec![],
            grid: None,
        });
        for id in [0, 1] {
            cache.insert(vec![id], raster.clone(), 514);
        }
        assert!(Rc::ptr_eq(&raster, &cache.get(&[0]).unwrap()));
        cache.insert(vec![2], raster.clone(), 514);
        assert!(cache.get(&[1]).is_none());
        assert!(cache.get(&[0]).is_some());
        assert!(cache.get(&[2]).is_some());
        cache.insert(vec![3; 515], raster, 514);
        assert_eq!(cache.entries.len(), 2);
    }
    #[test]
    fn identical_outlines_share_masks_across_scenes() {
        let parse = || {
            serde_json::from_str::<Vec<Contour>>(r#"[{"start":[0,0],"segments":[[8,0],[0,8]]}]"#)
                .unwrap()
        };
        let plain = rasterize(&parse(), &Paint::default()).unwrap();
        let again = rasterize(&parse(), &Paint::default()).unwrap();
        let border = rasterize(
            &parse(),
            &Paint {
                border: 1.,
                ..Paint::default()
            },
        )
        .unwrap();
        assert!(Rc::ptr_eq(&plain, &again));
        assert!(!Rc::ptr_eq(&plain, &border));
    }
}
