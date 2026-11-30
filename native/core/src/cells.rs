//! Horizontal layout of shaped clusters. Shaping hosts provide typographic
//! advances and ink boxes in script pixels; the algorithm retains pen offsets.
use std::slice;

#[repr(C)]
pub struct Cell {
    pub(crate) left: f64,
    pub(crate) width: f64,
    pub(crate) ink_left: f64,
    pub(crate) ink_width: f64,
    pub(crate) ink: f64,
    pub(crate) em: f64,
    pub(crate) spacing: f64,
    pub(crate) border: f64,
    pub(crate) kind: f64, // 0 space, 1 single character, 2 shaped cluster
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct Positioned {
    pub(crate) left: f64,
    pub(crate) width: f64,
    pub(crate) delta: f64,
    pub(crate) clearance: f64,
    pub(crate) advance: f64,
}

/// Accumulated pen displacement needed to keep neighboring painted outlines apart.
#[derive(Default)]
pub(super) struct Clearance {
    shift: f64,
    previous: Option<(f64, f64)>,
}

impl Clearance {
    pub(super) fn place(&mut self, ink_left: f64, ink_width: f64, border: f64, gap: f64) -> f64 {
        if let Some((right, old_border)) = self.previous {
            if border != 0. || old_border != 0. {
                self.shift = self.shift.max(right + gap - (ink_left - border));
            }
        }
        self.previous = Some((ink_left + ink_width + border + self.shift, border));
        self.shift
    }
    pub(super) fn shift(&self) -> f64 {
        self.shift
    }
}

/// # Safety
/// input and output are disjoint contiguous arrays of count records.
#[no_mangle]
pub unsafe extern "C" fn kara_glyph_cells(
    input: *const Cell,
    output: *mut Positioned,
    count: usize,
    x: f64,
    percent: u32,
    allow_biting: u32,
    gap: f64,
    reserved: f64,
    secondary: f64,
    rtl: u32,
) {
    if count == 0 {
        return;
    }
    let inputs = slice::from_raw_parts(input, count);
    let output = slice::from_raw_parts_mut(output, count);
    position(
        inputs,
        output,
        x,
        Spacing {
            percent,
            allow_biting: allow_biting != 0,
            gap,
            reserved,
            secondary,
            rtl: rtl != 0,
        },
    );
}

pub(crate) struct Spacing {
    pub percent: u32,
    pub allow_biting: bool,
    pub gap: f64,
    pub reserved: f64,
    pub secondary: f64,
    pub rtl: bool,
}
pub(crate) fn position(inputs: &[Cell], output: &mut [Positioned], mut x: f64, spacing: Spacing) {
    let Spacing {
        percent,
        allow_biting,
        gap,
        reserved,
        secondary,
        rtl,
    } = spacing;
    let mut clearance = Clearance::default();
    for (cell, placed) in inputs.iter().zip(output.iter_mut()) {
        let mut left = cell.left;
        let mut width = cell.width;
        let mut dx = 0.;
        let mut advance = 0.;
        if percent > 0 {
            let edge = (2. * cell.border).round_ties_even();
            advance = (cell.width - cell.spacing).round_ties_even().max(1.);
            left = x;
            if cell.ink == 0. {
                let em = cell.em.round_ties_even();
                width = if cell.kind == 0. {
                    (em * f64::from(percent) / 100.).floor()
                } else {
                    (em * f64::from(percent) * 25. / 1000.).floor() + edge
                };
                dx = x - cell.left;
            } else {
                let bearing = |n: f64| {
                    let v = if cell.kind == 2. {
                        n.trunc()
                    } else {
                        n.floor()
                    };
                    if allow_biting {
                        v
                    } else {
                        v.max(0.)
                    }
                };
                let l = bearing(cell.ink_left - cell.left);
                let r = bearing(advance - (cell.ink_left + cell.ink_width - cell.left));
                let ink = cell.ink_width.trunc();
                width = (ink * (advance + l + r) / advance).trunc().max(0.) + edge;
                dx = x + (ink * l / advance).trunc() + edge / 2. - cell.ink_left;
            }
            x += (width + cell.spacing).max(0.);
        }
        if gap >= 0. && cell.ink != 0. {
            let mut ink_left = cell.ink_left + dx;
            if rtl {
                ink_left = 2. * (left + width / 2.) - (ink_left + cell.ink_width);
            }
            let border = reserved.max(cell.border + secondary);
            clearance.place(ink_left, cell.ink_width, border, gap);
        }
        let shift = clearance.shift();
        *placed = Positioned {
            left: left + shift,
            width,
            delta: dx,
            clearance: shift,
            advance,
        };
    }
}
