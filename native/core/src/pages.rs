//! Karaoke row and column pagination. User-defined page/section boundaries
//! are supplied by the host before the batch is scheduled.
pub(crate) mod metrics;
mod preview;
mod rotation;
pub(crate) mod source;
use super::Line;
use std::{ops::Range, slice};

#[repr(C)]
pub struct PageLine {
    line: Line,
    boundary: f64, // 0 continuous, 1 page, 2 section
}

#[repr(C)]
#[derive(Default, Clone, Copy)]
pub struct PagePlacement {
    page: f64,
    row: f64,
    start: f64,
    end: f64,
}

struct Page {
    range: Range<usize>,
    offset: usize,
}

struct Options {
    rows: usize,
    anchor: u32,
    vertical: bool,
    reset_on_lead: bool,
    sync_entry: bool,
    sync_ending: bool,
    sync_each: bool,
    fill: bool,
    gap: f64,
}

impl Options {
    fn new(rows: u32, anchor: u32, flags: u32, gap: f64) -> Self {
        Self {
            rows: rows as usize,
            anchor,
            vertical: flags & 1 != 0,
            reset_on_lead: flags & 2 != 0,
            sync_entry: flags & 4 != 0,
            sync_ending: flags & 8 != 0,
            sync_each: flags & 16 != 0,
            fill: flags & 32 != 0,
            gap,
        }
    }

    fn page(&self, lines: &[PageLine], range: Range<usize>) -> Page {
        let spare = self.rows - range.len();
        let offset = if self.vertical || self.reset_on_lead && lines[range.start].line.lead != 0. {
            0
        } else {
            match self.anchor {
                1 => spare.div_ceil(2),
                2 if range.len() > 1 => spare,
                _ => 0,
            }
        };
        Page { range, offset }
    }
}

fn handoff(
    lines: &[PageLine],
    windows: &mut [PagePlacement],
    j: usize,
    i: usize,
    gap: f64,
) -> Result<(), (usize, usize)> {
    let old = &lines[j].line;
    let new = &lines[i].line;
    let left = old.required_end;
    let right = new.required_start;
    if left > right {
        return Err((j, i));
    }
    let before = windows[j].end;
    let after = windows[i].start;
    if new.adaptive != 0. {
        if before + gap <= after {
            return Ok(());
        }
        let boundary = old.adaptive_boundary(before, new);
        let end = before.min(boundary);
        windows[j].end = end;
        windows[i].start = after
            .max(boundary)
            .max(right.min(new.start - new.entrance).min(end + gap));
    } else {
        let gap = gap.min(right - left);
        let end = left.max(before.min(after - gap));
        windows[j].end = end;
        windows[i].start = after.max(right.min(end + gap));
    }
    Ok(())
}

