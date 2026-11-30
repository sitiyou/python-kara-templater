//! Project the note clock once for the waiting ink, sung ink and glow front.
use super::{Clip, Key, KeyOrder, Result, Space};

#[derive(Clone, Copy)]
enum Edge {
    Approach(f64),
    Moving(f64),
    Release(f64),
    Switch { sung: bool },
}

impl Edge {
    fn span(self, waiting: bool, reverse: bool, padding: f64, feather: f64) -> (f64, f64) {
        let sign = if reverse { -1. } else { 1. };
        let edge = match self {
            Self::Approach(x) => x - sign * padding,
            Self::Moving(x) => x + sign * feather / 2.,
            Self::Release(x) => x + sign * padding,
            Self::Switch { sung } => {
                return if waiting != sung {
                    (-65536., 65536.)
                } else {
                    (0., 0.)
                }
            }
        };
        if waiting != reverse {
            (edge, 65536.)
        } else {
            (-65536., edge)
        }
    }
}

pub(crate) struct WipePath {
    knots: Vec<(f64, Edge)>,
    reverse: bool,
    vertical: bool,
    padding: f64,
    feather: f64,
}

impl WipePath {
    pub(crate) fn new(input: &[f64], flags: u32) -> Result<Self> {
        let &[time_origin, delay, body_left, body_width, drawing_left, drawing_right, glyph_left, scale, padding, feather, edge_duration, ref parts @ ..] =
            input
        else {
            return Err("invalid wipe geometry");
        };
        if input.iter().any(|v| !v.is_finite())
            || parts.is_empty()
            || parts.len() % 3 != 0
            || scale == 0.
        {
            return Err("invalid wipe geometry or timing");
        }
        let reverse = flags & 1 != 0;
        let start = parts[0] + delay - time_origin;
        let end = parts[parts.len() - 2] + delay - time_origin;
        let mut knots = Vec::with_capacity(parts.len() / 3 + 3);
        if start == end {
            knots.extend([
                (start, Edge::Switch { sung: false }),
                (end, Edge::Switch { sung: true }),
            ]);
        } else {
            if body_width == 0. {
                return Err("zero width in a timed lyric wipe");
            }
            let left = (drawing_left - glyph_left) / scale;
            let right = (drawing_right - glyph_left) / scale;
            let (origin, finish) = if reverse {
                (right, left)
            } else {
                (left, right)
            };
            knots.push((start, Edge::Moving(origin)));
            let mut prev = parts[0];
            for p in parts.chunks_exact(3) {
                let (lo, hi, destination) = (p[0], p[1], p[2]);
                if lo > prev {
                    knots.push((lo + delay - time_origin, knots.last().unwrap().1));
                }
                let edge = left + (right - left) * (destination - body_left) / body_width;
                let t = hi + delay - time_origin;
                let key = (t, Edge::Moving(edge));
                if knots.len() >= 2 && knots[knots.len() - 2].0 == t {
                    *knots.last_mut().unwrap() = key;
                } else {
                    knots.push(key);
                }
                prev = hi;
            }
            let approach = (-time_origin).max(start - edge_duration);
            if approach < start {
                knots.insert(0, (approach, Edge::Approach(origin)));
            }
            knots.push((end + edge_duration, Edge::Release(finish)));
        }
        Ok(Self {
            knots,
            reverse,
            vertical: flags & 4 != 0,
            padding,
            feather,
        })
    }

