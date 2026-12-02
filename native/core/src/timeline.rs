//! Seek an immutable set of animation clips. Host callbacks receive the
//! captured state and progress for each write; the engine owns evaluation order.
pub(crate) mod samples;

#[derive(Clone, Copy, serde::Deserialize, serde::Serialize, Default)]
#[serde(rename_all = "camelCase")]
pub(crate) enum Rate {
    #[default]
    Linear,
    Smooth,
    Smoother,
    EaseIn,
    EaseOut,
    EaseInOut,
    Jump,
}

impl Rate {
    pub(crate) fn shader_code(self) -> u32 {
        match self {
            Self::Linear => 0,
            Self::Smooth => 1,
            Self::Smoother => 2,
            Self::EaseIn => 3,
            Self::EaseOut => 4,
            Self::EaseInOut => 5,
            Self::Jump => 6,
        }
    }

    pub(crate) fn at(self, p: f64) -> f64 {
        match self {
            Self::Linear => p,
            Self::Smooth => p * p * (3. - 2. * p),
            Self::Smoother => p.powf(3.) * (p * (p * 6. - 15.) + 10.),
            Self::EaseIn => p * p,
            Self::EaseOut => 1. - (1. - p).powi(2),
            Self::EaseInOut if p < 0.5 => 2. * p * p,
            Self::EaseInOut => 1. - 2. * (1. - p).powi(2),
            Self::Jump => (std::f64::consts::PI * p).sin(),
        }
    }
}

/// Fraction of the slide offset and incoming opacity at the local clip progress.
pub(crate) fn slide_factors(p: f64, eased: f64, entering: bool, fast_reveal: bool) -> (f64, f64) {
    let distance = if entering { 1. - eased } else { eased };
    let alpha = if entering && fast_reveal {
        (4. * p).min(1.)
    } else {
        1. - distance
    };
    (distance, alpha)
}


pub(super) fn seconds(t: f64) -> f64 {
    // Above 2^19 seconds all adjacent doubles are farther than 1e-10 apart.
    round_decimal(t, 1e10, 524288.)
}

pub(crate) fn round_decimal(t: f64, factor: f64, exact_above: f64) -> f64 {
    if t.abs() >= exact_above {
        return t;
    }
    let scaled = t.abs() * factor;
    let rounded = if scaled.fract() == 0.5 {
        // Multiplication can round a value on either side onto the half.
        let residual = t.abs().mul_add(factor, -scaled);
        if residual < 0. {
            scaled.floor()
        } else if residual > 0. {
            scaled.ceil()
        } else {
            scaled.round_ties_even()
        }
    } else {
        scaled.round_ties_even()
    };
    (rounded / factor).copysign(t)
}










