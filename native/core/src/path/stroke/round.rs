//! Closed, round stroke borders on FreeType's 26.6 grid.
//! Adapted from FreeType ftstroke.c under the FreeType Project License.
//! Copyright (C) 2002-2026 David Turner, Robert Wilhelm, and Werner Lemberg.
use super::StrokeOutline;
use fontdone::ffi::{
    FT_Angle as Angle, FT_Angle_Diff as diff, FT_Atan2, FT_Cos, FT_DivFix, FT_Fixed as Fixed,
    FT_MulDiv, FT_MulFix, FT_Tan, FT_Vector, FT_Vector_From_Polar, FT_Vector_Length,
    FT_Vector_Unit,
};
use fontdone::outline::OutlinePoint;
use std::ops::{Add, Sub};

const PI: Angle = 180 << 16;
const QUARTER: Angle = PI / 2;
const CURVE_LIMIT: Angle = PI / 8;

#[derive(Clone, Copy, PartialEq)]
pub(super) struct Grid(pub i64, pub i64);

impl Add for Grid {
    type Output = Self;
    fn add(self, rhs: Self) -> Self {
        Self(self.0 + rhs.0, self.1 + rhs.1)
    }
}
impl Sub for Grid {
    type Output = Self;
    fn sub(self, rhs: Self) -> Self {
        Self(self.0 - rhs.0, self.1 - rhs.1)
    }
}
impl Grid {
    fn small(self) -> bool {
        self.0.abs() < 2 && self.1.abs() < 2
    }
    fn shift(self, bits: u32) -> Self {
        Self(self.0 >> bits, self.1 >> bits)
    }
    fn direction(self) -> Angle {
        FT_Atan2(self.0 as Fixed, self.1 as Fixed)
    }
    #[allow(clippy::unnecessary_cast)] // FT_Pos follows C long on each target.
    fn polar(length: Fixed, angle: Angle) -> Self {
        let mut v = FT_Vector::default();
        FT_Vector_From_Polar(Some(&mut v), length, angle);
        Self(v.x as i64, v.y as i64)
    }
    fn tangent(self, coef: Fixed) -> Self {
        Self(
            FT_MulFix(-self.1 as Fixed, coef) as i64,
            FT_MulFix(self.0 as Fixed, coef) as i64,
        )
    }
}

#[derive(Default)]
struct Border {
    points: Vec<(Grid, u8)>,
    movable: bool,
}
impl Border {
    fn line(&mut self, end: Grid, movable: bool) {
        if let Some((last, _)) = self.points.last_mut() {
            if self.movable {
                *last = end;
                self.movable = movable;
                return;
            }
            if (*last - end).small() {
                return;
            }
        }
        self.points.push((end, 1));
        self.movable = movable;
    }
    fn cubic(&mut self, a: Grid, b: Grid, end: Grid) {
        self.points.extend([(a, 2), (b, 2), (end, 1)]);
        self.movable = false;
    }
    fn arc(&mut self, center: Grid, radius: Fixed, start: Angle, turn: Angle) {
        let arcs = if turn.abs() > QUARTER { 2 } else { 1 };
        let coef = FT_Tan(turn / (4 * arcs));
        let coef = coef + coef / 3;
        let delta = Grid::polar(radius, start);
        let mut a = center + delta + delta.tangent(coef);
        for i in 1..=arcs {
            let delta = Grid::polar(radius, start + i * turn / arcs);
            let end = center + delta;
            let tangent = delta.tangent(coef);
            self.cubic(a, end - tangent, end);
            a = end + tangent;
        }
    }
    fn finish(mut self, reverse: bool, outline: &mut StrokeOutline) -> super::Result<()> {
        if self.points.len() < 2 {
            return Ok(());
        }
        self.points[0] = self.points.pop().unwrap();
        if reverse {
            self.points[1..].reverse();
        }
        let count = u16::try_from(outline.points.len() + self.points.len())
            .map_err(|_| "stroke exceeds FreeType outline limits")?;
        outline.ends.push(count - 1);
        for (p, tag) in self.points {
            outline.points.push(OutlinePoint {
                x: p.0.try_into().map_err(|_| "invalid stroke coordinate")?,
                y: p.1.try_into().map_err(|_| "invalid stroke coordinate")?,
                on_curve: tag == 1,
            });
            outline.tags.push(tag);
        }
        Ok(())
    }
}

fn angles([a, b, c, d]: [Grid; 4], previous: Angle) -> [Angle; 3] {
    let directions = [b - a, c - b, d - c].map(|v| (!v.small()).then(|| v.direction()));
    match directions {
        [Some(x), Some(y), Some(z)] => [x, y, z],
        [Some(x), None, Some(z)] => [x, x + diff(x, z) / 2, z],
        [Some(x), Some(y), None] => [x, y, y],
        [None, Some(y), Some(z)] => [y, y, z],
        [Some(x), None, None] | [None, Some(x), None] | [None, None, Some(x)] => [x; 3],
        [None, None, None] => [previous; 3],
    }
}

