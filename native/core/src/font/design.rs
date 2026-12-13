//! Apply the ASS synthetic weight to native font-unit points before decomposition.
use super::{Font, GlyphId, OutlineBuilder, Tag};
use fontdone::{
    ffi::{FT_OutlineSnapshot, FT_Outline_Embolden, FT_Vector},
    tt::{glyf::load_glyph, hmtx::parse_hmtx},
};

const INVALID: &str = "invalid glyph design outline";

// A CFF charstring can emit its complete outline before a trailing endchar
// makes ttf-parser reject the bounding box. Cubics below still renders those
// closed contours. Observe them in the same pass as the bounds query.
#[derive(Default)]
struct ContourProbe(bool);

impl OutlineBuilder for ContourProbe {
    fn move_to(&mut self, _: f32, _: f32) {}
    fn line_to(&mut self, _: f32, _: f32) {}
    fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {}
    fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {}
    fn close(&mut self) {
        self.0 = true;
    }
}

pub(super) fn has_outline(
    font: &Font,
    id: GlyphId,
    accept_bounds: impl FnOnce(rustybuzz::ttf_parser::Rect) -> bool,
) -> bool {
    if font.face.tables().glyf.is_some() {
        return font.face.glyph_bounding_box(id).is_some_and(accept_bounds);
    }
    let mut probe = ContourProbe::default();
    match font.face.outline_glyph(id, &mut probe) {
        Some(bounds) => accept_bounds(bounds),
        None => probe.0,
    }
}

/// CFF charstrings supply cubic segments without implied on-curve points.
#[derive(Default)]
struct Cubics {
    shape: FT_OutlineSnapshot,
    start: usize,
}
impl Cubics {
    fn add(&mut self, x: f32, y: f32, tag: u8) {
        self.shape.points.push(FT_Vector {
            x: x.floor() as _,
            y: y.floor() as _,
        });
        self.shape.tags.push(tag);
    }
}
impl OutlineBuilder for Cubics {
    fn move_to(&mut self, x: f32, y: f32) {
        self.start = self.shape.points.len();
        self.add(x, y, 1);
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.add(x, y, 1);
    }
    fn quad_to(&mut self, a: f32, b: f32, x: f32, y: f32) {
        self.add(a, b, 0);
        self.add(x, y, 1);
    }
    fn curve_to(&mut self, a: f32, b: f32, c: f32, d: f32, x: f32, y: f32) {
        self.add(a, b, 2);
        self.add(c, d, 2);
        self.add(x, y, 1);
    }
    fn close(&mut self) {
        let points = &mut self.shape.points;
        if points.len() > self.start + 1
            && points.last() == points.get(self.start)
            && self.shape.tags.last() == Some(&1)
        {
            points.pop();
            self.shape.tags.pop();
        }
        if points.len() > self.start {
            self.shape.contours.push((points.len() - 1) as u16);
        }
    }
}

fn load(font: &Font, id: GlyphId) -> Result<FT_OutlineSnapshot, &'static str> {
    let raw = font.face.raw_face();
    let table = |tag| raw.table(Tag::from_bytes(tag)).ok_or(INVALID);
    if font.face.tables().glyf.is_none() {
        let mut path = Cubics::default();
        font.face.outline_glyph(id, &mut path);
        if path.shape.points.len() > u16::MAX as usize {
            return Err(INVALID);
        }
        return Ok(path.shape);
    }
    let metrics = font
        .metrics
        .get_or_init(|| {
            parse_hmtx(
                raw.table(Tag::from_bytes(b"hmtx"))?,
                font.face.tables().hhea.number_of_metrics,
                font.face.number_of_glyphs(),
            )
            .ok()
        })
        .as_ref()
        .ok_or(INVALID)?;
    let format = font.face.tables().head.index_to_location_format as i16;
    let glyph =
        load_glyph(table(b"glyf")?, table(b"loca")?, format, id.0, metrics).map_err(|_| INVALID)?;
    let dx = glyph.bbox_xmin - i32::from(metrics.get(id.0).lsb);
    let mut shape = FT_OutlineSnapshot {
        contours: glyph.end_pts_of_contours,
        flags: glyph.outline_flags as _,
        ..Default::default()
    };
    for p in glyph.points {
        shape.points.push(FT_Vector {
            x: (i64::from(p.x) - i64::from(dx)) as _,
            y: p.y.into(),
        });
        shape.tags.push(u8::from(p.on_curve));
    }
    Ok(shape)
}

pub(super) fn visit(
    font: &Font,
    id: GlyphId,
    flags: u32,
    builder: &mut impl OutlineBuilder,
) -> Result<(), &'static str> {
    let embolden = flags & 64 != 0 && !font.face.is_bold();
    let mut shape = load(font, id)?;
    if embolden {
        FT_Outline_Embolden(Some(&mut shape), (font.face.units_per_em() / 32).into());
    }
    let mut first = 0;
    for &last in &shape.contours {
        let stop = usize::from(last) + 1;
        contour(
            shape.points.get(first..stop).ok_or(INVALID)?,
            shape.tags.get(first..stop).ok_or(INVALID)?,
            builder,
        )?;
        first = stop;
    }
    Ok(())
}

// On the unscaled FreeType grid the implied point between two quadratic
// controls is rounded toward zero before conversion to script pixels.
fn midpoint(a: FT_Vector, b: FT_Vector) -> FT_Vector {
    FT_Vector {
        x: ((i128::from(a.x) + i128::from(b.x)) / 2) as _,
        y: ((i128::from(a.y) + i128::from(b.y)) / 2) as _,
    }
}
fn contour(
    points: &[FT_Vector],
    tags: &[u8],
    builder: &mut impl OutlineBuilder,
) -> Result<(), &'static str> {
    let last = *points.last().ok_or(INVALID)?;
    let (start, mut i, stop) = match tags[0] & 3 {
        1 => (points[0], 1, points.len()),
        0 if tags[tags.len() - 1] & 3 == 1 => (last, 0, points.len() - 1),
        0 => (midpoint(points[0], last), 0, points.len()),
        _ => return Err(INVALID),
    };
    builder.move_to(start.x as f32, start.y as f32);
    while i < stop {
        let a = points[i];
        let tag = tags[i] & 3;
        i += 1;
        match tag {
            1 => builder.line_to(a.x as f32, a.y as f32),
            0 => {
                let end = if i == stop {
                    start
                } else {
                    match tags[i] & 3 {
                        1 => {
                            i += 1;
                            points[i - 1]
                        }
                        0 => midpoint(a, points[i]),
                        _ => return Err(INVALID),
                    }
                };
                builder.quad_to(a.x as f32, a.y as f32, end.x as f32, end.y as f32);
                if i == stop && tags[stop - 1] & 3 == 0 {
                    builder.close();
                    return Ok(());
                }
            }
            2 if i < stop && tags[i] & 3 == 2 => {
                let b = points[i];
                i += 1;
                let end = points.get(i).filter(|_| i < stop).copied().unwrap_or(start);
                builder.curve_to(
                    a.x as f32,
                    a.y as f32,
                    b.x as f32,
                    b.y as f32,
                    end.x as f32,
                    end.y as f32,
                );
                if i == stop {
                    builder.close();
                    return Ok(());
                }
                i += 1;
            }
            _ => return Err(INVALID),
        }
    }
    builder.line_to(start.x as f32, start.y as f32);
    builder.close();
    Ok(())
}
