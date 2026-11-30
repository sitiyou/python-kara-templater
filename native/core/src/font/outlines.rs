//! Control hulls and closed line, quadratic and cubic contours for editable text.
use super::{design, pen, Font, Glyph, GlyphId, OutlineBuilder, Pen};
use std::slice;

struct Outline {
    pen: Pen,
    shape: kara_font_geometry::Outline,
}
impl OutlineBuilder for Outline {
    fn move_to(&mut self, x: f32, y: f32) {
        self.shape.begin(self.pen.point(x, y));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.shape.segment(&[], self.pen.point(x, y));
    }
    fn quad_to(&mut self, a: f32, b: f32, x: f32, y: f32) {
        self.shape
            .segment(&[self.pen.point(a, b)], self.pen.point(x, y));
    }
    fn curve_to(&mut self, a: f32, b: f32, c: f32, d: f32, x: f32, y: f32) {
        self.shape.segment(
            &[self.pen.point(a, b), self.pen.point(c, d)],
            self.pen.point(x, y),
        );
    }
    fn close(&mut self) {
        self.shape.close();
    }
}

pub(super) fn encode(
    fonts: &[&Font],
    placements: &[u8],
    opts: [f64; 6],
    flags: u32,
) -> Result<Vec<u8>, &'static str> {
    let mut result = vec![0];
    let mut records = placements.chunks_exact(24);
    for row in records.by_ref() {
        let face = u32::from_ne_bytes(row[0..4].try_into().unwrap()) as usize;
        let id = u32::from_ne_bytes(row[4..8].try_into().unwrap());
        let font = fonts.get(face).ok_or("invalid selected face")?;
        let glyph = Glyph {
            face,
            id: GlyphId(u16::try_from(id).map_err(|_| "invalid glyph ID")?),
            x: f64::from_ne_bytes(row[8..16].try_into().unwrap()),
            y: f64::from_ne_bytes(row[16..24].try_into().unwrap()),
            line: 0,
            cluster: 0,
            advance: 0.,
        };
        let mut path = Outline {
            pen: pen(font, &glyph, opts, flags),
            shape: Default::default(),
        };
        design::visit(font, glyph.id, flags, &mut path)?;
        path.close();
        result.extend_from_slice(row);
        result.extend((f64::from(font.face.units_per_em()) / font.cell).to_ne_bytes());
        if flags & 256 != 0 {
            let mut bounds = [
                f64::INFINITY,
                f64::INFINITY,
                f64::NEG_INFINITY,
                f64::NEG_INFINITY,
            ];
            for [x, y] in path.shape.points {
                bounds = [
                    bounds[0].min(x),
                    bounds[1].min(y),
                    bounds[2].max(x),
                    bounds[3].max(y),
                ];
            }
            for v in bounds {
                result.extend(v.to_ne_bytes());
            }
        } else {
            result.extend((path.shape.orders.len() as u32).to_ne_bytes());
            result.extend((path.shape.points.len() as u32).to_ne_bytes());
            result.extend(path.shape.orders);
            for [x, y] in path.shape.points {
                result.extend(x.to_ne_bytes());
                result.extend(y.to_ne_bytes());
            }
        }
    }
    if !records.remainder().is_empty() {
        return Err("invalid glyph placement");
    }
    Ok(result)
}

/// # Safety
/// The host must retain all font handles and provide len placement bytes, six doubles and a writable out size.
#[no_mangle]
pub unsafe extern "C" fn kara_font_outlines(
    faces: *const &Font,
    count: usize,
    src: *const u8,
    len: usize,
    opts: *const [f64; 6],
    flags: u32,
    out: *mut usize,
) -> *mut u8 {
    let data = encode(
        slice::from_raw_parts(faces, count),
        slice::from_raw_parts(src, len),
        *opts,
        flags,
    )
    .unwrap_or_else(|e| [b"\x01".as_slice(), e.as_bytes()].concat());
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
