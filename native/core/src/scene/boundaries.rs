//! Propagate authored timestamps through parent and delayed follow edges.
use crate::timeline::samples::LIMIT;
use serde::Deserialize;

#[derive(Clone, Copy, Deserialize)]
pub(crate) struct Delayed {
    pub target: usize,
    #[serde(default)]
    pub delay: f64,
}

#[derive(Clone, Copy, Deserialize)]
pub(crate) struct Links {
    pub parent: Option<usize>,
    pub follow: Option<Delayed>,
}
impl Links {
    fn dependencies(self) -> impl Iterator<Item = (usize, f64)> {
        self.parent
            .map(|p| (p, 0.))
            .into_iter()
            .chain(self.follow.map(|f| (f.target, f.delay)))
    }
}

pub(crate) fn collect(
    count: usize,
    window: Option<[f64; 2]>,
    links: impl Fn(usize) -> Links,
    local: impl Fn(usize, [f64; 2], &mut Vec<f64>),
) -> Result<Vec<f64>, &'static str> {
    if count == 0 || window.is_some_and(|[lo, hi]| lo > hi || !lo.is_finite() || !hi.is_finite()) {
        return Err("invalid world breakpoint window or empty graph");
    }
    let root = count - 1;
    let mut windows = vec![[f64::INFINITY, f64::NEG_INFINITY]; count];
    let mut readers = vec![0; count];
    windows[root] = window.unwrap_or([f64::NEG_INFINITY, f64::INFINITY]);
    // A dependency can be reached at different delays. Retain the envelope
    // of the requested intervals and narrow it again at each outgoing edge.
    for i in (0..count).rev() {
        let [lo, hi] = windows[i];
        if lo > hi {
            continue;
        }
        for (target, delay) in links(i).dependencies() {
            if target >= i {
                return Err("world dependencies must precede their owner");
            }
            let range = &mut windows[target];
            // Round outwards on both sides of subtraction, including when
            // the target's clock nearly cancels a large signed delay.
            range[0] = range[0].min((lo.next_down() - delay).next_down());
            range[1] = range[1].max((hi.next_up() - delay).next_up());
            readers[target] += 1;
        }
    }
    let mut breaks = vec![Vec::<f64>::new(); count];
    for i in 0..count {
        let [lo, hi] = windows[i];
        if lo > hi {
            continue;
        }
        let mut points = Vec::new();
        local(i, [lo, hi], &mut points);
        for (target, delay) in links(i).dependencies() {
            let source = &breaks[target];
            let first = source.partition_point(|&t| t + delay < lo);
            let stop = source.partition_point(|&t| t + delay <= hi);
            points.extend(source[first..stop].iter().map(|&t| t + delay));
            readers[target] -= 1;
            if readers[target] == 0 {
                breaks[target] = Vec::new();
            }
        }
        points.sort_unstable_by(f64::total_cmp);
        points.dedup();
        if window.is_some() && points.len() > LIMIT + 2 {
            return Err("too many world motion breakpoints");
        }
        breaks[i] = points;
    }
    Ok(breaks.pop().unwrap())
}