    fn keys(&self, waiting: bool, padding: f64, feather: f64) -> impl Iterator<Item = Key> + '_ {
        self.knots.iter().map(move |&(t, knot)| {
            let (lo, hi) = knot.span(waiting, self.reverse, padding, feather);
            (
                t,
                if self.vertical {
                    [-65536., lo, 65536., hi]
                } else {
                    [lo, -65536., hi, 65536.]
                },
            )
        })
    }

    pub(crate) fn records(&self, waiting: bool) -> Vec<[f64; 5]> {
        self.keys(waiting, self.padding, self.feather)
            .map(|(t, [l, top, r, b])| [t, l, top, r, b])
            .collect()
    }

    pub(crate) fn clip(&self, waiting: bool, projection: Option<[f64; 2]>) -> Clip {
        Clip {
            bounds: [0., 0., 1., 1.],
            space: Space::Local,
            keys: self.keys(waiting, self.padding, self.feather).collect(),
            projection,
        }
    }

    fn front(&self, padding: f64, feather: f64) -> Result<Vec<[f64; 2]>> {
        let edge = usize::from(self.vertical) + 2 * usize::from(self.reverse);
        let mut order = KeyOrder::default();
        self.keys(true, padding, feather)
            .map(|(t, rect)| {
                if order.check(t, rect) != 0 {
                    return Err("invalid rectangle keyframes");
                }
                Ok([
                    t,
                    if self.reverse {
                        -rect[edge]
                    } else {
                        rect[edge]
                    },
                ])
            })
            .collect()
    }

    pub(crate) fn paint_front(input: &[f64], flags: u32) -> Result<Vec<[f64; 2]>> {
        let path = Self::new(input, flags)?;
        path.front(path.padding, path.feather)
    }

    fn write(
        &self,
        out: &mut Vec<u8>,
        waiting: bool,
        validate: bool,
    ) -> std::result::Result<(), usize> {
        let mut order = KeyOrder::default();
        for (t, bounds) in self.keys(waiting, self.padding, self.feather) {
            if validate {
                let status = order.check(t, bounds);
                if status != 0 {
                    return Err(status as usize);
                }
            }
            out.extend(t.to_le_bytes());
            out.extend(bounds.into_iter().flat_map(f64::to_le_bytes));
        }
        Ok(())
    }
}

fn bytes(result: std::result::Result<Vec<u8>, usize>, out: &mut usize) -> *mut u8 {
    match result {
        Ok(data) => {
            *out = data.len();
            Box::into_raw(data.into_boxed_slice()).cast()
        }
        Err(status) => {
            *out = status;
            std::ptr::null_mut()
        }
    }
}

/// # Safety
/// ptr spans count aligned doubles. Free the returned rectangle records with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_lyric_wipe(
    ptr: *const f64,
    count: usize,
    flags: u32,
    out: &mut usize,
) -> *mut u8 {
    bytes(
        WipePath::new(std::slice::from_raw_parts(ptr, count), flags)
            .map_err(|_| 0usize)
            .and_then(|path| {
                let mut data = Vec::with_capacity(40 * path.knots.len());
                path.write(&mut data, flags & 2 != 0, false)?;
                Ok(data)
            }),
        out,
    )
}

/// # Safety
/// ptr spans count aligned doubles. Free the waiting and sung rectangle tables
/// and optional signed halo-front table (all sharing the same key count) with kara_free_bytes.
/// On failure, out receives a rectangle validation status or zero for invalid wipe geometry.
#[no_mangle]
pub unsafe extern "C" fn kara_lyric_wipe_layers(
    ptr: *const f64,
    count: usize,
    flags: u32,
    halo_padding: f64,
    out: &mut usize,
) -> *mut u8 {
    bytes(
        WipePath::new(std::slice::from_raw_parts(ptr, count), flags)
            .map_err(|_| 0usize)
            .and_then(|path| {
                let halo = flags & 8 != 0;
                let mut data = Vec::with_capacity((if halo { 96 } else { 80 }) * path.knots.len());
                path.write(&mut data, true, true)?;
                path.write(&mut data, false, true)?;
                if halo {
                    if !halo_padding.is_finite() {
                        return Err(0);
                    }
                    let front = path.front(halo_padding, 0.).map_err(|_| 0usize)?;
                    data.extend(front.into_iter().flatten().flat_map(f64::to_le_bytes));
                }
                Ok(data)
            }),
        out,
    )
}
