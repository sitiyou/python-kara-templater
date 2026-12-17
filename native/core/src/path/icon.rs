//! Vector contours for the public cue symbols, in local script coordinates.
mod sprites;
use super::{boolean, edit, Contour, Point, Result, Segment};
use std::f64::consts::PI;

fn cubic(coords: [f64; 6]) -> Segment {
    let [a, b, c, d, x, y] = coords;
    Segment::Cubic([Point(a, b), Point(c, d), Point(x, y)])
}
fn map(mut contour: Contour, f: impl Fn(Point) -> Point) -> Contour {
    contour.start = f(contour.start);
    for segment in &mut contour.segments {
        match segment {
            Segment::Line(p) => *p = f(*p),
            Segment::Cubic(ps) => *ps = ps.map(&f),
        }
    }
    contour
}
pub(crate) fn scale_unit(contours: impl IntoIterator<Item = Contour>, size: f64) -> Vec<Contour> {
    contours
        .into_iter()
        .map(|c| map(c, |p| Point(p.0 * size, p.1 * size)))
        .collect()
}

fn circle(radius: f64) -> Contour {
    let k = radius * 0.5522847498307936;
    let r = radius;
    Contour {
        start: Point(r, 0.),
        closed: true,
        segments: [
            [r, k, k, r, 0., r],
            [-k, r, -r, k, -r, 0.],
            [-r, -k, -k, -r, 0., -r],
            [k, -r, r, -k, r, 0.],
        ]
        .into_iter()
        .map(cubic)
        .collect(),
    }
}
pub(crate) fn disk([x, y, radius]: [f64; 3]) -> Result<Contour> {
    if radius <= 0. || !radius.is_finite() {
        return Err("circle radius must be positive");
    }
    Ok(map(circle(radius), |p| Point(p.0 + x, p.1 + y)))
}
fn note(shape: &str) -> Result<Vec<Contour>> {
    let head =
        |x: f64, y: f64, w: f64, h: f64| map(circle(1.), |p| Point(x + w * p.0, y + h * p.1));
    let stem = |x: f64, y: f64, w: f64, h: f64| {
        map(Contour::rectangle([w, h], false).unwrap(), |p| {
            Point(p.0 + x, p.1 + y)
        })
    };
    let parts = if shape == "notepair" {
        vec![
            head(0.24, 0.74, 0.17, 0.11),
            stem(0.342, 0.16, 0.06, 0.60),
            head(0.62, 0.60, 0.17, 0.11),
            stem(0.722, 0.04, 0.06, 0.58),
            edit::polygon(
                vec![
                    Point(0.342, 0.08),
                    Point(0.782, 0.02),
                    Point(0.782, 0.12),
                    Point(0.342, 0.18),
                ],
                true,
            ),
        ]
    } else {
        let mut parts = vec![head(0.34, 0.78, 0.20, 0.12), stem(0.468, 0.10, 0.064, 0.70)];
        for &dy in if shape == "note16" {
            &[0.10, 0.26][..]
        } else {
            &[0.10][..]
        } {
            let flag = Contour {
                start: Point(0.532, 0.),
                closed: true,
                segments: vec![
                    cubic([0.747, 0.06, 0.827, 0.20, 0.707, 0.36]),
                    Segment::Line(Point(0.632, 0.285)),
                    cubic([0.722, 0.18, 0.647, 0.09, 0.532, 0.055]),
                ],
            };
            parts.push(map(flag, |p| Point(p.0, p.1 + dy)));
        }
        parts
    };
    let mut parts = parts.into_iter();
    let mut outline = vec![parts.next().unwrap()];
    for part in parts {
        outline = boolean::apply([&outline, &[part]], 1, 0.002, 4096, 1_000_000)?;
    }
    Ok(outline)
}

pub(crate) fn sprite(kind: &str, size: f64) -> Result<Vec<Contour>> {
    if !(size > 0. && size.is_finite()) {
        return Err("invalid sprite size");
    }
    Ok(scale_unit(sprites::make(kind)?, size))
}

