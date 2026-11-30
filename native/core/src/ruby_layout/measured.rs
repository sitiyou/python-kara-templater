//! Place an editable row of already-shaped, possibly mixed-style glyphs in one pass
//! through cell spacing, hard clearance, ruby grouping and optional RTL reflection.
use super::{Cell, Layout, Options, Reading, Row, Unit};
use crate::cells::{position, Positioned, Spacing};
use std::slice;

type Result<T> = std::result::Result<T, &'static str>;
struct Input<'a>(&'a [f64]);
impl Input<'_> {
    fn fields<const N: usize>(&mut self) -> Result<[f64; N]> {
        let (v, tail) = self
            .0
            .split_first_chunk::<N>()
            .ok_or("truncated measured row")?;
        self.0 = tail;
        Ok(*v)
    }
    fn index(&mut self) -> Result<usize> {
        let [n] = self.fields()?;
        if n < 0. || n > u32::MAX as f64 || n.fract() != 0. {
            return Err("invalid measured row index");
        }
        Ok(n as usize)
    }
}
struct Glyph {
    pen: [f64; 2],
    gap: f64,
    advance: f64, // -1 when the original shaped advance was not replaced.
}
struct Settings {
    options: Options,
    percent: u32,
    biting: bool,
    body_spaced: bool,
}
impl Settings {
    fn row(&self, input: &mut Input, body: bool) -> Result<(Row, Vec<Glyph>)> {
        let count = input.index()?;
        let bounds = input.fields()?;
        if count > input.0.len() / 22 {
            return Err("truncated measured cells");
        }
        let mut row = Row {
            bounds,
            cells: Vec::with_capacity(count),
        };
        let mut glyphs = Vec::with_capacity(count);
        let gap = self.options.min_outline_gap.filter(|_| body);
        let space = !(body && self.body_spaced) && (self.percent > 0 || gap.is_some());
        let mut metrics = Vec::new();
        for _ in 0..count {
            let start = input.index()?;
            let end = input.index()?;
            let flags = input.index()?;
            let kind = input.index()?;
            let scale = input.fields()?;
            let [baseline, border, em, spacing] = input.fields()?;
            let pen = input.fields()?;
            let [gap, advance] = input.fields()?;
            let bounds: [f64; 4] = input.fields()?;
            let ink = input.fields()?;
            if end <= start
                || flags > 3
                || kind > 2
                || bounds[2] < 0.
                || bounds[3] < 0.
                || border < 0.
                || em < 0.
                || advance < 0. && advance != -1.
                || flags & 2 != 0 && scale.iter().any(|&x| x <= 0.)
            {
                return Err("invalid measured glyph cell");
            }
            let cell = Cell {
                start,
                end,
                bounds,
                ink: (flags & 1 != 0).then_some(ink),
                baseline,
                border,
                italic_scale: (flags & 2 != 0).then_some(scale),
                placement: [0.; 5],
            };
            if space {
                metrics.push(cell.spacing_input(em, spacing, kind as f64));
            }
            row.cells.push(cell);
            glyphs.push(Glyph { pen, gap, advance });
        }
        if space {
            let mut places = vec![Positioned::default(); count];
            position(
                &metrics,
                &mut places,
                row.bounds[0],
                Spacing {
                    percent: self.percent,
                    allow_biting: self.biting,
                    gap: gap.unwrap_or(-1.),
                    reserved: self.options.reserved_border,
                    secondary: self.options.secondary_width,
                    rtl: body && self.options.right_to_left,
                },
            );
            for ((cell, glyph), p) in row.cells.iter_mut().zip(&mut glyphs).zip(places) {
                cell.space(&mut glyph.pen, &p, self.percent != 0);
                if self.percent != 0 {
                    glyph.advance = p.advance;
                }
                if p.clearance != 0. {
                    glyph.gap = p.clearance;
                }
            }
            row.bounds();
        }
        Ok((row, glyphs))
    }
}
fn plan(data: &[f64]) -> Result<Vec<u8>> {
    if data.iter().any(|v| !v.is_finite()) {
        return Err("nonfinite measured row");
    }
    let mut input = Input(data);
    let flags = input.index()?;
    let percent = input.index()? as u32;
    let [gap, reserved, secondary, ruby_gap] = input.fields()?;
    if flags > 15
        || !(percent == 0 || (10..=100).contains(&percent))
        || gap < 0. && gap != -1.
        || reserved < 0.
        || secondary < 0.
    {
        return Err("invalid measured row spacing");
    }
    let settings = Settings {
        options: Options {
            ruby_gap,
            group_baseline: flags & 2 != 0,
            right_to_left: flags & 1 != 0,
            min_outline_gap: (gap >= 0.).then_some(gap),
            reserved_border: reserved,
            secondary_width: secondary,
        },
        percent,
        biting: flags & 4 != 0,
        body_spaced: flags & 8 != 0,
    };
    let mut units = Vec::new();
    let mut next = 0;
    for _ in 0..input.index()? {
        let start = input.index()?;
        let end = input.index()?;
        let mode = input.index()?;
        if start != next || end < start || mode > 3 {
            return Err("invalid measured lyric unit");
        }
        units.push(Unit {
            start,
            end,
            join: mode & 1 != 0,
            spill: mode & 2 != 0,
        });
        next = end;
    }
    let (body, body_glyphs) = settings.row(&mut input, true)?;
    if body.cells.iter().any(|c| c.end > next) {
        return Err("measured glyph outside lyric unit ranges");
    }
    let mut readings = Vec::new();
    let mut glyphs = vec![body_glyphs];
    while !input.0.is_empty() {
        let unit = input.index()?;
        if unit >= units.len() {
            return Err("invalid measured reading unit");
        }
        let (row, cells) = settings.row(&mut input, false)?;
        readings.push(Reading { unit, row });
        glyphs.push(cells);
    }
    let rtl = settings.options.right_to_left;
    let mut layout = Layout {
        body,
        readings,
        units,
        options: settings.options,
    };
    // A plain row can retain a cluster across unit boundaries until independent
    // syllable placement is requested. Ruby placement checks group boundaries.
    let bounds = if layout.readings.is_empty() && !rtl {
        layout.body.bounds();
        layout.body.bounds
    } else {
        layout.arrange()?
    };
    let mut out = vec![0];
    let mut write = |v: f64| out.extend(v.to_le_bytes());
    bounds.into_iter().for_each(&mut write);
    let rows = std::iter::once((&layout.body, None))
        .chain(layout.readings.iter().map(|r| (&r.row, Some(r.unit))));
    for ((row, unit), glyphs) in rows.zip(glyphs) {
        row.bounds.into_iter().for_each(&mut write);
        for (cell, g) in row.cells.iter().zip(glyphs) {
            let (pen, gap) = cell.placed(g.pen, g.gap, rtl);
            let source = unit.map_or_else(
                || {
                    crate::text_bounds::ranges::candidates(
                        &layout.units,
                        [cell.start, cell.end],
                        |u| [u.start, u.end],
                        true,
                    )
                },
                |i| i..i + 1,
            );
            for n in [
                source.start as f64,
                source.end as f64,
                pen[0],
                pen[1],
                gap,
                g.advance,
            ]
            .into_iter()
            .chain(cell.bounds)
            .chain(cell.ink.unwrap_or([0.; 4]))
            {
                write(n);
            }
        }
    }
    Ok(out)
}

/// # Safety
/// Input is len aligned float64 values, size is writable. Release the status and
/// little-endian result using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_measured_rows(
    ptr: *const f64,
    len: usize,
    size: &mut usize,
) -> *mut u8 {
    let bytes = plan(if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, len)
    })
    .unwrap_or_else(|error| [b"\x01".as_slice(), error.as_bytes()].concat());
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
