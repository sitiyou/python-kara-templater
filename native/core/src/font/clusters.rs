//! Verify that each independently drawn lyric cluster retains its shaped
//! face, glyph IDs and relative pen positions from the full run.
use super::{layout, Fonts, Glyph};
use serde_json::{json, Value};
use std::collections::HashMap;

#[path = "cluster_classes.rs"]
mod classes;

struct Candidate {
    end: usize,
    byte_end: usize,
    space: bool,
}

fn candidates(text: &str) -> Result<Vec<Candidate>, String> {
    let mut out = Vec::<Candidate>::new();
    for (i, (byte, ch)) in text.char_indices().enumerate() {
        let cp = ch as u32;
        let ranges = classes::CLASSES;
        let k = ranges.partition_point(|&(_, hi, _)| hi < cp);
        let class = ranges
            .get(k)
            .filter(|&&(lo, _, _)| lo <= cp)
            .map_or(0, |&(_, _, v)| v);
        let end = byte + ch.len_utf8();
        if class == 2 {
            if let Some(prev) = out.last_mut().filter(|v| !v.space) {
                prev.end = i + 1;
                prev.byte_end = end;
                continue;
            }
        }
        if class != 1 && class != 3 {
            return Err(format!(
                "unsupported cluster at source offset {i}: U+{cp:04X}"
            ));
        }
        out.push(Candidate {
            end: i + 1,
            byte_end: end,
            space: class == 3,
        });
    }
    Ok(out)
}


pub(super) struct Run {
    pub(super) metrics: [f64; 4],
    glyphs: Vec<Glyph>,
}

fn run(fonts: &Fonts, text: &str, opts: [f64; 6], flags: u32) -> Result<Option<Run>, String> {
    let mut glyphs = Vec::new();
    Ok(layout(fonts, text, opts, flags | 2, |g| glyphs.push(g))?
        .map(|metrics| Run { metrics, glyphs }))
}

fn translation(
    actual: &[Glyph],
    isolated: &[Glyph],
    fonts: &Fonts,
) -> Result<Option<[f64; 2]>, &'static str> {
    if actual.len() != isolated.len() {
        return Err("shaping changes glyph count across character boundaries");
    }
    let mut first = None::<[f64; 2]>;
    let mut painted = None;
    for (a, b) in actual.iter().zip(isolated) {
        if a.face != b.face || a.id != b.id {
            return Err("independent drawing changes font face or glyph index");
        }
        let delta = [a.x - b.x, a.y - b.y];
        if first.is_some_and(|[x, y]| {
            (x - delta[0]).abs() > 1. / 64. + 1e-8 || (y - delta[1]).abs() > 1. / 64. + 1e-8
        }) {
            return Err("shaping changes glyph origins across character boundaries");
        }
        first.get_or_insert(delta);
        if painted.is_none() && super::design::has_outline(fonts.faces[a.face], a.id, |_| true) {
            painted = Some(delta);
        }
    }
    Ok(painted)
}

// Scalar projection of the ink onto the wipe normal. Control points can
// lie outside the ink, so include only endpoints and interior extrema.
#[derive(Clone, Copy)]
struct Projection {
    min: f64,
    max: f64,
    last: f64,
}

impl Projection {
    fn include(&mut self, value: f64) {
        self.min = self.min.min(value);
        self.max = self.max.max(value);
    }

    fn quadratic(&mut self, control: f64, end: f64) {
        if control < self.min || control > self.max {
            let d = control - self.last;
            let t = d / (d + (control - end));
            self.include(self.last + t * d);
        }
    }

    fn cubic(&mut self, p: f64, q: f64, end: f64) {
        if p.min(q) >= self.min && p.max(q) <= self.max {
            return;
        }
        // Solve B'(t) / 3 = a*t² + 2*b*t + c. The second root
        // via the product of the roots also covers the linear case.
        let c = p - self.last;
        let b = (q - p) - c;
        let a = (end - q) - (q - p) - b;
        let disc = b * b - a * c;
        if disc <= 0. {
            return;
        }
        let r = -b - disc.sqrt().copysign(b);
        for t in [r / a, c / r] {
            if t > 0. && t < 1. {
                self.include(self.last + t * (3. * c + t * (3. * b + t * a)));
            }
        }
    }
}

