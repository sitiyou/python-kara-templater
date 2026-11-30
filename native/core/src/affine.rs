//! Scene transform composition, pivot corrections and glyph motion sampling.
pub(crate) mod glyph;

#[derive(Clone, Copy)]
pub(super) struct Pose {
    pub(super) a: f64,
    pub(super) b: f64,
    pub(super) c: f64,
    pub(super) d: f64,
    pub(super) x: f64,
    pub(super) y: f64,
}

impl From<[f64; 6]> for Pose {
    fn from([a, b, c, d, x, y]: [f64; 6]) -> Self {
        Self { a, b, c, d, x, y }
    }
}
impl Pose {
    pub(super) fn values(self) -> [f64; 6] {
        [self.a, self.b, self.c, self.d, self.x, self.y]
    }
    pub(super) fn point(self, x: f64, y: f64) -> (f64, f64) {
        (
            self.a * x + self.c * y + self.x,
            self.b * x + self.d * y + self.y,
        )
    }
    pub(super) fn compose(self, m: Pose) -> Self {
        let (x, y) = self.point(m.x, m.y);
        Self {
            a: self.a * m.a + self.c * m.b,
            b: self.b * m.a + self.d * m.b,
            c: self.a * m.c + self.c * m.d,
            d: self.b * m.c + self.d * m.d,
            x,
            y,
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct State {
    x: f64,
    y: f64,
    sx: f64,
    sy: f64,
    kx: f64,
    ky: f64,
    angle: f64,
    alpha: f64,
}
impl State {
    pub(super) fn from([x, y, sx, sy, kx, ky, angle, alpha]: [f64; 8]) -> Self {
        Self {
            x,
            y,
            sx,
            sy,
            kx,
            ky,
            angle,
            alpha,
        }
    }
    pub(crate) fn values(self) -> [f64; 8] {
        [
            self.x, self.y, self.sx, self.sy, self.kx, self.ky, self.angle, self.alpha,
        ]
    }
    pub(super) fn matrix(self) -> Pose {
        let theta = self.angle.to_radians();
        let (c, s) = (theta.cos(), theta.sin());
        Pose {
            a: c * self.sx - s * self.ky * self.sy,
            b: s * self.sx + c * self.ky * self.sy,
            c: c * self.kx * self.sx - s * self.sy,
            d: s * self.kx * self.sx + c * self.sy,
            x: self.x,
            y: self.y,
        }
    }
    fn singular(self) -> bool {
        self.sx == 0. || self.sy == 0. || self.kx * self.ky == 1.
    }
    fn compose(self, mut child: Self) -> Self {
        if self.sx == 1. && self.sy == 1. && self.kx == 0. && self.ky == 0. && self.angle == 0. {
            child.x += self.x;
            child.y += self.y;
            child.alpha *= self.alpha;
            return child;
        }
        let parent = self.matrix();
        let (x, y) = parent.point(child.x, child.y);
        let alpha = child.alpha * self.alpha;
        if self.kx == 0.
            && self.ky == 0.
            && child.kx == 0.
            && child.ky == 0.
            && (self.sx == self.sy || child.angle == 0.)
        {
            return Self {
                x,
                y,
                sx: child.sx * self.sx,
                sy: child.sy * self.sy,
                angle: child.angle + self.angle,
                alpha,
                ..child
            };
        }
        Self::decompose(
            parent.compose(child.matrix()),
            alpha,
            self.singular() || child.singular(),
        )
    }

    pub(super) fn decompose(m: Pose, alpha: f64, singular: bool) -> Self {
        let (x, y) = (m.x, m.y);
        let sx = m.a.hypot(m.b);
        if sx == 0. {
            let sy = m.c.hypot(m.d);
            let angle = if sy == 0. {
                0.
            } else {
                (-m.c).atan2(m.d).to_degrees()
            };
            return Self {
                x,
                y,
                sx,
                sy,
                kx: 0.,
                ky: 0.,
                angle,
                alpha,
            };
        }
        let (u, v) = (m.a / sx, m.b / sx);
        Self {
            x,
            y,
            sx,
            sy: if singular { 0. } else { u * m.d - v * m.c },
            angle: m.b.atan2(m.a).to_degrees(),
            kx: (u * m.c + v * m.d) / sx,
            ky: 0.,
            alpha,
        }
    }

    pub(crate) fn local(self, [dx, dy, sx, sy, angle, alpha, px, py]: [f64; 8]) -> Self {
        let mut next = Self {
            sx: self.sx * sx,
            sy: self.sy * sy,
            angle: self.angle + angle,
            alpha: self.alpha * alpha,
            ..self
        };
        let (a, b) = self.matrix().point(px, py);
        let (c, d) = next.matrix().point(px, py);
        next.x = self.x + (a - c) + dx;
        next.y = self.y + (b - d) + dy;
        next
    }

    pub(super) fn sample(self, op: u32, args: [f64; 8]) -> Self {
        match op {
            0 => self.compose(Self::from(args)),
            1 => self.local(args),
            2 => {
                let [dx, dy, sx, sy, angle, alpha, px, py] = args;
                let mut parent = Self {
                    x: 0.,
                    y: 0.,
                    sx,
                    sy,
                    angle,
                    alpha,
                    kx: 0.,
                    ky: 0.,
                };
                let (x, y) = parent.matrix().point(px, py);
                parent.x = px - x + dx;
                parent.y = py - y + dy;
                parent.compose(self)
            }
            3 => {
                let [p, px, py, cx, cy, ..] = args;
                glyph::sample("tilt_pop", self, p, &[cx, cy, px, py]).unwrap()
            }
            _ => {
                let [p, x, y, enter, ..] = args;
                glyph::sample(
                    if op == 4 { "spin_flip" } else { "char_drip" },
                    self,
                    p,
                    &[x, y, enter],
                )
                .unwrap()
            }
        }
    }
}

/// # Safety
/// Input and output identify disjoint arrays of count records of 16 and
/// 8 native doubles respectively. Input bytes need not be aligned.
#[no_mangle]
pub unsafe extern "C" fn kara_affine_samples(
    op: u32,
    input: *const u8,
    out: *mut [f64; 8],
    count: usize,
) -> i32 {
    if op > 5 {
        return -1;
    }
    for i in 0..count {
        let fields = input.cast::<[f64; 16]>().add(i).read_unaligned();
        let base = State::from(fields[..8].try_into().unwrap());
        let result = base.sample(op, fields[8..].try_into().unwrap()).values();
        if !result.iter().all(|v| v.is_finite()) {
            return -1;
        }
        *out.add(i) = result;
    }
    0
}

// Enclose the full animated glyph basis before per-plane tile projection.
// The host supplies its selected base matrix so custom VisualState bases can
// share the same coverage pass.
fn envelope(op: u32, input: &[f64]) -> Option<Vec<Pose>> {
    if input.len() < 8 + 18 + 3 || input.iter().any(|v| !v.is_finite()) {
        return None;
    }
    let state = State::from(input[..8].try_into().ok()?);
    let pose = |i: usize| Pose {
        a: input[i],
        b: input[i + 1],
        c: input[i + 2],
        d: input[i + 3],
        x: input[i + 4],
        y: input[i + 5],
    };
    let (base, outer, inner) = (
        if op & 256 != 0 {
            state.matrix()
        } else {
            pose(8)
        },
        pose(14),
        pose(20),
    );
    let (px, py) = (input[26], input[27]);
    let (x, y) = base.point(px, py);
    let pivot = |basis: Pose, dx: f64| {
        let (a, b) = basis.point(px, py);
        Pose {
            x: x - a + dx,
            y: y - b,
            ..basis
        }
    };
    let mut poses = Vec::new();
    let linear = Pose {
        x: 0.,
        y: 0.,
        ..base
    };
    match (op & !256, &input[28..]) {
        (0, [stretch, offsets @ ..]) if !offsets.is_empty() => {
            for scale in [1., *stretch] {
                let basis = State {
                    x: 0.,
                    y: 0.,
                    sx: state.sx * scale,
                    ..state
                }
                .matrix();
                for &dx in offsets {
                    poses.push(pivot(basis, dx));
                }
            }
        }
        (op @ (3 | 4), [peak]) => {
            let minimum = if op == 4 { 0. } else { 1. };
            for factor in [minimum, *peak] {
                let basis = Pose {
                    a: linear.a * factor,
                    b: linear.b * factor,
                    c: linear.c * factor,
                    d: linear.d * factor,
                    ..linear
                };
                poses.push(pivot(basis, 0.));
            }
        }
        (5, [enter]) => {
            // The glyph shader caps its shear at 89 degrees and applies it about the cell edge.
            for slope in [
                0.,
                89f64.to_radians().tan() * if *enter > 0. { 1. } else { -1. },
            ] {
                let basis = State {
                    x: 0.,
                    y: 0.,
                    ky: state.ky + slope,
                    ..state
                }
                .matrix();
                poses.push(pivot(basis, 0.));
            }
        }
        (1, [enter]) => {
            // v*cot(v*pi/2) <= 2/pi. Extreme scales and shears enclose
            // the combined linear basis even at the flip's singular endpoint.
            let limit = if *enter != 0. { -2. } else { 2. } / std::f64::consts::PI;
            let angle = state.angle.to_radians();
            for scale in [0., 1.] {
                for skew in [0., limit] {
                    poses.push(pivot(
                        Pose {
                            a: base.a * scale - angle.sin() * state.sy * skew,
                            b: base.b * scale + angle.cos() * state.sy * skew,
                            c: base.c * scale,
                            d: base.d * scale,
                            x: 0.,
                            y: 0.,
                        },
                        0.,
                    ));
                }
            }
        }
        (2, [cx, cy]) => {
            let (ax, ay) = linear.point(cx - px, cy - py);
            poses.push(Pose {
                a: 0.,
                b: 0.,
                c: 0.,
                d: 0.,
                x,
                y,
            });
            // Growth is in [0,1.3], with an added angle in [-19,4] degrees.
            for c in [19f64.to_radians().cos(), 1.] {
                for s in [(-19f64).to_radians().sin(), 4f64.to_radians().sin()] {
                    let basis = Pose {
                        a: 1.3 * c,
                        b: 1.3 * s,
                        c: -1.3 * s,
                        d: 1.3 * c,
                        x: 0.,
                        y: 0.,
                    }
                    .compose(linear);
                    let (a, b) = basis.point(*cx, *cy);
                    poses.push(Pose {
                        x: x + 1.3 * ax - a,
                        y: y + 1.3 * ay - b,
                        ..basis
                    });
                }
            }
        }
        _ => return None,
    }
    Some(
        poses
            .into_iter()
            .map(|p| outer.compose(p).compose(inner))
            .collect(),
    )
}

/// # Safety
/// ptr provides len aligned doubles. The result is a packed bounded-pose
/// record for kara_plane_coverage, freed with kara_free_bytes and *out.
#[no_mangle]
pub unsafe extern "C" fn kara_glyph_envelope(
    op: u32,
    ptr: *const f64,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let Some(bytes) = envelope_bytes(op, std::slice::from_raw_parts(ptr, len)) else {
        *out = 0;
        return std::ptr::null_mut();
    };
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

pub(super) fn envelope_bytes(op: u32, input: &[f64]) -> Option<Vec<u8>> {
    let poses = envelope(op, input)?;
    let mut bytes = 1u32.to_le_bytes().to_vec();
    bytes.extend((poses.len() as u32).to_le_bytes());
    for p in poses {
        for v in [p.a, p.b, p.c, p.d, p.x, p.y] {
            if !v.is_finite() {
                return None;
            }
            bytes.extend(v.to_le_bytes());
        }
    }
    bytes.extend(1f64.to_le_bytes());
    Some(bytes)
}
