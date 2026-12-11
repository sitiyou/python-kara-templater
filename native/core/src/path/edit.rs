//! Construct corresponding vector contours for morphing, resampling and convex clipping.
use super::{polyline, read_path, Contour, Flatten, Point, Segment};
use std::fmt::Write;
type Result<T> = std::result::Result<T, String>;

pub(super) fn polygon(points: Vec<Point>, closed: bool) -> Contour {
    let mut pts = points.into_iter();
    Contour {
        start: pts.next().unwrap(),
        segments: pts.map(Segment::Line).collect(),
        closed,
    }
}

pub(crate) fn encode(path: &[Contour]) -> Vec<u8> {
    let mut out = Vec::new();
    let point = |out: &mut Vec<u8>, p: Point| {
        out.extend(p.0.to_le_bytes());
        out.extend(p.1.to_le_bytes());
    };
    for c in path {
        out.extend(u32::from(c.closed).to_le_bytes());
        out.extend((c.segments.len() as u32).to_le_bytes());
        point(&mut out, c.start);
        for seg in &c.segments {
            match *seg {
                Segment::Line(p) => {
                    out.push(1);
                    point(&mut out, p);
                }
                Segment::Cubic(pts) => {
                    out.push(3);
                    for p in pts {
                        point(&mut out, p);
                    }
                }
            }
        }
    }
    out
}

fn drawing(path: &[Contour]) -> String {
    let mut out = String::new();
    for c in path {
        if !out.is_empty() {
            out.push(' ');
        }
        write!(out, "m {:.4} {:.4}", c.start.0, c.start.1).unwrap();
        for seg in &c.segments {
            match *seg {
                Segment::Line(p) => write!(out, " l {:.4} {:.4}", p.0, p.1).unwrap(),
                Segment::Cubic(pts) => {
                    out.push_str(" b");
                    for p in pts {
                        write!(out, " {:.4} {:.4}", p.0, p.1).unwrap();
                    }
                }
            }
        }
        if c.closed {
            write!(out, " l {:.4} {:.4}", c.start.0, c.start.1).unwrap();
        }
    }
    out
}

fn resample(path: &[Contour], count: usize, tol: f64, limit: usize) -> Result<Vec<Contour>> {
    if count < 2 || (count < 3 && path.iter().any(|c| c.closed)) {
        return Err("closed contours need at least three samples".into());
    }
    if count > limit / path.len() {
        return Err("resampling point budget exceeded".into());
    }
    path.iter()
        .map(|c| {
            let points = Flatten::contour(c, tol, limit, false)?;
            let mut pts = polyline::sample(&points, count + usize::from(c.closed))?;
            pts.truncate(count);
            Ok(polygon(pts, c.closed))
        })
        .collect()
}

fn morph(a: &[Contour], b: &[Contour], t: f64) -> Result<Vec<Contour>> {
    if a.len() != b.len() {
        return Err("morph contour count differs; provide explicit matching shapes".into());
    }
    a.iter().zip(b).enumerate().map(|(i,(a,b))| {
        if a.closed!=b.closed || a.segments.len()!=b.segments.len() {return Err(format!("morph contour {i}: closure or segment count differs; resample explicitly"));}
        let segments=a.segments.iter().zip(&b.segments).map(|(u,v)| Ok(match (u,v) {
            (Segment::Line(p),Segment::Line(q))=>Segment::Line(p.lerp(*q,t)),
            (Segment::Cubic(ps),Segment::Cubic(qs))=>Segment::Cubic(std::array::from_fn(|j|ps[j].lerp(qs[j],t))),
            _=>return Err(format!("morph contour {i}: segment orders differ")),
        })).collect::<Result<Vec<_>>>()?;
        if a.closed {
            let area=|c|Ok::<_,String>(polyline::signed_area(&Flatten::contour(c,0.25,4096,false)?));
            let (x,y)=(area(a)?,area(b)?);
            if x.abs()<1e-9 || y.abs()<1e-9 || x*y<=0. {return Err(format!("morph contour {i}: degenerate contour or winding mismatch (hole/outer correspondence)"));}
        }
        Ok(Contour{start:a.start.lerp(b.start,t),segments,closed:a.closed})
    }).collect()
}

