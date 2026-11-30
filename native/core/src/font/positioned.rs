//! Position the original glyph points before converting quadratic segments to cubics.
use crate::hook_index::Reader;
use std::slice;

fn position(input: &[u8], alignment: u32, limit: usize) -> Result<Vec<u8>, &'static str> {
    if !(1..=9).contains(&alignment) || limit == 0 {
        return Err("invalid alignment or outline point budget");
    }
    let mut r = Reader(input);
    let metrics = r.take(32)?;
    let real = |v: &[u8]| f64::from_ne_bytes(v.try_into().unwrap());
    let width = real(&metrics[..8]);
    let height = real(&metrics[8..16]);
    let baseline = real(&metrics[24..]);
    let x = -width * f64::from((alignment - 1) % 3) / 2.;
    let y = -height * f64::from(2 - (alignment - 1) / 3) / 2.;
    let mut path = Vec::new();
    let mut faces = Vec::new();
    let mut used = 0;
    while !r.0.is_empty() {
        let glyph = r.take(40)?;
        let integer = |v: &[u8]| u32::from_ne_bytes(v.try_into().unwrap());
        let face = integer(&glyph[..4]);
        let em = real(&glyph[24..32]);
        if !faces.iter().any(|(id, _)| *id == face) {
            faces.push((face, em));
        }
        let orders = r.take(integer(&glyph[32..36]) as usize)?;
        let count = integer(&glyph[36..]) as usize;
        let points = r.take(count.checked_mul(16).ok_or("invalid glyph point count")?)?;
        let point = |i: usize| -> [f64; 2] {
            let p = &points[i * 16..][..16];
            [real(&p[..8]) + x, (real(&p[8..]) + baseline) + y]
        };
        let mut cursor = 0;
        let mut first = 0;
        let mut start = 0;
        let mut segments = 0u32;
        for &code in orders {
            let order = usize::from(code & 3);
            let closed = code & 4 != 0;
            let next = cursor + order;
            if order == 0 || next > count || (!closed && next >= count) {
                return Err("invalid native glyph outline segment");
            }
            used += usize::from(cursor == first) + if order == 1 { 1 } else { 3 };
            if used > limit {
                return Err("text outline point budget exceeded");
            }
            if cursor == first {
                start = path.len();
                path.extend(1u32.to_le_bytes());
                path.extend(0u32.to_le_bytes());
                for v in point(first) {
                    path.extend(v.to_le_bytes());
                }
                segments = 0;
            }
            let end = point(if closed { first } else { next });
            path.push(if order == 1 { 1 } else { 3 });
            let mut write = |p: [f64; 2]| {
                for v in p {
                    path.extend(v.to_le_bytes());
                }
            };
            if order == 2 {
                let control = point(cursor + 1);
                for p in [point(cursor), end] {
                    write(std::array::from_fn(|i| {
                        p[i] + (control[i] - p[i]) * (2. / 3.)
                    }));
                }
            } else if order == 3 {
                write(point(cursor + 1));
                write(point(cursor + 2));
            }
            write(end);
            cursor = next;
            segments += 1;
            if closed {
                path[start + 4..start + 8].copy_from_slice(&segments.to_le_bytes());
                first = cursor;
            }
        }
        if cursor != count || first != cursor {
            return Err("native outline contains unconsumed points");
        }
    }
    let mut result = vec![0];
    for v in [x, y, width, height] {
        result.extend(v.to_le_bytes());
    }
    result.extend((faces.len() as u32).to_le_bytes());
    for (face, em) in faces {
        result.extend(face.to_le_bytes());
        result.extend(em.to_le_bytes());
    }
    result.extend(path);
    Ok(result)
}

/// # Safety
/// Input spans len bytes of native metrics and glyph outlines. Release the result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_positioned_path(
    input: *const u8,
    len: usize,
    alignment: u32,
    limit: u32,
    out: *mut usize,
) -> *mut u8 {
    let data = position(slice::from_raw_parts(input, len), alignment, limit as usize)
        .unwrap_or_else(|e| [b"\x01".as_slice(), e.as_bytes()].concat());
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

/// # Safety
/// The host retains count font handles, UTF-8 input and six options until the call returns.
/// An uncovered input returns an empty successful response so the host can select fallback faces.
#[no_mangle]
pub unsafe extern "C" fn kara_font_text_path(
    faces: *const &super::Font,
    count: usize,
    text: *const u8,
    len: usize,
    options: *const [f64; 6],
    flags: u32,
    alignment: u32,
    limit: u32,
    out: *mut usize,
) -> *mut u8 {
    let faces = slice::from_raw_parts(faces, count);
    let result = (|| -> Result<Vec<u8>, String> {
        if faces.is_empty() {
            return Err("empty font stack".into());
        }
        let text =
            std::str::from_utf8(slice::from_raw_parts(text, len)).map_err(|e| e.to_string())?;
        let fonts = super::Fonts {
            faces,
            selectors: Default::default(),
        };
        let mut glyphs = Vec::new();
        let metrics = super::layout(&fonts, text, *options, flags | 2, |g| {
            g.write_placement(&mut glyphs);
        })?;
        let Some(metrics) = metrics else {
            return Ok(vec![0]);
        };
        let outlines = super::outlines::encode(faces, &glyphs, *options, flags)?;
        let mut packet = Vec::with_capacity(32 + outlines.len());
        for v in metrics {
            packet.extend(v.to_ne_bytes());
        }
        packet.extend_from_slice(&outlines[1..]);
        Ok(position(&packet, alignment, limit as usize)?)
    })();
    let data = result.unwrap_or_else(|e| [b"\x01".as_slice(), e.as_bytes()].concat());
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
