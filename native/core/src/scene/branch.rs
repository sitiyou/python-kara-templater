//! Retain independently authored subtrees. Local parent indices survive moving
//! a whole subtree in the scene. Painter order and reference cycles span roots.
use super::topology;
use crate::hook_index::Reader;
use std::{
    collections::{hash_map::Entry, HashMap},
    slice,
    sync::Arc,
};

struct Slot {
    parent: Option<usize>,
    layer: i128,
    group: bool,
    visual: bool,
    visible_face: bool,
    side: bool,
}

pub struct Branch(Vec<Slot>, Vec<Arc<[u8]>>);

impl Branch {
    pub(crate) fn named_edges(&self) -> Result<impl Iterator<Item = (&[u8], &[u8])>, String> {
        if self.1.len() != self.0.len() {
            return Err("lyric target ancestry requires named scene branches".into());
        }
        Ok(self.0.iter().enumerate().filter_map(|(i, slot)| {
            slot.parent
                .map(|p| (self.1[i].as_ref(), self.1[p].as_ref()))
        }))
    }
}

/// # Safety
/// Each 32-byte record is (i32 local parent, u32 kind, i64 layer, f64 start,
/// f64 stop), little endian. windows has two doubles per record.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch(
    data: *const u8,
    len: usize,
    windows: *mut f64,
) -> *mut Branch {
    if !len.is_multiple_of(32) {
        return std::ptr::null_mut();
    }
    let output = if len == 0 {
        &mut []
    } else {
        slice::from_raw_parts_mut(windows, len / 16)
    };
    read_branch(slice::from_raw_parts(data, len), output)
        .map_or(std::ptr::null_mut(), |b| Box::into_raw(Box::new(b)))
}

fn read_branch(bytes: &[u8], windows: &mut [f64]) -> Option<Branch> {
    let count = bytes.len() / 32;
    let mut input = Reader(bytes);
    let mut slots: Vec<Slot> = Vec::with_capacity(count);
    for i in 0..count {
        let parent = input.u32().ok()? as i32;
        let kind = input.u32().ok()?;
        if parent < -1 || kind > 3 {
            return None;
        }
        let mut layer = i64::from_le_bytes(input.take(8).ok()?.try_into().ok()?) as i128;
        let mut first = input.time().ok()?;
        let mut stop = input.time().ok()?;
        let parent = (parent >= 0).then_some(parent as usize);
        if let Some(p) = parent {
            let ancestor = slots.get(p)?;
            if !ancestor.group {
                return None;
            }
            first = first.max(windows[p * 2]);
            stop = stop.min(windows[p * 2 + 1]);
            layer += ancestor.layer;
        }
        windows[2 * i] = first;
        windows[2 * i + 1] = stop;
        slots.push(Slot {
            parent,
            layer,
            group: kind == 1,
            visual: kind != 0,
            visible_face: kind >= 2 && first < stop,
            side: kind == 3,
        });
    }
    Some(Branch(slots, Vec::new()))
}

/// # Safety
/// Supply an exclusively owned live branch and its slot names in document order.
/// UTF-8 names (including embedded NULs) are separated by 0xff, which cannot
/// occur in UTF-8. An empty branch has an empty buffer.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch_names(
    branch: &mut Branch,
    data: *const u8,
    len: usize,
) -> bool {
    if branch.0.is_empty() {
        return len == 0;
    }
    let data = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(data, len)
    };
    let names: Vec<_> = data.split(|&b| b == 0xff).map(Arc::from).collect();
    if names.len() != branch.0.len() {
        return false;
    }
    branch.1 = names;
    true
}

pub struct Directory(HashMap<Arc<[u8]>, i32>);

/// # Safety
/// Branch handles are live during this call. The resulting index owns its
/// names. On a duplicate, bad receives the second slot in document order.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_directory(
    handles: *const &Branch,
    count: usize,
    bad: &mut i32,
) -> *mut Directory {
    *bad = -1;
    let branches = branches(handles, count);
    let Some(total) = branches
        .iter()
        .try_fold(0usize, |n, b| n.checked_add(b.0.len()))
    else {
        return std::ptr::null_mut();
    };
    if total > i32::MAX as usize {
        return std::ptr::null_mut();
    }
    let mut names = HashMap::with_capacity(total);
    let mut base = 0;
    for branch in branches {
        if branch.1.len() != branch.0.len() {
            return std::ptr::null_mut();
        }
        for (i, (name, slot)) in branch.1.iter().zip(&branch.0).enumerate() {
            let index = (base + i) as i32;
            match names.entry(name.clone()) {
                Entry::Occupied(_) => {
                    *bad = index;
                    return std::ptr::null_mut();
                }
                Entry::Vacant(entry) => {
                    entry.insert(if slot.visual { index } else { -1 });
                }
            }
        }
        base += branch.0.len();
    }
    Box::into_raw(Box::new(Directory(names)))
}

/// # Safety
/// The directory is live and the name spans len bytes. Dialogues participate
/// in duplicate checking but cannot be sampled or used as visual dependencies.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_directory_find(
    index: &Directory,
    name: *const u8,
    len: usize,
) -> i32 {
    let bytes = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(name, len)
    };
    index.0.get(bytes).copied().unwrap_or(-1)
}

/// # Safety
/// Release a directory once, after all lookups have finished.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_directory_free(index: *mut Directory) {
    drop(Box::from_raw(index));
}