fn schedule(
    lines: &[PageLine],
    windows: &mut [PagePlacement],
    opts: &Options,
) -> Result<(), (usize, usize)> {
    let mut pages = Vec::new();
    let mut sections = Vec::new();
    let mut begin = 0;
    let mut section = 0;
    for i in 1..lines.len() {
        if lines[i].boundary != 0. || i - begin == opts.rows {
            pages.push(opts.page(lines, begin..i));
            begin = i;
        }
        if lines[i].boundary == 2. {
            sections.push(section..pages.len());
            section = pages.len();
        }
    }
    pages.push(opts.page(lines, begin..lines.len()));
    sections.push(section..pages.len());
    for page in &pages {
        for (lane, i) in page.range.clone().enumerate() {
            windows[i] = PagePlacement {
                page: page.range.start as f64,
                row: (page.offset + lane) as f64,
                start: lines[i].line.preview,
                end: lines[i].line.tail,
            };
        }
    }
    let mut predecessors = vec![None; lines.len()];
    let mut successors = vec![None; lines.len()];
    let mut occupants = vec![None::<usize>; opts.rows];
    for section in sections {
        let pages = &pages[section];
        for pair in pages.windows(2) {
            let (before, after) = (&pair[0], &pair[1]);
            for i in after.range.clone() {
                let lane = after.offset + i - after.range.start;
                if let Some(relative) = lane
                    .checked_sub(before.offset)
                    .filter(|&x| x < before.range.len())
                {
                    let j = before.range.start + relative;
                    predecessors[i] = Some(j);
                    successors[j] = Some(i);
                    handoff(lines, windows, j, i, opts.gap)?;
                }
            }
        }
        for (k, page) in pages.iter().enumerate() {
            let first = page
                .range
                .clone()
                .map(|i| lines[i].line.preview)
                .fold(f64::INFINITY, f64::min);
            let last = page
                .range
                .clone()
                .map(|i| windows[i].end)
                .fold(0., f64::max);
            for i in page.range.clone() {
                if opts.sync_entry && (k == 0 || opts.sync_each) {
                    let floor = predecessors[i].map_or(0., |j| windows[j].end + opts.gap);
                    windows[i].start = windows[i].start.min(floor.max(first));
                }
                if opts.sync_ending && (k + 1 == pages.len() || opts.sync_each) {
                    let ceiling = successors[i].map_or(last, |j| windows[j].start - opts.gap);
                    windows[i].end = windows[i].end.max(ceiling.min(last));
                }
            }
        }
        if opts.fill {
            let last = pages.last().unwrap();
            let section_end = last
                .range
                .clone()
                .map(|i| windows[i].end)
                .fold(0., f64::max);
            for page in pages {
                for i in page.range.clone() {
                    if let Some(j) = successors[i] {
                        windows[i].end = windows[i].end.max(windows[j].start - opts.gap);
                    } else if last.range.contains(&i) {
                        windows[i].end = section_end;
                    }
                }
            }
        }
        for page in pages {
            for i in page.range.clone() {
                let lane = windows[i].row as usize;
                if let Some(j) = occupants[lane].replace(i) {
                    if windows[j].end + opts.gap > windows[i].start {
                        handoff(lines, windows, j, i, opts.gap)?;
                    }
                }
            }
        }
    }
    for page in pages {
        for i in (page.range.start..page.range.end - 1).rev() {
            windows[i].end = windows[i]
                .end
                .min(lines[i].line.required_end.max(windows[i + 1].end));
        }
    }
    Ok(())
}

/// # Safety
/// input and output must provide disjoint arrays of count valid records.
#[no_mangle]
pub unsafe extern "C" fn kara_pages(
    input: *const PageLine,
    output: *mut PagePlacement,
    count: usize,
    rows: u32,
    anchor: u32,
    flags: u32,
    gap: f64,
) -> usize {
    if count == 0 {
        return 0;
    }
    if !(1..=8).contains(&rows) {
        return usize::MAX;
    }
    let opts = Options::new(rows, anchor, flags, gap);
    let windows = slice::from_raw_parts_mut(output, count);
    if let Err((j, i)) = schedule(slice::from_raw_parts(input, count), windows, &opts) {
        windows[i].row = j as f64;
        i + 1
    } else {
        0
    }
}

#[repr(C)]
pub struct Geometry {
    left: f64,
    top: f64,
    width: f64,
    height: f64,
    body_width: f64,
    em: f64,
    lyric_width: f64,
    baseline: f64,
    ascent: f64,
    descent: f64,
    ruby: f64,
}

#[repr(C)]
pub struct Region {
    left: f64,
    top: f64,
    width: f64,
    height: f64,
    script_height: f64,
}

#[repr(C)]
pub struct Placed {
    timing: PagePlacement,
    x: f64,
    y: f64,
}

fn alignment(rows: usize, lane: usize) -> usize {
    match rows {
        1 => 1,
        3 => lane,
        _ => 2 * (lane % 2),
    }
}

