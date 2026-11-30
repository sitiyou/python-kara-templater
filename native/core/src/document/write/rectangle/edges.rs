//! Refine quadratic screen-space rectangle edges, retaining host evaluation at each split.
//! Both frontends supply the same three bound samples at full host precision.
use super::centisecond;
use std::slice;

type Span = [f64; 2];
type Bounds = [f64; 4];

pub struct Edges {
    pending: Vec<Span>,
    current: Option<Span>,
    emitted: usize,
    visible: Span,
    tolerance: f64,
    budget: usize,
}

fn visible([a, b]: Span, [lo, hi]: Span) -> bool {
    centisecond(a.max(lo)) < centisecond(b.min(hi))
}

fn error(first: Bounds, middle: Bounds, last: Bounds) -> f64 {
    let mut bound = 0f64;
    for ((a, m), b) in first.into_iter().zip(middle).zip(last) {
        let (left, right) = (a.round_ties_even(), b.round_ties_even());
        // Difference between the true quadratic and the renderer's linear
        // interpolation of integer endpoints. Check its interior extremum.
        let quadratic = 2. * (a + b - 2. * m);
        let linear = b - a - quadratic - (right - left);
        let constant = a - left;
        bound = bound.max(constant.abs()).max((b - right).abs());
        if quadratic.abs() > 1e-12 {
            let vertex = -linear / (2. * quadratic);
            if vertex > 0. && vertex < 1. {
                bound = bound.max(((quadratic * vertex + linear) * vertex + constant).abs());
            }
        }
    }
    bound
}

/// # Safety
/// Knots covers n ascending finite doubles. Free the returned cursor exactly once.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_edges_new(
    knots: *const f64,
    n: usize,
    lo: f64,
    hi: f64,
    tolerance: f64,
    budget: u32,
) -> *mut Edges {
    if n == 0
        || !lo.is_finite()
        || !hi.is_finite()
        || lo > hi
        || !tolerance.is_finite()
        || tolerance <= 0.
    {
        return std::ptr::null_mut();
    }
    let knots = slice::from_raw_parts(knots, n);
    if knots.iter().any(|v| !v.is_finite()) || knots.windows(2).any(|k| k[0] >= k[1]) {
        return std::ptr::null_mut();
    }
    let window = [lo, hi];
    let pending = knots
        .windows(2)
        .rev()
        .map(|k| [k[0], k[1]])
        .filter(|&s| visible(s, window))
        .collect();
    Box::into_raw(Box::new(Edges {
        pending,
        current: None,
        emitted: 0,
        visible: window,
        tolerance,
        budget: budget as usize,
    }))
}

/// # Safety
/// Cursor is live. After the initial null input each input contains start,
/// midpoint and left-limit end bounds. out receives the next requested pair.
/// Bit 0 asks for another span, bit 1 accepts the previous span.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_edges_step(
    cursor: &mut Edges,
    bounds: *const [Bounds; 3],
    out: &mut Span,
) -> i32 {
    let mut status = 0;
    if let Some([a, b]) = cursor.current.take() {
        let Some(&[first, middle, last]) = bounds.as_ref() else {
            return -1;
        };
        if first
            .iter()
            .chain(&middle)
            .chain(&last)
            .any(|v| !v.is_finite())
        {
            return -1;
        }
        if error(first, middle, last) > cursor.tolerance + 1e-9 {
            let split = centisecond((a + b) * 0.5);
            if !(a < split && split < b) {
                return -2;
            }
            cursor.pending.extend([[split, b], [a, split]]);
        } else {
            cursor.emitted += 1;
            status = 2;
        }
        if cursor.emitted + cursor.pending.len() > cursor.budget {
            return -3;
        }
    } else if !bounds.is_null() {
        return -1;
    }
    while let Some(span) = cursor.pending.pop() {
        if visible(span, cursor.visible) {
            cursor.current = Some(span);
            *out = span;
            return status | 1;
        }
    }
    status
}

/// # Safety
/// The caller owns this live cursor and has finished sampling it.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_edges_free(ptr: *mut Edges) {
    drop(Box::from_raw(ptr));
}
