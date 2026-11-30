//! Local offset, scale, rotation and opacity for the CPU and Hook particle programs.
use std::f64::consts::{PI, TAU};
pub(crate) fn shader(effect: &str) -> Option<&'static str> {
    Some(match effect {
        "particle_fall" => {
            r#"
        bool snow=item(data+10)>0., entering=item(data+11)>0., exiting=item(data+12)>0.;
        float phase=item(data+4), q=snow?p:entering?1.-(1.-p)*(1.-p):smoothstep(0.,1.,p);
        pos+=mix(pairAt(data),pairAt(data+2),q);
        pos.x+=item(data+5)*sin(6.28318531*(phase+item(data+6)*p));
        scale*=item(data+7)*(snow?1.05-0.40*p:exiting?1.-0.10*p:0.85+0.15*sin(3.14159265*p));
        angle+=item(data+8)+item(data+9)*p;
        alpha*=exiting?(1.-p)*(1.-0.5*p):min(1.,p*(snow?4.:5.))*
                 (entering?(1.-p)*(1.-0.4*p):sin(3.14159265*p));
    "#
        }
        "particle_ring" => {
            r#"scale*=item(data)*(0.25+0.85*(1.-(1.-p)*(1.-p))); alpha*=(1.-p)*(1.-p);"#
        }
        "particle_note" => {
            r#"
            pos+=vec2(0.4*sin(6.28318531*(item(data)+1.5*p)),-1.8*(1.-(1.-p)*(1.-p)))*item(data+1);
            scale*=item(data+2)*(0.85+0.15*sin(3.14159265*p)); alpha*=1.-p*sqrt(p);
        "#
        }
        "particle_fragment" => {
            r#"
            bool entering=item(data+4)>0.;
            float q=smoothstep(0.,1.,p), t=entering?1.-q:q;
            pos+=pairAt(data)*t; angle+=item(data+2)*t;
            scale*=item(data+3)*(entering?0.9-0.35*q:1.-0.25*q);
            alpha*=entering?min(1.,6.*p)*(1.-p*p):(1.-p)*(1.-0.5*p);
        "#
        }
        "particle_twinkle" => {
            r#"float wave=sin(3.14159265*p); scale*=item(data)*(0.30+0.70*wave); alpha*=wave;"#
        }
        "particle_star" => {
            r#"
                    pos+=pairAt(data)*p; scale*=item(data+2)*(1.-p*item(data+3)); angle+=60.*p; alpha*=1.-p;
                "#
        }
        _ => return None,
    })
}

pub(crate) fn arity(effect: &str) -> Option<usize> {
    Some(match effect {
        "particle_ring" => 1,
        "particle_note" => 3,
        "particle_fragment" => 5,
        "particle_fall" => 13,
        "particle_twinkle" => 1,
        "particle_star" => 4,
        _ => return None,
    })
}

pub(crate) fn sample(effect: &str, p: f64, args: &[f64]) -> Option<[f64; 8]> {
    let ease = 1. - (1. - p).powi(2);
    let smooth = p * p * (3. - 2. * p);
    let (x, y, scale, angle, alpha) = match (effect, args) {
        ("particle_twinkle", [peak]) => {
            let wave = (PI * p).sin();
            (0., 0., peak * (0.30 + 0.70 * wave), 0., wave)
        }
        ("particle_star", [dx, dy, peak, shrink]) => {
            (dx * p, dy * p, peak * (1. - p * shrink), 60. * p, 1. - p)
        }
        ("particle_ring", [size]) => (0., 0., size * (0.25 + 0.85 * ease), 0., (1. - p).powi(2)),
        ("particle_note", [phase, size, peak]) => (
            0.4 * (TAU * (phase + 1.5 * p)).sin() * size,
            -1.8 * ease * size,
            peak * (0.85 + 0.15 * (PI * p).sin()),
            0.,
            1. - p * p.sqrt(),
        ),
        ("particle_fragment", [x, y, spin, size, enter]) => {
            let entering = *enter > 0.;
            let t = if entering { 1. - smooth } else { smooth };
            (
                x * t,
                y * t,
                size * if entering {
                    0.9 - 0.35 * smooth
                } else {
                    1. - 0.25 * smooth
                },
                spin * t,
                if entering {
                    (6. * p).min(1.) * (1. - p * p)
                } else {
                    (1. - p) * (1. - 0.5 * p)
                },
            )
        }
        (
            "particle_fall",
            [x0, y0, x1, y1, phase, swing, cycles, size, angle, spin, snow, enter, exit],
        ) => {
            let (snow, enter, exit) = (*snow > 0., *enter > 0., *exit > 0.);
            let q = if snow {
                p
            } else if enter {
                ease
            } else {
                smooth
            };
            let alpha = if exit {
                (1. - p) * (1. - 0.5 * p)
            } else {
                (p * if snow { 4. } else { 5. }).min(1.)
                    * if enter {
                        (1. - p) * (1. - 0.4 * p)
                    } else {
                        (PI * p).sin()
                    }
            };
            (
                x0 + (x1 - x0) * q + swing * (TAU * (phase + cycles * p)).sin(),
                y0 + (y1 - y0) * q,
                size * if snow {
                    1.05 - 0.40 * p
                } else if exit {
                    1. - 0.10 * p
                } else {
                    0.85 + 0.15 * (PI * p).sin()
                },
                angle + spin * p,
                alpha,
            )
        }
        _ => return None,
    };
    Some([x, y, scale, scale, angle, alpha, 0., 0.])
}

/// Extremes of parent-space translation and uniform scale over one complete flight.
pub(crate) fn bounds(effect: &str, args: &[f64]) -> Option<([[f64; 2]; 2], f64)> {
    Some(match (effect, args) {
        ("particle_twinkle", [peak]) => ([[0.; 2]; 2], peak.abs()),
        ("particle_star", [x, y, peak, shrink]) => (
            [[x.min(0.), y.min(0.)], [x.max(0.), y.max(0.)]],
            peak.abs() * (1. - shrink).abs().max(1.),
        ),
        ("particle_ring", [size]) => ([[0.; 2]; 2], size.abs() * 1.1),
        ("particle_note", [_, size, peak]) => {
            let x = 0.4 * size.abs();
            let y = -1.8 * size;
            ([[-x, y.min(0.)], [x, y.max(0.)]], peak.abs())
        }
        ("particle_fragment", [x, y, _, size, _]) => {
            ([[x.min(0.), y.min(0.)], [x.max(0.), y.max(0.)]], size.abs())
        }
        ("particle_fall", [x0, y0, x1, y1, _, swing, _, peak, _, _, snow, _, _]) => (
            [
                [x0.min(*x1) - swing.abs(), y0.min(*y1)],
                [x0.max(*x1) + swing.abs(), y0.max(*y1)],
            ],
            peak.abs() * if *snow > 0. { 1.05 } else { 1. },
        ),
        _ => return None,
    })
}
