//! Centered unit-space ornaments used by particle trajectories.
use super::{circle, cubic, edit, map, note, Contour, Point, Result, Segment};

fn rotate(p: Point, degrees: f64) -> Point {
    let (s, c) = degrees.to_radians().sin_cos();
    Point(p.0 * c - p.1 * s, p.0 * s + p.1 * c)
}

fn petal() -> Contour {
    Contour {
        start: Point(0., 0.37),
        closed: true,
        segments: [
            [-0.11, 0.28, -0.28, 0.02, -0.23, -0.20],
            [-0.20, -0.37, -0.09, -0.35, 0., -0.26],
            [0.09, -0.35, 0.20, -0.37, 0.23, -0.20],
            [0.28, 0.02, 0.11, 0.28, 0., 0.37],
        ]
        .into_iter()
        .map(cubic)
        .collect(),
    }
}

fn snow() -> Vec<Contour> {
    let reflect = |p: Point| rotate(Point(p.0, -p.1), 60.);
    let arm = [
        Point(0.470, 0.),
        Point(0.418, 0.030),
        Point(0.345, 0.030),
        Point(0.395, 0.143),
        Point(0.315, 0.030),
        Point(0.197, 0.030),
    ];
    let sector: Vec<_> = arm
        .iter()
        .copied()
        .chain([rotate(Point(0.312, 0.), 30.)])
        .chain(arm[1..].iter().rev().copied().map(reflect))
        .collect();
    let mut contours = vec![edit::polygon(
        (0..6)
            .flat_map(|i| sector.iter().map(move |&p| rotate(p, f64::from(60 * i))))
            .collect(),
        true,
    )];
    let (base, branch) = (Point(0.102, 0.030), Point(0.167, 0.030));
    let hole = [
        base,
        reflect(base),
        reflect(branch),
        rotate(Point(0.260, 0.), 30.),
        branch,
    ];
    for i in 0..6 {
        contours.push(edit::polygon(
            hole.iter().map(|&p| rotate(p, f64::from(60 * i))).collect(),
            true,
        ));
    }
    contours.push(edit::polygon(
        (0..6)
            .map(|i| rotate(Point(0.0935, 0.), f64::from(-60 * i)))
            .collect(),
        true,
    ));
    contours
}
pub(super) fn make(kind: &str) -> Result<Vec<Contour>> {
    let path = match kind {
        "petal" => petal(),
        "note" => {
            return Ok(note("note8")?
                .into_iter()
                .map(|c| map(c, |p| Point(p.0 - 0.5, p.1 - 0.5)))
                .collect())
        }
        "ripple" => {
            return Ok(vec![
                circle(0.490),
                map(circle(0.462), |p| Point(0. - p.0, p.1)),
            ])
        }
        "sparkle" | "twinkle" | "twinkle_classic" => {
            let tip = Point(0., -0.5);
            let corner = Point(0.5, 0.);
            let control = Point(0.055, -0.055);
            let arc = [
                tip.lerp(control, 2. / 3.),
                corner.lerp(control, 2. / 3.),
                corner,
            ];
            Contour {
                start: tip,
                closed: true,
                segments: (0..4)
                    .map(|i| Segment::Cubic(arc.map(|p| rotate(p, f64::from(i * 90)))))
                    .collect(),
            }
        }
        "snow_solid" => edit::polygon(
            (0..6)
                .flat_map(|i| {
                    [(0., 0.47), (20., 0.25), (30., 0.085), (40., 0.25)]
                        .into_iter()
                        .map(move |(a, r)| rotate(Point(0., -r), f64::from(i * 60) + a))
                })
                .collect(),
            true,
        ),
        "snow" => return Ok(snow()),
        _ => edit::polygon(
            vec![
                Point(-0.18, -0.18),
                Point(0.18, -0.18),
                Point(0.18, 0.18),
                Point(-0.18, 0.18),
            ],
            true,
        ),
    };
    Ok(vec![path])
}