pub(crate) fn make(name: &str, size: f64) -> Result<Vec<Contour>> {
    if !size.is_finite() || size <= 0. {
        return Err("cue icon size must be positive");
    }
    // All cue artwork uses a unit square, including the bearings used for wipe spacing.
    let path = match name {
        "circle" => map(circle(0.5), |p| Point(p.0 + 0.5, p.1 + 0.5)),
        "star" => edit::polygon(
            (0..10)
                .map(|i| {
                    let angle = i as f64 * PI / 5.;
                    let r = if i % 2 == 0 { 0.5 } else { 0.225 };
                    Point(0.5 + angle.sin() * r, 0.5 - angle.cos() * r)
                })
                .collect(),
            true,
        ),
        "petal" => Contour {
            start: Point(0.16, 0.93),
            closed: true,
            segments: vec![
                cubic([0.23, 0.66, 0.08, 0.42, 0.36, 0.19]),
                cubic([0.48, 0.09, 0.65, 0.06, 0.78, 0.09]),
                Segment::Line(Point(0.73, 0.26)),
                Segment::Line(Point(0.89, 0.19)),
                cubic([0.96, 0.37, 0.9, 0.57, 0.76, 0.7]),
                cubic([0.59, 0.87, 0.34, 0.84, 0.16, 0.93]),
            ],
        },
        "sparkle" => Contour {
            start: Point(0.5, 0.),
            closed: true,
            segments: vec![
                cubic([0.59, 0.34, 0.66, 0.41, 0.99, 0.5]),
                cubic([0.66, 0.59, 0.59, 0.66, 0.5, 1.]),
                cubic([0.41, 0.66, 0.34, 0.59, 0.01, 0.5]),
                cubic([0.34, 0.41, 0.41, 0.34, 0.5, 0.]),
            ],
        },
        "diamond" => edit::polygon(
            vec![
                Point(0.5, 0.01),
                Point(0.92, 0.5),
                Point(0.5, 0.99),
                Point(0.08, 0.5),
            ],
            true,
        ),
        "heart" => Contour {
            start: Point(0.5, 0.93),
            closed: true,
            segments: vec![
                cubic([0.42, 0.85, 0.03, 0.6, 0.03, 0.33]),
                cubic([0.03, 0.06, 0.34, 0., 0.5, 0.21]),
                cubic([0.66, 0., 0.97, 0.06, 0.97, 0.33]),
                cubic([0.97, 0.6, 0.58, 0.85, 0.5, 0.93]),
            ],
        },
        "crescent" => Contour {
            start: Point(0.75, 0.09),
            closed: true,
            segments: vec![
                cubic([0.43, 0.09, 0.31, 0.58, 0.65, 0.7]),
                cubic([0.75, 0.74, 0.84, 0.73, 0.93, 0.69]),
                cubic([0.87, 0.835, 0.735, 0.925, 0.5875, 0.9425]),
                cubic([0.44, 0.96, 0.28, 0.905, 0.17, 0.76]),
                cubic([0.1025, 0.6675, 0.0763, 0.5656, 0.082, 0.4683]),
                cubic([0.0878, 0.3709, 0.1256, 0.2781, 0.1862, 0.2037]),
                cubic([0.2469, 0.1294, 0.3303, 0.0734, 0.4273, 0.0498]),
                cubic([0.5244, 0.0262, 0.635, 0.035, 0.75, 0.09]),
            ],
        },
        "leaf" => Contour {
            start: Point(0.1, 0.9),
            closed: true,
            segments: vec![
                cubic([0., 0.52, 0.15, 0.24, 0.48, 0.18]),
                cubic([0.65, 0.15, 0.76, 0.14, 0.94, 0.05]),
                cubic([0.92, 0.54, 0.8, 0.87, 0.25, 0.9]),
                Segment::Line(Point(0.61, 0.43)),
                cubic([0.32, 0.63, 0.22, 0.74, 0.1, 0.9]),
            ],
        },
        "bolt" => edit::polygon(
            vec![
                Point(0.52, 0.04),
                Point(0.88, 0.04),
                Point(0.6, 0.4),
                Point(0.89, 0.4),
                Point(0.25, 0.98),
                Point(0.4, 0.57),
                Point(0.13, 0.57),
            ],
            true,
        ),
        "note8" | "note16" | "notepair" => return Ok(scale_unit(note(name)?, size)),
        _ => return Err("unknown cue icon"),
    };
    Ok(scale_unit([path], size))
}
