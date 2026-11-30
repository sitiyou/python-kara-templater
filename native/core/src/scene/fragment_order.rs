//! Divide the final painter order between fragment producers. Consecutive
//! passes of one named color band must be examined by the same producer.
use std::{
    cmp::Reverse,
    collections::{BinaryHeap, HashMap},
    slice,
};

fn root(parents: &mut [usize], mut i: usize) -> usize {
    while parents[i] != i {
        parents[i] = parents[parents[i]];
        i = parents[i];
    }
    i
}

fn schedule(passes: &[[u32; 2]], limit: usize, minimum: usize, stops: &mut [u32]) -> Vec<Vec<u32>> {
    let mut rows = HashMap::from([(0, 0)]);
    let mut parents = vec![0];
    let mut owners = Vec::with_capacity(passes.len());
    let mut previous = 0;
    for (i, &[row, band]) in passes.iter().enumerate() {
        let owner = *rows.entry(row).or_insert_with(|| {
            let index = parents.len();
            parents.push(index);
            index
        });
        owners.push(owner);
        if band != 0 && i > 0 && band == passes[i - 1][1] && owner != previous {
            let a = root(&mut parents, previous);
            let b = root(&mut parents, owner);
            // Slot zero is caller-owned. Other ties follow first painter occurrence.
            parents[a.max(b)] = a.min(b);
        }
        previous = owner;
    }
    for i in (0..passes.len()).rev() {
        stops[i] = if i + 1 < passes.len() && passes[i][1] != 0 && passes[i][1] == passes[i + 1][1]
        {
            stops[i + 1]
        } else {
            (i + 1) as u32
        };
    }
    let mut counts = vec![0; parents.len()];
    for owner in &mut owners {
        *owner = root(&mut parents, *owner);
        counts[*owner] += 1;
    }
    let mut independent: Vec<_> = (1..counts.len()).filter(|&i| counts[i] != 0).collect();
    independent.sort_by_key(|&i| std::cmp::Reverse(counts[i]));
    let workers = limit
        .min(independent.len())
        .min((passes.len() - counts[0]) / minimum);
    if workers < 2 {
        return vec![(0..passes.len() as u32).collect()];
    }
    let mut queue = BinaryHeap::from_iter((0..workers).map(|job| Reverse((0usize, job))));
    let mut loads = vec![0; workers];
    let mut assigned = vec![0; parents.len()];
    for owner in independent {
        let mut first = queue.peek_mut().unwrap();
        let Reverse((load, job)) = *first;
        loads[job] = load + counts[owner];
        *first = Reverse((loads[job], job));
        assigned[owner] = job + 1;
    }
    let mut groups: Vec<_> = std::iter::once(counts[0])
        .chain(loads)
        .map(Vec::with_capacity)
        .collect();
    for (position, owner) in owners.into_iter().enumerate() {
        groups[assigned[owner]].push(position as u32);
    }
    groups
}

unsafe fn input<'a, T>(ptr: *const T, n: usize) -> &'a [T] {
    if n == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, n)
    }
}

/// # Safety
/// Passes contains count pairs of owner and band indices (zero is reserved
/// for the caller and unbanded passes). Output arrays do not overlap inputs.
/// When blocks is supplied, passes are (face*2+side, block) paint records.
/// Each block supplies (owner, first face, face count) in the shared band array.
/// Stops and orders hold count u32s each, ends holds min(limit,count)+1.
/// Returns the number of output groups including the caller, or zero on error.
#[no_mangle]
pub unsafe extern "C" fn kara_fragment_schedule(
    passes: *const [u32; 2],
    count: usize,
    limit: u32,
    minimum: u32,
    blocks: *const [u32; 3],
    block_count: usize,
    bands: *const u32,
    face_count: usize,
    stops: *mut u32,
    orders: *mut u32,
    ends: *mut u32,
) -> usize {
    if count > u32::MAX as usize || minimum == 0 || limit == 0 {
        return 0;
    }
    let stops = if count == 0 {
        &mut []
    } else {
        slice::from_raw_parts_mut(stops, count)
    };
    let mut expanded = Vec::new();
    let passes = input(passes, count);
    let passes = if block_count == 0 {
        passes
    } else {
        let blocks = input(blocks, block_count);
        let bands = input(bands, face_count);
        expanded.reserve_exact(count);
        for &[record, block] in passes {
            let Some(&[owner, first, len]) = blocks.get(block as usize) else {
                return 0;
            };
            let face = record >> 1;
            if face >= len {
                return 0;
            }
            let Some(band) = first.checked_add(face).and_then(|i| bands.get(i as usize)) else {
                return 0;
            };
            expanded.push([owner, *band]);
        }
        &expanded
    };
    let groups = schedule(passes, limit as usize, minimum as usize, stops);
    let mut cursor = 0;
    for (i, group) in groups.iter().enumerate() {
        if !group.is_empty() {
            std::ptr::copy_nonoverlapping(group.as_ptr(), orders.add(cursor), group.len());
        }
        cursor += group.len();
        *ends.add(i) = cursor as u32;
    }
    groups.len()
}

/// # Safety
/// All pointers span their declared u32 counts. Out has room for n emitted
/// positions. Return -1 for invalid local indices, 0 if a required local
/// adjacency was broken by interleaving, and 1 on successful relocation.
/// Optional global band ends come from kara_fragment_schedule, one per pass.
/// A band extending outside this source must be examined in its final context.
#[no_mangle]
pub unsafe extern "C" fn kara_fragment_positions(
    order: *const u32,
    count: usize,
    emitted: *const u32,
    n: usize,
    joins: *const u32,
    joined: usize,
    band_ends: *const u32,
    total: usize,
    out: *mut u32,
) -> i32 {
    let order = input(order, count);
    let emitted = input(emitted, n);
    let joins = input(joins, joined);
    if order.windows(2).any(|p| p[0] >= p[1])
        || emitted.windows(2).any(|p| p[0] > p[1])
        || emitted.last().is_some_and(|&i| i as usize >= count)
        || joins.iter().any(|&i| i as usize >= count.saturating_sub(1))
    {
        return -1;
    }
    if total > 0 {
        let stops = input(band_ends, total);
        for (i, &p) in order.iter().enumerate() {
            let p = p as usize;
            if p >= total || stops[p] as usize <= p || stops[p] as usize > total {
                return -1;
            }
            if p > 0 && stops[p - 1] as usize > p && (i == 0 || order[i - 1] as usize != p - 1)
                || stops[p] as usize > p + 1 && order.get(i + 1).map(|&q| q as usize) != Some(p + 1)
            {
                return 0;
            }
        }
    }
    if joins
        .iter()
        .any(|&i| order[i as usize + 1] - order[i as usize] != 1)
    {
        return 0;
    }
    for (i, &index) in emitted.iter().enumerate() {
        *out.add(i) = order[index as usize];
    }
    1
}
