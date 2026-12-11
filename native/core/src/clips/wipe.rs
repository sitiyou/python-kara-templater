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
                };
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
        let &[
            time_origin,
            delay,
            body_left,
            body_width,
            drawing_left,
            drawing_right,
            glyph_left,
            scale,
            padding,
            feather,
            edge_duration,
            ref parts @ ..,
        ] = input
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

    fn movement(&self) -> impl Iterator<Item = [f64; 4]> + '_ {
        self.knots.windows(2).filter_map(|pair| {
            let [(t0, Edge::Moving(x0)), (t1, Edge::Moving(x1))] = *pair else {
                return None;
            };
            (t0 <= t1 && x0 != x1).then_some([t0, t1, x0, x1])
        })
    }

    /// Keep the same moving segments for particle timing and glyph coverage.
    pub(crate) fn peel_segments(&self) -> Vec<[f64; 4]> {
        let mut segments: Vec<_> = self.movement().collect();
        if let Some(&(time, Edge::Switch { sung: true })) = self.knots.last() {
            segments.push([time, time, 0., 0.]);
        }
        segments
    }

    /// Find when the center of a moving front crosses a glyph-local coordinate.
    pub(crate) fn crossing(&self, coordinate: f64) -> Option<f64> {
        self.movement().find_map(|[t0, t1, x0, x1]| {
            let p = (coordinate - x0) / (x1 - x0);
            (t0 < t1 && (0. ..=1.).contains(&p)).then_some(t0 + (t1 - t0) * p)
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

    pub(crate) fn projected_front(&self) -> Result<Vec<[f64; 2]>> {
        self.front(self.padding, self.feather)
    }

    pub(crate) fn paint_front(input: &[f64], flags: u32) -> Result<Vec<[f64; 2]>> {
        Self::new(input, flags)?.projected_front()
    }
}

#[cfg(test)]
mod tests {
    use super::WipePath;

    #[test]
    fn an_instant_sung_switch_supplies_one_peel_time() {
        let path = WipePath::new(
            &[0., 0., 0., 10., 0., 10., 0., 1., 0., 0., 0., 0.5, 0.5, 10.],
            0,
        )
        .unwrap();
        assert_eq!(path.crossing(4.), None);
        assert_eq!(path.peel_segments(), [[0.5, 0.5, 0., 0.]]);
    }

    #[test]
    fn crossing_uses_the_actual_front_and_retains_its_position_through_rests() {
        let mut input = vec![0., 0., 0., 100., 50., 250., 50., 2., 0., 0., 0.];
        input.extend([1., 2., 25., 3., 5., 100.]);
        let path = WipePath::new(&input, 0).unwrap();
        assert_eq!(path.crossing(12.5), Some(1.5));
        assert_eq!(path.crossing(25.), Some(2.));
        assert_eq!(path.crossing(62.5), Some(4.));
        assert_eq!(path.crossing(101.), None);
        input[13] = 75.;
        input[16] = 0.;
        let reverse = WipePath::new(&input, 1).unwrap();
        assert_eq!(reverse.crossing(87.5), Some(1.5));
        assert_eq!(reverse.crossing(75.), Some(2.));
        assert_eq!(reverse.crossing(37.5), Some(4.));
    }
}
