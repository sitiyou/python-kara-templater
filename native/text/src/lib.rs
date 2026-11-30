//! Desktop layout for faces served by the system FreeType and HarfBuzz engines.
//! Each call borrows the interpreter's font registry. No process-global faces.
mod outline;
mod registry;
mod scene_fields;
use kara_font_geometry::{normalized, subpixel};
use std::{ffi::c_void, slice};

#[repr(C)]
#[derive(Clone, Copy)]
pub struct Face {
    handle: *mut c_void,
    ascender: f64,
    descender: f64,
    cell: f64,
}

#[repr(C)]
pub struct Metrics {
    width: f64,
    height: f64,
    descent: f64,
    baseline: f64,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct Options {
    size: f64,
    sx: f64,
    sy: f64,
    spacing: f64,
    border: f64,
    shapes: bool,
}

extern "C" {
    fn kara_system_face(context: *mut c_void, cp: u32, face: *mut Face) -> bool;
    fn kara_system_has(face: *mut c_void, cp: u32) -> bool;
    fn kara_system_bidi(chars: *const u32, n: i32, visual: *mut i32, levels: *mut i8) -> bool;
    fn kara_system_script(cp: u32) -> u32;
    fn kara_system_shape(
        context: *mut c_void,
        face: *mut c_void,
        text: *const u32,
        n: i32,
        start: u32,
        len: i32,
        rtl: bool,
        script: u32,
        state: *mut c_void,
    ) -> bool;
    fn kara_system_outline(
        context: *mut c_void,
        face: *mut c_void,
        id: u32,
        x: f64,
        y: f64,
    ) -> bool;
}

struct Run {
    start: usize,
    end: usize,
    face: Face,
    script: u32,
}

/// State for the synchronous HarfBuzz glyph callback. Its lines and font
/// handles are borrowed from the enclosing layout call.
pub struct Pen {
    context: *mut c_void,
    face: Face,
    x: f64,
    y: f64,
    options: Options,
    missing: Option<u32>,
    ink: bool,
}

/// # Safety
/// Called by the platform shaper for a live pen while its selected face is valid.
#[no_mangle]
pub unsafe extern "C" fn kara_system_glyph(
    pen: &mut Pen,
    glyph: u32,
    cp: u32,
    offset_x: i32,
    offset_y: i32,
    advance: i32,
    ink: bool,
) -> bool {
    let o = pen.options;
    pen.ink |= ink;
    if o.shapes {
        if glyph == 0 {
            pen.missing = Some(cp);
            return false;
        }
        let x = pen.x + subpixel(f64::from(offset_x) * o.sx / pen.face.cell);
        let y = pen.y - subpixel(f64::from(offset_y) * o.sy / pen.face.cell);
        if !kara_system_outline(pen.context, pen.face.handle, glyph, x, y) {
            return false;
        }
    }
    pen.x += subpixel(f64::from(advance) * o.sx / pen.face.cell + o.spacing * o.sx / o.size);
    true
}

unsafe fn layout(
    context: *mut c_void,
    text: &[u32],
    mut o: Options,
    out: &mut Metrics,
) -> Result<(), Option<u32>> {
    o.sx *= o.size / 100.;
    o.sy *= o.size / 100.;
    let mut primary = Face {
        handle: std::ptr::null_mut(),
        ascender: 0.,
        descender: 0.,
        cell: 1.,
    };
    if !kara_system_face(context, 0, &mut primary) {
        return Err(None);
    }
    let chars: Vec<_> = normalized(text.iter().copied()).collect();
    for (line_number, line) in chars.split(|&cp| cp == 10).enumerate() {
        let n = i32::try_from(line.len()).map_err(|_| None)?;
        let mut levels = vec![0i8; line.len()];
        let mut visual = vec![0i32; line.len()];
        if n != 0 && !kara_system_bidi(line.as_ptr(), n, visual.as_mut_ptr(), levels.as_mut_ptr()) {
            return Err(None);
        }
        let mut asc = primary.ascender / primary.cell * o.sy;
        let mut desc = -primary.descender / primary.cell * o.sy;
        let mut runs = Vec::<Run>::new();
        for (i, &cp) in line.iter().enumerate() {
            let mut face = primary;
            if !kara_system_has(primary.handle, cp) && !kara_system_face(context, cp, &mut face) {
                return Err(None);
            }
            let script = kara_system_script(cp);
            const COMMON: u32 = u32::from_be_bytes(*b"Zyyy");
            const INHERITED: u32 = u32::from_be_bytes(*b"Zinh");
            let common = script == COMMON || script == INHERITED;
            if let Some(last) = runs.last_mut().filter(|last| {
                last.face.handle == face.handle
                    && levels[last.start] == levels[i]
                    && (common || last.script == COMMON || last.script == script)
            }) {
                last.end = i + 1;
                if !common {
                    last.script = script;
                }
            } else {
                runs.push(Run {
                    start: i,
                    end: i + 1,
                    face,
                    script,
                });
            }
            asc = asc.max(face.ascender / face.cell * o.sy);
            desc = desc.max(-face.descender / face.cell * o.sy);
        }
        let (asc, desc) = (subpixel(asc), subpixel(desc));
        if line_number == 0 {
            out.baseline = asc;
        }
        runs.sort_unstable_by_key(|r| visual[r.start]);
        let mut pen = Pen {
            context,
            face: primary,
            x: 0.,
            y: out.height + asc - out.baseline,
            options: o,
            missing: None,
            ink: false,
        };
        for run in runs {
            pen.face = run.face;
            if !kara_system_shape(
                context,
                run.face.handle,
                line.as_ptr(),
                n,
                run.start as u32,
                (run.end - run.start) as i32,
                levels[run.start] % 2 != 0,
                run.script,
                (&mut pen as *mut Pen).cast(),
            ) {
                return Err(pen.missing);
            }
        }
        let pad = if pen.ink { o.border } else { 0. };
        out.width = out.width.max(pen.x + 2. * pad);
        out.height += asc + desc + 2. * pad;
        out.descent = out.descent.max(desc + pad);
    }
    Ok(())
}

/// # Safety
/// The platform owns the live context and immutable UTF-32 text for the entire
/// call. Output pointers are writable. The caller initializes metrics to zero.
#[no_mangle]
pub unsafe extern "C" fn kara_system_layout(
    context: *mut c_void,
    text: *const u32,
    len: usize,
    options: &Options,
    metrics: &mut Metrics,
    missing: &mut u32,
) -> i32 {
    let text = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(text, len)
    };
    match layout(context, text, *options, metrics) {
        Ok(()) => 0,
        Err(Some(cp)) => {
            *missing = cp;
            1
        }
        Err(None) => -1,
    }
}
