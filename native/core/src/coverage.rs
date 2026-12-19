//! Project local mask rectangles onto the tile grid over a motion span.
use super::hook_index::Reader;
type Result<T> = std::result::Result<T, &'static str>;

fn real(data: &mut Reader) -> Result<f64> {
    let n = f64::from_le_bytes(data.take(8)?.try_into().unwrap());
    n.is_finite().then_some(n).ok_or("nonfinite mask geometry")
}

use super::affine::Pose;

impl Pose {
    fn read(r: &mut Reader) -> Result<Self> {
        Ok(Self {
            a: real(r)?,
            b: real(r)?,
            c: real(r)?,
            d: real(r)?,
            x: real(r)?,
            y: real(r)?,
        })
    }
    fn bounds(self, r: Rect) -> Rect {
        let (ax, bx) = if self.a >= 0. { (r.l, r.r) } else { (r.r, r.l) };
        let (ay, by) = if self.c >= 0. { (r.t, r.b) } else { (r.b, r.t) };
        let (cx, dx) = if self.b >= 0. { (r.l, r.r) } else { (r.r, r.l) };
        let (cy, dy) = if self.d >= 0. { (r.t, r.b) } else { (r.b, r.t) };
        Rect {
            l: self.a * ax + self.c * ay + self.x,
            r: self.a * bx + self.c * by + self.x,
            t: self.b * cx + self.d * cy + self.y,
            b: self.b * dx + self.d * dy + self.y,
        }
    }
}

#[derive(Clone, Copy)]
struct Rect {
    l: f64,
    t: f64,
    r: f64,
    b: f64,
}
impl Rect {
    fn union(self, rhs: Self) -> Self {
        Self {
            l: self.l.min(rhs.l),
            t: self.t.min(rhs.t),
            r: self.r.max(rhs.r),
            b: self.b.max(rhs.b),
        }
    }
    fn expand(self, dx: f64, dy: f64) -> Self {
        Self {
            l: self.l - dx,
            t: self.t - dy,
            r: self.r + dx,
            b: self.b + dy,
        }
    }
}

enum Motion {
    Unbounded,
    Keyframes {
        outer: Box<Motion>,
        layers: Vec<KeyframeBounds>,
    },
    Translated {
        inner: Box<Motion>,
        offsets: [f64; 4],
    },
    Poses(Vec<Pose>, f64),
    Particle {
        shape: Pose,
        base: Pose,
        centers: Rect,
        scale: f64,
        x_radius: f64,
        y_radius: f64,
    },
}

pub(super) enum KeyframeBounds {
    Fixed(Pose),
    Shift { pose: Pose, travel: [f64; 2] },
    Moving { centers: [f64; 4], scale: f64 },
}

impl KeyframeBounds {
    pub(super) fn from_range(lo: [f64; 8], hi: [f64; 8]) -> Self {
        // Pure translation keeps the exact transformed rectangle, even if
        // the layer origin is far from the glyph or the parent also moves.
        if lo[2..7] == hi[2..7] {
            let pose = super::affine::State::from(lo).matrix();
            if lo[..2] == hi[..2] {
                return Self::Fixed(pose);
            }
            return Self::Shift { pose, travel: [hi[0] - lo[0], hi[1] - lo[1]] };
        }
        // basisOf = rotation * diag(sx, sy) * (I + off_diagonal_skew).
        // Rotation preserves length. Bound the other two operator norms
        // independently because scale and skew may peak at different times.
        let magnitude = |i: usize| lo[i].abs().max(hi[i].abs());
        let scale = magnitude(2).max(magnitude(3));
        let shear = magnitude(4).max(magnitude(5));
        Self::Moving {
            centers: [lo[0], lo[1], hi[0], hi[1]],
            scale: scale * (1. + shear),
        }
    }

    fn apply(&self, rect: Rect) -> Rect {
        match *self {
            Self::Fixed(pose) => pose.bounds(rect),
            Self::Shift { pose, travel: [dx, dy] } => {
                let bounds = pose.bounds(rect);
                Rect { r: bounds.r + dx, b: bounds.b + dy, ..bounds }
            }
            Self::Moving { centers: [l, t, r, b], scale } => {
                let x = rect.l.abs().max(rect.r.abs());
                let y = rect.t.abs().max(rect.b.abs());
                let radius = scale * x.hypot(y);
                Rect { l, t, r, b }.expand(radius, radius)
            }
        }
    }
}
pub(crate) fn particle(
    outer: [f64; 6],
    base: [f64; 6],
    inner: [f64; 6],
    bounds: [[f64; 2]; 2],
    peak: f64,
) -> Vec<u8> {
    let mut bytes = 2u32.to_le_bytes().to_vec();
    for v in outer
        .into_iter()
        .chain(base)
        .chain(inner)
        .chain([peak])
        .chain(bounds.into_iter().flatten())
    {
        bytes.extend(v.to_le_bytes());
    }
    bytes
}

pub(super) fn keyframes(outer: &[u8], layers: &[KeyframeBounds]) -> Vec<u8> {
    let mut bytes = 3u32.to_le_bytes().to_vec();
    bytes.extend((layers.len() as u32).to_le_bytes());
    for layer in layers {
        match layer {
            KeyframeBounds::Fixed(pose) => {
                bytes.extend(0u32.to_le_bytes());
                for v in pose.values() {
                    bytes.extend(v.to_le_bytes());
                }
            }
            KeyframeBounds::Shift { pose, travel } => {
                bytes.extend(2u32.to_le_bytes());
                for v in pose.values().iter().chain(travel) {
                    bytes.extend(v.to_le_bytes());
                }
            }
            KeyframeBounds::Moving { centers, scale } => {
                bytes.extend(1u32.to_le_bytes());
                for v in centers.iter().chain([scale]) {
                    bytes.extend(v.to_le_bytes());
                }
            }
        }
    }
    bytes.extend(outer);
    bytes
}