/// # Safety
/// Release a live branch exactly once.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch_free(branch: *mut Branch) {
    drop(Box::from_raw(branch));
}

unsafe fn branches(ptr: *const &Branch, count: usize) -> &[&Branch] {
    if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, count)
    }
}

/// # Safety
/// The branch is live, size receives the byte length, and the caller releases
/// the returned little-endian u32 slot indices with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch_faces(branch: &Branch, size: &mut usize) -> *mut u8 {
    let mut faces = Vec::new();
    for (i, _) in branch.0.iter().enumerate().filter(|(_, s)| s.visible_face) {
        let Ok(index) = u32::try_from(i) else {
            *size = 0;
            return std::ptr::null_mut();
        };
        faces.extend_from_slice(&index.to_le_bytes());
    }
    *size = faces.len();
    Box::into_raw(faces.into_boxed_slice()).cast()
}

/// # Safety
/// Roots are live branches in scene order. Optional ranks replace inherited
/// layers for arbitrarily wide host integers, one per visible face. Return
/// little-endian u32 face indices, shifted left with bit zero set for sides.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_paint_order(
    ptr: *const &Branch,
    count: usize,
    ranks: *const i64,
    rank_count: usize,
    size: &mut usize,
) -> *mut u8 {
    paint_indices(ptr, count, ranks, rank_count, false, size)
}

/// # Safety
/// Same inputs as kara_scene_paint_order. Each returned pair is the
/// branch-local visible face shifted left with its side bit, then its branch
/// index. Pairs retain global layer, side and document order.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch_paints(
    ptr: *const &Branch,
    count: usize,
    ranks: *const i64,
    rank_count: usize,
    size: &mut usize,
) -> *mut u8 {
    paint_indices(ptr, count, ranks, rank_count, true, size)
}

unsafe fn paint_indices(
    ptr: *const &Branch,
    count: usize,
    ranks: *const i64,
    rank_count: usize,
    local: bool,
    size: &mut usize,
) -> *mut u8 {
    let ranks = if rank_count == 0 {
        &[]
    } else {
        slice::from_raw_parts(ranks, rank_count)
    };
    let mut passes = Vec::new();
    let mut count_faces = 0;
    if count > u32::MAX as usize {
        *size = 0;
        return std::ptr::null_mut();
    }
    for (owner, branch) in branches(ptr, count).iter().enumerate() {
        for (face, slot) in branch.0.iter().filter(|s| s.visible_face).enumerate() {
            let layer = ranks.get(count_faces).map_or(slot.layer, |&v| v.into());
            let i = if local { face } else { count_faces };
            if i > (u32::MAX / 2) as usize {
                *size = 0;
                return std::ptr::null_mut();
            }
            let code = if local { (owner as u64) << 32 } else { 0 } | (i as u64 * 2);
            if slot.side {
                passes.push((layer, false, code + 1));
            }
            passes.push((layer, true, code));
            count_faces += 1;
        }
    }
    if !ranks.is_empty() && ranks.len() != count_faces {
        *size = 0;
        return std::ptr::null_mut();
    }
    passes.sort_unstable();
    let data: Vec<u8> = if local {
        passes
            .into_iter()
            .flat_map(|(_, _, code)| code.to_le_bytes())
            .collect()
    } else {
        passes
            .into_iter()
            .flat_map(|(_, _, code)| (code as u32).to_le_bytes())
            .collect()
    };
    *size = data.len();
    Box::into_raw(data.into_boxed_slice()).cast()
}

/// # Safety
/// Branch handles stay live throughout this call. Sparse reference records are
/// u32 (owner, count, target...) in owner order. order and dependent span n
/// nodes. A positive result is the number of cycle-affected slots in order.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_branch_refs(
    ptr: *const &Branch,
    roots: usize,
    edges: *const u32,
    len: usize,
    order: *mut u32,
    dependent: *mut u8,
    n: usize,
) -> i32 {
    let branches = branches(ptr, roots);
    if branches.iter().map(|b| b.0.len()).sum::<usize>() != n || n > i32::MAX as usize {
        return -1;
    }
    if n == 0 {
        return if len == 0 { 0 } else { -1 };
    }
    let mut edges = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(edges, len)
    };
    let order = slice::from_raw_parts_mut(order, n);
    let dependent = slice::from_raw_parts_mut(dependent, n);
    let mut nodes = Vec::with_capacity(n);
    let mut refs = Vec::new();
    for branch in branches {
        let base = nodes.len();
        for slot in &branch.0 {
            let i = nodes.len();
            let has_ref = edges.first() == Some(&(i as u32));
            let mut dependencies = 0;
            if has_ref {
                let [_, count, rest @ ..] = edges else {
                    return -1;
                };
                let Some((targets, tail)) = rest.split_at_checked(*count as usize) else {
                    return -1;
                };
                refs.extend_from_slice(targets);
                dependencies = *count;
                edges = tail;
            }
            let parent = slot.parent.map_or(-1, |p| (base + p) as i32);
            dependent[i] = u8::from(has_ref || parent >= 0 && dependent[parent as usize] != 0);
            nodes.push((parent, dependencies));
        }
    }
    if !edges.is_empty() {
        return -1;
    }
    topology(nodes.into_iter(), &refs, order)
}