struct Ink<'a> {
    pen: &'a super::Pen,
    bounds: Option<[f64; 4]>,
    tilt: f64,
    projected: Projection,
}
impl Ink<'_> {
    fn add(&mut self, x: f32, y: f32) -> f64 {
        let [x, y] = self.pen.point(x, y);
        self.bounds = Some(self.bounds.map_or([x, y, x, y], |[l, t, r, b]| {
            [l.min(x), t.min(y), r.max(x), b.max(y)]
        }));
        x + self.tilt * y
    }
}
impl super::OutlineBuilder for Ink<'_> {
    fn move_to(&mut self, x: f32, y: f32) {
        self.line_to(x, y);
    }
    fn line_to(&mut self, x: f32, y: f32) {
        let end = self.add(x, y);
        if self.tilt != 0. {
            self.projected.include(end);
            self.projected.last = end;
        }
    }
    fn quad_to(&mut self, a: f32, b: f32, x: f32, y: f32) {
        let control = self.add(a, b);
        let end = self.add(x, y);
        if self.tilt != 0. {
            self.projected.include(end);
            self.projected.quadratic(control, end);
            self.projected.last = end;
        }
    }
    fn curve_to(&mut self, a: f32, b: f32, c: f32, d: f32, x: f32, y: f32) {
        let p = self.add(a, b);
        let q = self.add(c, d);
        let end = self.add(x, y);
        if self.tilt != 0. {
            self.projected.include(end);
            self.projected.cubic(p, q, end);
            self.projected.last = end;
        }
    }
    fn close(&mut self) {}
}
fn ink_bounds(
    glyphs: &[Glyph],
    fonts: &Fonts,
    opts: [f64; 6],
    flags: u32,
    baseline: f64,
    tilt: f64,
) -> Result<InkBounds, String> {
    let mut bounds = None;
    let mut projected = Projection { min: f64::INFINITY, max: f64::NEG_INFINITY, last: 0. };
    for g in glyphs {
        let face = fonts.faces[g.face];
        let pen = super::pen(face, g, opts, flags);
        let mut ink = Ink { pen: &pen, bounds, tilt, projected };
        super::design::visit(face, g.id, flags, &mut ink)?;
        bounds = ink.bounds;
        projected = ink.projected;
    }
    let Projection { min: lo, max: hi, .. } = projected;
    Ok(InkBounds {
        rect: bounds.map(|[l, t, r, b]| [l, baseline + t, r - l, b - t]),
        projected: (lo < hi).then_some([lo + tilt * baseline, hi - lo]),
    })
}

#[derive(Default)]
struct InkBounds {
    rect: Option<[f64; 4]>,
    projected: Option<[f64; 2]>,
}

pub(crate) struct Cluster<'a> {
    pub start: usize,
    pub end: usize,
    pub text: &'a str,
    glyph_range: [usize; 2],
    shift: [f64; 2],
    baseline: f64,
    pub bounds: [f64; 4],
    pub ink: Option<[f64; 4]>,
    pub projected: Option<[f64; 2]>,
    pub pen: [f64; 2],
    pub italic: bool,
}

