//! Bound strict-rotation previews before shaping, retaining lane handoffs and co-visible predecessors.
use serde::Deserialize;
use std::slice;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Request {
    rows: usize,
    window: [f64; 2],
    preview: f64,
    // Maximum entrance, exit and release durations across the selected recipe.
    padding: [f64; 3],
    measured_gaps: bool,
    // Authored display, sung interval and reset-before-line flag, in source order.
    lines: Vec<([f64; 2], [f64; 2], bool)>,
}
impl Request {
    fn select(self) -> Result<[usize; 2], &'static str> {
        let n = self.lines.len();
        if self.rows == 0 || self.window[0] >= self.window[1] {
            return Err("invalid rotation preview rows or window");
        }
        if n == 0 {
            return Ok([0, 0]);
        }
        let [entry, exit, release] = self.padding;
        let mut lanes = vec![Vec::new(); self.rows.min(n)];
        let mut row = 0;
        let mut windows = Vec::with_capacity(n);
        for (i, &([a, b], [lo, hi], reset)) in self.lines.iter().enumerate() {
            if reset {
                row = 0;
            }
            lanes[row].push(i);
            row = (row + 1) % lanes.len();
            windows.push([
                (a - self.preview).min(lo - self.preview.max(entry)),
                b.max(hi + 1.) + exit + release + entry,
            ]);
        }
        for lane in &lanes {
            for pair in lane.windows(2) {
                let (i, j) = (pair[0], pair[1]);
                windows[i][1] = windows[i][1].min(self.lines[j].1[0]);
                windows[j][0] = windows[j][0].max(self.lines[i].1[1]);
            }
        }
        let mut needed: Vec<_> = windows
            .iter()
            .map(|&[a, b]| a < self.window[1] && self.window[0] < b)
            .collect();
        if !needed.iter().any(|v| *v) {
            return Ok([0, 0]);
        }
        if self.measured_gaps {
            for (r, lane) in lanes.iter().enumerate().rev() {
                let mut peers: Vec<_> = lane
                    .iter()
                    .filter(|&&i| needed[i])
                    .map(|&i| windows[i])
                    .collect();
                if peers.is_empty() {
                    continue;
                }
                peers.sort_unstable_by(|a, b| a[0].total_cmp(&b[0]));
                let mut end = f64::NEG_INFINITY;
                for peer in &mut peers {
                    end = end.max(peer[1]);
                    peer[1] = end;
                }
                for &i in lanes[..r].iter().flatten() {
                    let [a, b] = windows[i];
                    let count = peers.partition_point(|p| p[0] < b);
                    needed[i] |= count > 0 && peers[count - 1][1] > a;
                }
            }
        }
        let mut first = n;
        let mut stop = 0;
        for lane in &lanes {
            for (j, &i) in lane.iter().enumerate().filter(|(_, i)| needed[**i]) {
                first = first.min(lane[j.saturating_sub(1)]);
                stop = stop.max(lane.get(j + 1).copied().unwrap_or(i) + 1);
            }
        }
        let i = lanes[0].partition_point(|t| *t <= first);
        Ok([lanes[0][i - 1], stop])
    }
}
/// # Safety
/// Input spans n UTF-8 bytes; release the status-prefixed output with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_preview_slice(ptr: *const u8, n: usize, out: *mut usize) -> *mut u8 {
    let r = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, n))
        .map_err(|e| e.to_string())
        .and_then(|r| r.select().map_err(str::to_owned));
    crate::ass::response(r, &mut *out)
}
