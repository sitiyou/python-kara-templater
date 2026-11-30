//! Plan containment and reference evaluation in document order. Bindings map
//! host identities to integer node indices once, before crossing the boundary.
pub(crate) mod boundaries;
pub(crate) mod branch;
pub(crate) mod fragment_order;
pub(crate) mod intervals;
use std::slice;

#[repr(C)]
pub struct Node {
    parent: i32,
    dependencies: u32,
    start: f64,
    end: f64,
}

#[repr(C)]
pub struct Plan {
    start: f64,
    end: f64,
}

/// # Safety
/// Inputs and outputs are disjoint arrays of their declared lengths. Parents
/// precede children. refs contains each node's extra dependencies in sequence.
/// order receives dependency order. On a cycle its first returned-count
/// elements instead identify all affected nodes in document order.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_plan(
    nodes: *const Node,
    count: usize,
    refs: *const u32,
    refs_len: usize,
    plan: *mut Plan,
    order: *mut u32,
) -> i32 {
    if count == 0 {
        return if refs_len == 0 { 0 } else { -1 };
    }
    let nodes = slice::from_raw_parts(nodes, count);
    let refs = if refs_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(refs, refs_len)
    };
    let plan = slice::from_raw_parts_mut(plan, count);
    let order = slice::from_raw_parts_mut(order, count);
    plan_nodes(nodes, refs, plan, order)
}

fn plan_nodes(nodes: &[Node], refs: &[u32], plan: &mut [Plan], order: &mut [u32]) -> i32 {
    for (i, node) in nodes.iter().enumerate() {
        let (mut start, mut end) = (node.start, node.end);
        if !start.is_finite() || !end.is_finite() || node.parent < -1 {
            return -1;
        }
        if node.parent >= 0 {
            let p = node.parent as usize;
            if p >= i {
                return -1;
            }
            start = start.max(plan[p].start);
            end = end.min(plan[p].end);
        }
        plan[i] = Plan { start, end };
    }
    topology(
        nodes.iter().map(|n| (n.parent, n.dependencies)),
        refs,
        order,
    )
}

fn topology(nodes: impl Iterator<Item = (i32, u32)>, refs: &[u32], order: &mut [u32]) -> i32 {
    let count = order.len();
    let mut offset = 0;
    let mut remaining = vec![0usize; count];
    let mut children = vec![Vec::new(); count];
    let mut ready = Vec::new();
    for (i, (parent, dependencies)) in nodes.enumerate() {
        if parent >= 0 {
            children[parent as usize].push(i);
            remaining[i] += 1;
        }
        let Some(deps) = refs
            .get(offset..)
            .and_then(|s| s.get(..dependencies as usize))
        else {
            return -1;
        };
        for &j in deps {
            if j as usize >= count {
                return -1;
            }
            children[j as usize].push(i);
            remaining[i] += 1;
        }
        offset += deps.len();
        if remaining[i] == 0 {
            ready.push(i);
        }
    }
    if offset != refs.len() {
        return -1;
    }
    let mut emitted = 0;
    let mut next = Vec::new();
    while !ready.is_empty() {
        for i in ready.drain(..) {
            order[emitted] = i as u32;
            emitted += 1;
            for &j in &children[i] {
                remaining[j] -= 1;
                if remaining[j] == 0 {
                    next.push(j);
                }
            }
        }
        next.sort_unstable();
        std::mem::swap(&mut ready, &mut next);
    }
    if emitted == count {
        return 0;
    }
    let mut n = 0;
    for (i, &pending) in remaining.iter().enumerate() {
        if pending > 0 {
            order[n] = i as u32;
            n += 1;
        }
    }
    n as i32
}