pub(super) fn measure<'a>(
    fonts: &Fonts,
    text: &'a str,
    opts: [f64; 6],
    flags: u32,
    wipe_tilt: Option<f64>,
    mut emit: impl FnMut(Cluster<'a>),
) -> Result<Option<Run>, String> {
    let candidates = candidates(text)?;
    let Some(full) = run(fonts, text, opts, flags)? else {
        return Ok(None);
    };
    let mut cache = HashMap::new();
    let (mut ci, mut byte, mut first, mut cursor, mut advance) = (0, 0, 0, 0, 0.);
    while ci < candidates.len() {
        let mut error = "shaping changes glyph count across character boundaries";
        let mut following = None;
        for stop in ci..candidates.len() {
            let candidate = &candidates[stop];
            if stop > ci && (candidates[ci].space || candidate.space) {
                break;
            }
            let part = &text[byte..candidate.byte_end];
            let isolated = match cache.entry(part) {
                std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
                std::collections::hash_map::Entry::Vacant(e) => {
                    let Some(r) = run(fonts, part, opts, flags)? else {
                        return Ok(None);
                    };
                    e.insert(r)
                }
            };
            let next = cursor + isolated.glyphs.len();
            let Some(actual) = full.glyphs.get(cursor..next) else {
                continue;
            };
            let shift = match translation(actual, &isolated.glyphs, fonts) {
                Ok(s) => s,
                Err(e) => {
                    error = e;
                    continue;
                }
            };
            let pen = if flags & 1 != 0 {
                let Some(plain) = run(fonts, part, opts, flags & !1)? else {
                    return Ok(None);
                };
                translation(&isolated.glyphs, &plain.glyphs, fonts)?.unwrap_or([0.; 2])
            } else {
                [0.; 2]
            };
            let [dx, dy] = shift.unwrap_or([advance, 0.]);
            let [width, height, _, baseline] = isolated.metrics;
            let italic = flags & 8 != 0
                || actual.iter().any(|g| fonts.faces[g.face].face.is_italic());
            let tilt = wipe_tilt.unwrap_or_else(|| if italic { 19f64.to_radians().tan() } else { 0. });
            let ink = if flags & 16 != 0 {
                ink_bounds(actual, fonts, opts, flags, full.metrics[3], tilt)?
            } else {
                InkBounds::default()
            };
            let top = full.metrics[3] + dy - baseline;
            // Store the offset from the glyph pen so later spacing and row
            // placement can translate the interval without remeasuring it.
            let projected = ink.projected.map(|[left, width]| {
                [left - (dx + pen[0]) - tilt * (top + pen[1] + height / 2.), width]
            });
            emit(Cluster {
                start: first,
                end: candidate.end,
                text: part,
                glyph_range: [cursor, next],
                shift: [dx, dy],
                baseline,
                bounds: [dx, top, width, height],
                ink: ink.rect,
                projected,
                pen,
                italic,
            });
            first = candidate.end;
            byte = candidate.byte_end;
            advance = dx + width;
            cursor = next;
            following = Some(stop + 1);
            break;
        }
        ci = following.ok_or_else(|| format!("at source offset {first}: {error}"))?;
    }
    if cursor != full.glyphs.len() {
        return Err("shaping changes glyph count across character boundaries".into());
    }
    Ok(Some(full))
}

pub(super) fn plan(fonts: &Fonts, text: &str, opts: [f64; 6], flags: u32) -> Result<Value, String> {
    let mut result = Vec::new();
    let Some(full) = measure(fonts, text, opts, flags, Some(0.), |c| {
        let [first, stop] = c.glyph_range;
        result.push(if flags&16!=0{
            json!({"start":c.start,"end":c.end,"text":c.text,"glyphRange":c.glyph_range,"bounds":c.bounds,
                "ink":c.ink,"penOffset":c.pen,"italic":c.italic})
        }else{
            json!([c.start,c.end,first,stop,c.shift[0],c.shift[1],c.bounds[2],c.bounds[3],c.baseline,c.pen[0],c.pen[1]])
        });
    })?
    else {
        return Ok(Value::Null);
    };
    let glyphs: Vec<_> = full
        .glyphs
        .iter()
        .map(|g| json!([g.face, g.id.0, g.x, g.y]))
        .collect();
    Ok(json!({"metrics":full.metrics,"clusters":result,"glyphs":glyphs}))
}


#[cfg(test)]
mod tests {
    use super::Projection;

    #[test]
    fn projected_curves_use_extrema_instead_of_control_points() {
        let flat = Projection { min: 0., max: 0., last: 0. };
        let mut quad = flat;
        quad.quadratic(-8., 0.);
        assert_eq!(quad.min, -4.);
        let mut cubic = flat;
        cubic.cubic(8., 8., 0.);
        assert_eq!(cubic.max, 6.);
        let mut inflected = flat;
        inflected.cubic(6., -6., 0.);
        assert!((inflected.min + 3f64.sqrt()).abs() < 1e-12);
        assert!((inflected.max - 3f64.sqrt()).abs() < 1e-12);
    }
}