pub(super) fn split([a, b, c, d]: [Grid; 4]) -> [[Grid; 4]; 2] {
    let (ab, bc, cd) = (a + b, b + c, c + d);
    let (abc, bcd) = (ab + bc, bc + cd);
    let middle = (abc + bcd).shift(3);
    [
        [a, ab.shift(1), abc.shift(2), middle],
        [middle, bcd.shift(2), cd.shift(1), d],
    ]
}

pub(super) struct Round {
    radius: Fixed,
    start: Grid,
    center: Grid,
    initial: Option<(Angle, Fixed)>,
    angle: Angle,
    length: Fixed,
    borders: [Border; 2],
}
impl Round {
    pub(super) fn new(start: Grid, radius: Fixed) -> Self {
        Self {
            start,
            center: start,
            radius,
            initial: None,
            angle: 0,
            length: 0,
            borders: Default::default(),
        }
    }
    fn join(&mut self, angle: Angle, length: Fixed) {
        if self.initial.is_none() {
            self.initial = Some((angle, length));
            let delta = Grid::polar(self.radius, angle + QUARTER);
            self.borders[0].line(self.center + delta, false);
            self.borders[1].line(self.center - delta, false);
            return;
        }
        let turn = diff(self.angle, angle);
        if turn == 0 {
            return;
        }
        let inside = usize::from(turn < 0);
        let rotate = if inside == 0 { QUARTER } else { -QUARTER };
        let theta = turn / 2;
        let border = &mut self.borders[inside];
        let mut intersection = None;
        if border.movable && length != 0 && theta.abs() <= 0x59c000 {
            let mut sigma = FT_Vector::default();
            FT_Vector_Unit(Some(&mut sigma), theta);
            let min = FT_MulDiv(self.radius, sigma.y, sigma.x).abs();
            if min > 0 && self.length >= min && length >= min {
                intersection = Some(Grid::polar(
                    FT_DivFix(self.radius, sigma.x),
                    self.angle + theta + rotate,
                ));
            }
        }
        let delta = intersection.unwrap_or_else(|| {
            border.movable = false;
            Grid::polar(self.radius, angle + rotate)
        });
        border.line(self.center + delta, false);
        self.borders[1 - inside].arc(
            self.center,
            self.radius,
            self.angle - rotate,
            if turn == PI { 2 * rotate } else { turn },
        );
    }
    pub(super) fn line(&mut self, end: Grid) {
        let d = end - self.center;
        if d == Grid(0, 0) {
            return;
        }
        let length = FT_Vector_Length(Some(&FT_Vector {
            x: d.0 as Fixed,
            y: d.1 as Fixed,
        }));
        let angle = d.direction();
        let delta = Grid::polar(self.radius, angle + QUARTER);
        self.join(angle, length);
        self.borders[0].line(end + delta, true);
        self.borders[1].line(end - delta, true);
        self.angle = angle;
        self.center = end;
        self.length = length;
    }
    pub(super) fn cubic(&mut self, a: Grid, b: Grid, end: Grid) {
        if (self.center - a).small() && (a - b).small() && (b - end).small() {
            self.center = end;
            return;
        }
        let mut first = true;
        let mut stack = vec![[self.center, a, b, end]];
        while let Some(curve) = stack.pop() {
            // FreeType's 37-point subdivision stack has room for eleven pending halves.
            let [incoming, middle, outgoing] = if stack.len() < 11 {
                let directions = angles(curve, self.angle);
                let [x, y, z] = directions;
                if diff(x, y).abs() >= CURVE_LIMIT || diff(y, z).abs() >= CURVE_LIMIT {
                    if self.initial.is_none() {
                        self.angle = x;
                    }
                    let [left, right] = split(curve);
                    stack.extend([right, left]);
                    continue;
                }
                directions
            } else {
                [self.angle; 3]
            };
            if first {
                self.join(incoming, 0);
                first = false;
            } else if diff(self.angle, incoming).abs() > CURVE_LIMIT / 4 {
                self.center = curve[0];
                self.join(incoming, 0);
            }
            let theta1 = diff(incoming, middle) / 2;
            let theta2 = diff(middle, outgoing) / 2;
            let len1 = FT_DivFix(self.radius, FT_Cos(theta1));
            let len2 = FT_DivFix(self.radius, FT_Cos(theta2));
            for (border, rotate) in self.borders.iter_mut().zip([QUARTER, -QUARTER]) {
                border.cubic(
                    curve[1] + Grid::polar(len1, incoming + theta1 + rotate),
                    curve[2] + Grid::polar(len2, middle + theta2 + rotate),
                    curve[3] + Grid::polar(self.radius, outgoing + rotate),
                );
            }
            self.angle = outgoing;
        }
        self.center = end;
        self.length = 0;
    }
    pub(super) fn finish(mut self, outline: &mut StrokeOutline) -> super::Result<()> {
        if let Some((angle, length)) = self.initial {
            if !(self.center - self.start).small() {
                self.line(self.start);
            }
            self.join(angle, length);
            let [outer, inner] = self.borders;
            outer.finish(false, outline)?;
            inner.finish(true, outline)?;
        }
        Ok(())
    }
}