fn place(
    lines: &[PageLine],
    boxes: &[Geometry],
    windows: &[PagePlacement],
    region: &Region,
    options: &Options,
    smart: u32,
    output: &mut [Placed],
) {
    let rows = options.rows;
    let scale = region.script_height / 1080.;
    let mut spacing = [90., 45., 60., 40., 25., 15., 8., 0.][rows - 1] * scale;
    let mut margin = if rows == 2 { 60. } else { 80. } * scale;
    if options.vertical {
        spacing = spacing.round_ties_even();
        margin = margin.round_ties_even();
    }
    let mut lanes: Vec<_> = boxes
        .iter()
        .zip(windows)
        .map(|(b, w)| super::Occupant {
            slot: w.row,
            start: w.start,
            end: w.end,
            extent: if options.vertical {
                b.width
            } else {
                b.ascent + b.descent + b.ruby
            },
        })
        .collect();
    let body = boxes
        .iter()
        .map(|b| {
            if options.vertical {
                b.body_width
            } else {
                b.ascent + b.descent
            }
        })
        .fold(0., f64::max);
    let mut above = vec![0.; lanes.len()];
    super::lane_distances(&lanes, &mut above, body, spacing);
    if options.vertical {
        for (i, b) in boxes.iter().enumerate() {
            let room = region.height - b.height;
            let top = match options.anchor {
                0 => margin,
                1 => (room / 2.).floor().max(0.),
                _ => room - margin,
            };
            let x = region.width - margin - above[i] - (b.left + b.width);
            output[i] = Placed {
                timing: windows[i],
                x: region.left + x.round_ties_even(),
                y: region.top + top - b.top,
            };
        }
        return;
    }
    for lane in &mut lanes {
        lane.slot = (rows - 1) as f64 - lane.slot;
    }
    let mut below = vec![0.; lanes.len()];
    super::lane_distances(&lanes, &mut below, body, spacing);
    let inset = (50. * scale).min(region.width / 4.);
    let width = region.width - 2. * inset;
    for group in windows.chunk_by(|a, b| a.page == b.page) {
        let start = group[0].page as usize;
        let lead = options.reset_on_lead && lines[start].line.lead != 0.;
        let offset = if options.anchor == 2 && !lead {
            rows - group.len()
        } else {
            0
        };
        let mut widths = [0f64; 3];
        for (i, b) in boxes[start..start + group.len()].iter().enumerate() {
            let slot = alignment(rows, offset + i);
            widths[slot] = widths[slot].max(b.lyric_width);
        }
        let slack = width - widths.iter().sum::<f64>() + boxes[start].em;
        for (i, &w) in group.iter().enumerate() {
            let j = start + i;
            let b = &boxes[j];
            let room = width - b.width;
            let slot = alignment(rows, (offset + w.row as usize).min(rows - 1));
            let x = if slot == 1 || group.len() == 1 && smart != 0 && !lead {
                room / 2.
            } else {
                let dx = match smart {
                    1 if widths[0] != 0. && widths[2] != 0. => {
                        let extra = (b.width - widths[alignment(rows, offset + i)]).max(0.);
                        (slack - extra).max(0.) / 2.
                    }
                    2 => ((width + b.em) / 2. - b.width).max(0.),
                    _ => 0.,
                };
                if slot == 0 {
                    dx
                } else {
                    room - dx
                }
            };
            let top = region.top + margin + above[j];
            let bottom = region.top + region.height - margin - below[j] - lanes[j].extent;
            let y = match options.anchor {
                0 => top,
                1 => (top + bottom) / 2.,
                _ => bottom,
            };
            output[j] = Placed {
                timing: w,
                x: region.left + inset + x - b.left,
                y: y + b.ruby + b.ascent - b.baseline,
            };
        }
    }
}

/// # Safety
/// input, boxes, output span count records; region points to one Region.
/// The buffers remain live and output is disjoint from all inputs.
#[no_mangle]
pub unsafe extern "C" fn kara_layout_rows(
    input: *const PageLine,
    boxes: *const Geometry,
    output: *mut Placed,
    count: usize,
    region: *const Region,
    rows: u32,
    anchor: u32,
    smart: u32,
    flags: u32,
    gap: f64,
) -> usize {
    if count == 0 {
        return 0;
    }
    if !(1..=8).contains(&rows) {
        return usize::MAX;
    }
    let lines = slice::from_raw_parts(input, count);
    let opts = Options::new(rows, anchor, flags, gap);
    let mut windows = vec![PagePlacement::default(); count];
    let output = slice::from_raw_parts_mut(output, count);
    if let Err((j, i)) = schedule(lines, &mut windows, &opts) {
        output[i].timing.row = j as f64;
        return i + 1;
    }
    place(
        lines,
        slice::from_raw_parts(boxes, count),
        &windows,
        &*region,
        &opts,
        smart,
        output,
    );
    0
}
