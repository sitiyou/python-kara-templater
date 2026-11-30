//! Seekable half-open lifetimes, returning original painter order.
pub(crate) struct Index {
    order: Vec<usize>,
    bounds: Vec<[f64; 2]>,
}
impl Index {
    pub(crate) fn new(times: &[[f64; 2]]) -> Result<Self, &'static str> {
        if times
            .iter()
            .any(|&[a, b]| !(a.is_finite() && b.is_finite() && a < b))
        {
            return Err("invalid draw interval");
        }
        let count = times.len();
        let mut order: Vec<_> = (0..count).collect();
        order.sort_unstable_by(|&i, &j| times[i][0].total_cmp(&times[j][0]).then(i.cmp(&j)));
        let mut bounds = vec![[0.; 2]; count];
        bounds.extend(order.iter().map(|&i| times[i]));
        for i in (1..count).rev() {
            let [a, b] = bounds[2 * i];
            let [c, d] = bounds[2 * i + 1];
            bounds[i] = [a.min(c), b.max(d)];
        }
        Ok(Self { order, bounds })
    }
    fn matching(&self, accepts: impl Fn([f64; 2]) -> bool) -> Vec<usize> {
        let mut matches = Vec::new();
        if self.order.is_empty() {
            return matches;
        }
        let mut pending = vec![1];
        while let Some(i) = pending.pop() {
            if !accepts(self.bounds[i]) {
                continue;
            }
            if i >= self.order.len() {
                matches.push(self.order[i - self.order.len()]);
            } else {
                pending.extend([2 * i, 2 * i + 1]);
            }
        }
        matches.sort_unstable();
        matches
    }

    /// None means the query includes the entire tree, already in input order.
    pub(crate) fn window(&self, start: f64, end: f64) -> Option<Vec<usize>> {
        let &[first, stop] = self.bounds.get(1)?;
        if start <= first && end >= stop {
            return None;
        }
        Some(self.matching(|[a, b]| a < end && start < b))
    }
    fn at(&self, time: f64) -> Vec<usize> {
        self.matching(|[a, b]| a <= time && time < b)
    }
}

/// # Safety
/// times contains count aligned pairs. Release the returned handle with kara_free_intervals.
#[no_mangle]
pub unsafe extern "C" fn kara_intervals(times: *const [f64; 2], count: usize) -> *mut Index {
    let times = if count == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(times, count)
    };
    Index::new(times).map_or(std::ptr::null_mut(), |index| Box::into_raw(Box::new(index)))
}
/// # Safety
/// index is a live handle, count is writable. Release returned u32 indices with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_interval_query(
    index: &Index,
    start: f64,
    end: f64,
    window: u32,
    count: *mut usize,
) -> *mut u8 {
    let selected = if window != 0 {
        index
            .window(start, end)
            .unwrap_or_else(|| (0..index.order.len()).collect())
    } else {
        index.at(start)
    };
    let bytes: Vec<_> = selected
        .into_iter()
        .flat_map(|i| (i as u32).to_ne_bytes())
        .collect();
    *count = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
/// # Safety
/// index is owned and has no outstanding queries.
#[no_mangle]
pub unsafe extern "C" fn kara_free_intervals(index: *mut Index) {
    drop(Box::from_raw(index));
}

#[cfg(test)]
mod tests {
    use super::Index;

    #[test]
    fn half_open_queries_preserve_input_order_across_backward_seeks() {
        let input = [
            [2., 5.],
            [0., 4.],
            [4., 5.],
            [1., 2.],
            [2., 3.],
            [2., 5.],
            [0.5, 1.],
        ];
        for count in 0..=input.len() {
            let times = &input[..count];
            let index = Index::new(times).unwrap();
            for t in (0..=10).rev() {
                let t = f64::from(t) / 2.;
                let expected = |end: Option<f64>| {
                    times
                        .iter()
                        .enumerate()
                        .filter_map(|(i, &[a, b])| {
                            (t < b && end.map_or(a <= t, |e| a < e)).then_some(i)
                        })
                        .collect::<Vec<_>>()
                };
                assert_eq!(index.at(t), expected(None));
                for duration in [0.25, 1., 8.] {
                    let end = t + duration;
                    let selected = index.window(t, end).unwrap_or_else(|| (0..count).collect());
                    assert_eq!(selected, expected(Some(end)));
                }
            }
        }
    }
}
