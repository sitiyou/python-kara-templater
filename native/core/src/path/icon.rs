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

pub(crate) fn sprite(kind: &str, size: f64) -> Result<Vec<Contour>> {
    if !(size > 0. && size.is_finite()) {
        return Err("invalid sprite size");
    }
    Ok(sprites::make(kind)?
        .into_iter()
        .map(|c| map(c, |p| Point(p.0 * size, p.1 * size)))
        .collect())
}

pub(crate) fn make(name: &str, width: f64, height: f64) -> Result<Vec<Contour>> {
    if !width.is_finite() || !height.is_finite() || width <= 0. || height <= 0. {
        return Err("cue icon size must be positive");
    }
    if matches!(name, "rounded" | "square") {
        return Ok(vec![Contour::rectangle(
            [width, height],
            name == "rounded",
        )?]);
    }
    if width != height {
        return Err("cue icon needs a square canvas");
    }
    let size = width;
    let center = size / 2.;
    let path = match name {
        "circle" => map(circle(center), |p| Point(p.0 + center, p.1 + center)),
        "petal" => map(petal(), |p| Point(p.0 * size + center, p.1 * size + center)),
        "star" => edit::polygon(
            (0..10)
                .map(|i| {
                    let angle = i as f64 * PI / 5.;
                    let r = size * if i % 2 == 0 { 0.5 } else { 0.225 };
                    Point(center + angle.sin() * r, center - angle.cos() * r)
                })
                .collect(),
            true,
        ),
        "note8" | "note16" | "notepair" => {
            return Ok(note(name)?
                .into_iter()
                .map(|c| map(c, |p| Point(p.0 * size, p.1 * size)))
                .collect())
        }
        _ => return Err("unknown cue icon"),
    };
    Ok(vec![path])
}

/// # Safety
/// ptr spans len UTF-8 bytes naming a cue symbol. Free the returned packed path with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_cue_icon(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    width: f64,
    height: f64,
    sprite: u32,
) -> *mut u8 {
    let result = std::str::from_utf8(std::slice::from_raw_parts(ptr, len))
        .map_err(|_| "unknown cue icon")
        .and_then(|name| {
            if sprite == 0 {
                make(name, width, height)
            } else {
                sprites::make(name)
            }
        });
    let mut bytes = vec![u8::from(result.is_err())];
    match result {
        Ok(path) => bytes.extend(edit::encode(&path)),
        Err(e) => bytes.extend(e.bytes()),
    }
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