pub(super) fn translated(inner: &[u8], offsets: [f64; 4]) -> Vec<u8> {
    let mut bytes = 4u32.to_le_bytes().to_vec();
    for v in offsets {
        bytes.extend(v.to_le_bytes());
    }
    bytes.extend(inner);
    bytes
}

impl Motion {
    fn read(r: &mut Reader) -> Result<Self> {
        Ok(match r.u32()? {
            0 => Self::Unbounded,
            1 => {
                let n = r.u32()? as usize;
                if n == 0 || n > r.0.len() / 48 {
                    return Err("invalid pose count");
                }
                let poses = (0..n).map(|_| Pose::read(r)).collect::<Result<_>>()?;
                Self::Poses(poses, real(r)?)
            }
            2 => {
                let outer = Pose::read(r)?;
                let base = Pose::read(r)?;
                let shape = base.compose(Pose::read(r)?);
                let scale = real(r)?;
                let [x0, y0, x1, y1] = [real(r)?, real(r)?, real(r)?, real(r)?];
                let centers = outer.bounds(Rect {
                    l: base.x + x0.min(x1),
                    t: base.y + y0.min(y1),
                    r: base.x + x0.max(x1),
                    b: base.y + y0.max(y1),
                });
                Self::Particle {
                    shape,
                    base,
                    centers,
                    scale,
                    x_radius: outer.a.hypot(outer.c),
                    y_radius: outer.b.hypot(outer.d),
                }
            }
            3 => {
                let count = r.u32()? as usize;
                if count == 0 || count > r.0.len() / 44 {
                    return Err("invalid keyframe bounds count");
                }
                let layers = (0..count)
                    .map(|_| match r.u32()? {
                        0 => Ok(KeyframeBounds::Fixed(Pose::read(r)?)),
                        2 => Ok(KeyframeBounds::Shift {
                            pose: Pose::read(r)?,
                            travel: [real(r)?, real(r)?],
                        }),
                        1 => Ok(KeyframeBounds::Moving {
                            centers: [real(r)?, real(r)?, real(r)?, real(r)?],
                            scale: real(r)?,
                        }),
                        _ => Err("invalid keyframe bounds"),
                    })
                    .collect::<Result<_>>()?;
                Self::Keyframes {
                    layers,
                    outer: Box::new(Self::read(r)?),
                }
            }
            4 => Self::Translated {
                offsets: [real(r)?, real(r)?, real(r)?, real(r)?],
                inner: Box::new(Self::read(r)?),
            },
            _ => return Err("invalid mask motion"),
        })
    }
    fn bounds(&self, rect: Rect, padding: f64) -> Option<Rect> {
        match self {
            Self::Unbounded => None,
            Self::Keyframes { outer, layers } => {
                let local = layers.iter().fold(rect, |rect, layer| layer.apply(rect));
                outer.bounds(local, padding + 1.)
            }
            Self::Translated {
                inner,
                offsets: [l, t, r, b],
            } => inner.bounds(rect, padding + 1.).map(|rect| Rect {
                l: rect.l + l,
                t: rect.t + t,
                r: rect.r + r,
                b: rect.b + b,
            }),
            Self::Poses(poses, extra) => {
                let union = poses.iter().map(|m| m.bounds(rect)).reduce(Rect::union)?;
                Some(union.expand(padding + extra, padding + extra))
            }
            Self::Particle {
                shape,
                base,
                centers,
                scale,
                x_radius,
                y_radius,
            } => {
                // Rotation and uniform scale keep the mask inside its corner radius.
                let mut radius = 0f64;
                for x in [rect.l, rect.r] {
                    for y in [rect.t, rect.b] {
                        let (px, py) = shape.point(x, y);
                        radius = radius.max((px - base.x).hypot(py - base.y));
                    }
                }
                radius *= scale;
                Some(
                    centers
                        .expand(radius * x_radius, radius * y_radius)
                        .expand(padding + 1., padding + 1.),
                )
            }
        }
    }
}


pub(super) fn rectangles_into(input: &[u8], out: &mut Vec<u8>) -> Result<()> {
    let mut stream = Reader(input);
    let cols = stream.u32()?;
    let rows = stream.u32()?;
    let size = stream.u32()?;
    if size == 0 {
        return Err("invalid tile size");
    }
    let motion = Motion::read(&mut stream)?;
    out.clear();
    out.extend_from_slice(&input[..8]);
    while !stream.0.is_empty() {
        let variant = stream.u32()?;
        let (x, y, w, h, pad) = (
            real(&mut stream)?,
            real(&mut stream)?,
            real(&mut stream)?,
            real(&mut stream)?,
            real(&mut stream)?,
        );
        let rect = Rect {
            l: x,
            t: y,
            r: x + w,
            b: y + h,
        };
        let tiles = if let Some(r) = motion.bounds(rect, pad) {
            if ![r.l, r.t, r.r, r.b].iter().all(|v| v.is_finite()) {
                return Err("nonfinite mask bounds");
            }
            [
                (r.l / size as f64).floor() as u32,
                (r.t / size as f64).floor() as u32,
                (r.r / size as f64).ceil() as u32,
                (r.b / size as f64).ceil() as u32,
            ]
        } else {
            [0, 0, cols, rows]
        };
        for n in [
            variant,
            tiles[0].min(cols),
            tiles[1].min(rows),
            tiles[2].min(cols),
            tiles[3].min(rows),
        ] {
            out.extend(n.to_le_bytes());
        }
    }
    Ok(())
}