fn clip(path: &[Contour], boundary: &[Point], tol: f64, limit: usize) -> Result<Vec<Contour>> {
    if boundary.len() < 3 || boundary.len() > limit {
        return Err("clip polygon needs 3..max_points vertices".into());
    }
    let area = polyline::signed_area(boundary);
    if area.abs() < 1e-9 {
        return Err("clip polygon is degenerate".into());
    }
    let edges = || {
        boundary
            .iter()
            .copied()
            .zip(boundary.iter().copied().cycle().skip(1))
    };
    let side = |a: Point, b: Point, p: Point| {
        area.signum() * ((b.0 - a.0) * (p.1 - a.1) - (b.1 - a.1) * (p.0 - a.0))
    };
    if edges().any(|(a, b)| a == b || boundary.iter().any(|&p| side(a, b, p) < -1e-9)) {
        return Err("clip boundary must be a simple convex polygon".into());
    }
    let mut result = Vec::new();
    let mut count = 0;
    for c in path {
        if !c.closed {
            return Err("filled intersection requires closed contours".into());
        }
        let mut points = Flatten::contour(c, tol, limit, false)?;
        if points.first() == points.last() {
            points.pop();
        }
        for (a, b) in edges() {
            let Some(&last) = points.last() else {
                break;
            };
            let (mut previous, mut prev_side) = (last, side(a, b, last));
            let mut out = Vec::new();
            for p in points {
                let s = side(a, b, p);
                if (s >= -1e-9) != (prev_side >= -1e-9) {
                    out.push(previous.lerp(p, prev_side / (prev_side - s)));
                }
                if s >= -1e-9 {
                    out.push(p);
                }
                if out.len() > limit {
                    return Err("intersection intermediate point budget exceeded".into());
                }
                previous = p;
                prev_side = s;
            }
            points = out;
        }
        points.dedup();
        if points.len() >= 3 && polyline::signed_area(&points).abs() > 1e-9 {
            count += points.len();
            if count > limit {
                return Err("intersection result point budget exceeded".into());
            }
            result.push(polygon(points, true));
        }
    }
    Ok(result)
}

fn edit(first: &[u8], second: &[u8], op: u32, arg: f64, count: u32, limit: u32) -> Result<Vec<u8>> {
    let path = read_path(first)?;
    if !arg.is_finite() {
        return Err("geometry and animation values must be finite".into());
    }
    if matches!(op, 1 | 3) && arg <= 0. {
        return Err("curve tolerance must be positive".into());
    }
    let result = match op {
        0 => return Ok(drawing(&path).into_bytes()),
        1 => resample(&path, count as usize, arg, limit as usize)?,
        2 => morph(&path, &read_path(second)?, arg)?,
        3 => clip(&path, &polyline::read(second)?, arg, limit as usize)?,
        4..=7 => super::boolean::apply(
            [&path, &read_path(second)?],
            op - 4,
            arg,
            limit as usize,
            count,
        )?,
        8 => return Ok(super::guide::packet(&path, arg, second)?),
        9 => {
            let pivot = f64::from_le_bytes(second.try_into().map_err(|_| "invalid guide pivot")?);
            if !pivot.is_finite() {
                return Err("nonfinite guide pivot".into());
            }
            return Ok(super::guide::project(&path, arg, pivot)
                .into_iter()
                .flat_map(f64::to_le_bytes)
                .collect());
        }
        _ => return Err("unknown vector editing operation".into()),
    };
    Ok(encode(&result))
}

/// # Safety
/// Both input slices remain valid; out receives the owned status-prefixed result length.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_path_edit(
    a: *const u8,
    alen: usize,
    b: *const u8,
    blen: usize,
    out: *mut usize,
    op: u32,
    arg: f64,
    count: u32,
    limit: u32,
) -> *mut u8 {
    let result = edit(
        unsafe { std::slice::from_raw_parts(a, alen) },
        unsafe { std::slice::from_raw_parts(b, blen) },
        op,
        arg,
        count,
        limit,
    );
    let mut bytes = Vec::new();
    match result {
        Ok(v) => {
            bytes.push(0);
            bytes.extend(v);
        }
        Err(e) => {
            bytes.push(1);
            bytes.extend(e.bytes());
        }
    }
    unsafe { *out = bytes.len() };
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
