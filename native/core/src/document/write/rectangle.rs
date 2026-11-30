//! Certify piecewise-linear ASS motion and native scale transforms on the ASS clock.
mod edges;
use crate::timeline::round_decimal;
use serde::Deserialize;

type MotionChange = (f64, f64, [f64; 2], [f64; 2], f64);
type Knot = (f64, [f64; 2]);

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub(super) enum Plan {
    Motion {
        // Start, end, position change after removing linear travel, scale change, opacity change.
        phases: Vec<MotionChange>,
        smoother: bool,
        budget: u32,
    },
    Scale {
        knots: Vec<Knot>,
        smoother: bool,
    },
}

fn centisecond(t: f64) -> f64 {
    // Python's round(round(t * 100, 8)): the inner rounding suppresses
    // floating-point noise around half-centisecond boundaries.
    round_decimal(t * 100., 1e8, (1u64 << 26) as f64).round_ties_even() / 100.
}

struct Phase {
    start: f64,
    end: f64,
    factor: f64,
}
impl Phase {
    fn curvature(&self, a: f64, b: f64, smoother: bool) -> f64 {
        let left = a.max(self.start);
        let right = b.min(self.end);
        if right <= left {
            return 0.;
        }
        let duration = self.end - self.start;
        // The cubic second derivative is affine. Quintic smootherstep
        // has maximum absolute second derivative 10/sqrt(3), bounded by 6.
        let second = |t: f64| (6. - 12. * (t - self.start) / duration).abs();
        self.factor
            * if smoother {
                6.
            } else {
                second(left).max(second(right))
            }
    }
}

fn sections(phases: &[Phase], smoother: bool, budget: u32) -> Option<Vec<[f64; 2]>> {
    let start = phases.first()?.start;
    let stop = phases.last()?.end;
    if [start, stop]
        .iter()
        .any(|&t| (t - centisecond(t)).abs() > 1e-9)
    {
        return None;
    }
    let mut pending = vec![[start, stop]];
    let mut result = Vec::new();
    while !pending.is_empty() {
        if pending.len() + result.len() > budget as usize {
            return None;
        }
        let [a, b] = pending.pop()?;
        let bound = phases
            .iter()
            .map(|p| p.curvature(a, b, smoother))
            .fold(0., f64::max);
        if bound * (b - a).powi(2) / 8. > 1. {
            let middle = centisecond((a + b) * 0.5);
            if !(a < middle && middle < b) {
                return None;
            }
            pending.extend([[middle, b], [a, middle]]);
        } else {
            result.push([a, b]);
        }
    }
    Some(result)
}

fn scale_controls(knots: &[Knot], smoother: bool) -> Option<&'static [i32]> {
    let controls: &[i32] = if smoother {
        &[6, -9, 1, 1, 1]
    } else {
        &[-2, 1, 1]
    };
    for edge in knots.windows(2) {
        let ((a, first), (b, last)) = (edge[0], edge[1]);
        let snap = |t: f64| (t * 1000.).round_ties_even() / 1000.;
        let (start, stop) = (snap(a), snap(b));
        if stop <= start || b <= a {
            return None;
        }
        let delta = [last[0] - first[0], last[1] - first[1]];
        let error =
            2. * delta[0].abs().max(delta[1].abs()) * (start - a).abs().max((stop - b).abs())
                / (b - a).min(stop - start);
        if error + 1e-8 > 0.001
            || controls
                .iter()
                .any(|&c| (0..2).any(|i| first[i] + delta[i] * f64::from(c) <= 1e-8))
        {
            return None;
        }
    }
    Some(controls)
}

impl Plan {
    pub(super) fn format(self) -> Result<String, String> {
        let result = match self {
            Self::Motion {
                phases,
                smoother,
                budget,
            } => {
                if phases.is_empty()
                    || phases.iter().any(|p| p.1 <= p.0)
                    || phases.windows(2).any(|w| w[0].1 != w[1].0)
                {
                    return Err("expected contiguous positive ASS motion phases".into());
                }
                let phases: Vec<_> = phases
                    .into_iter()
                    .map(|(start, end, position, scale, opacity)| {
                        let delta = (position[0].abs() / 0.1)
                            .max(position[1].abs() / 0.1)
                            .max(scale[0].abs() / 0.001)
                            .max(scale[1].abs() / 0.001)
                            .max(opacity.abs() * 255.);
                        Phase {
                            start,
                            end,
                            factor: delta / (end - start).powi(2),
                        }
                    })
                    .collect();
                serde_json::to_string(&sections(&phases, smoother, budget))
            }
            Self::Scale { knots, smoother } => {
                if knots.len() < 2 {
                    return Err("expected ASS scale knots".into());
                }
                serde_json::to_string(&scale_controls(&knots, smoother))
            }
        };
        result.map_err(|e| e.to_string())
    }
}
