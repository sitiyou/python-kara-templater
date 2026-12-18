//! Per-instance browser font registry. Files enter only through explicit registration.
use rustybuzz::ttf_parser::{fonts_in_collection, name_id, Face};
use serde::Serialize;
use std::{cell::RefCell, slice, sync::Arc};

pub(crate) type FaceBytes = Vec<(Arc<[u8]>, u32)>;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Info {
    index: u32,
    families: Vec<String>,
    style: String,
    post_script_name: Option<String>,
    weight: u16,
    italic: bool,
}

struct File {
    data: Arc<[u8]>,
    faces: Vec<Info>,
}

thread_local! {
    static FALLBACKS: RefCell<FaceBytes> = const { RefCell::new(Vec::new()) };
    static FILES: RefCell<Vec<File>> = const { RefCell::new(Vec::new()) };
}

fn inspect(bytes: &[u8], index: u32) -> Result<Info, String> {
    let face = Face::parse(bytes, index).map_err(|_| format!("invalid OpenType face {index}"))?;
    let names = |id| {
        face.names()
            .into_iter()
            .filter(move |n| n.name_id == id)
            .filter_map(|n| n.to_string())
            .filter(|s| !s.is_empty())
    };
    let mut families = Vec::new();
    for name in names(name_id::TYPOGRAPHIC_FAMILY).chain(names(name_id::FAMILY)) {
        if !families.contains(&name) {
            families.push(name);
        }
    }
    if families.is_empty() {
        return Err(format!("missing family on face {index}"));
    }
    Ok(Info {
        index,
        families,
        style: names(name_id::SUBFAMILY).next().unwrap_or_default(),
        post_script_name: names(name_id::POST_SCRIPT_NAME).next(),
        weight: face.weight().to_number(),
        italic: face.is_italic() || face.is_oblique(),
    })
}

/// # Safety
/// Input spans len readable bytes and out points to a writable length.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_register_font(
    input: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let bytes = unsafe { slice::from_raw_parts(input, len) };
    let result = FILES.with_borrow_mut(|files| {
        let count = fonts_in_collection(bytes).unwrap_or(1);
        if count == 0 || count as usize > len / 4 {
            return Err("invalid font collection".to_owned());
        }
        let faces = (0..count)
            .map(|i| inspect(bytes, i))
            .collect::<Result<Vec<_>, _>>()?;
        let result = serde_json::to_value(&faces).map_err(|e| e.to_string())?;
        if !files.iter().any(|f| f.data.as_ref() == bytes) {
            files.push(File {
                data: bytes.into(),
                faces,
            });
        }
        Ok(result)
    });
    crate::ass::response(result, unsafe { &mut *out })
}

#[unsafe(no_mangle)]
pub extern "C" fn kara_clear_fonts() {
    FALLBACKS.with_borrow_mut(Vec::clear);
    FILES.with_borrow_mut(Vec::clear);
}

/// # Safety
/// Input spans len JSON bytes, out points to a writable length.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_set_fallbacks(
    input: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let bytes = unsafe { slice::from_raw_parts(input, len) };
    let result = (|| {
        let names: Vec<String> = serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
        let stack = names
            .iter()
            .map(|name| primary(name, false, false))
            .collect::<Result<FaceBytes, _>>()?;
        FALLBACKS.set(stack);
        Ok(())
    })();
    crate::ass::response(result, unsafe { &mut *out })
}

pub(crate) fn resolve_face_bytes(
    family: &str,
    bold: bool,
    italic: bool,
    _text: &str,
) -> Result<FaceBytes, String> {
    let mut faces = vec![primary(family, bold, italic)?];
    FALLBACKS.with_borrow(|stack| faces.extend_from_slice(stack));
    Ok(faces)
}

fn primary(family: &str, bold: bool, italic: bool) -> Result<(Arc<[u8]>, u32), String> {
    FILES.with_borrow(|files| {
        let mut matches = Vec::new();
        for file in files {
            for face in &file.faces {
                let named = face.families.iter().any(|f| f.eq_ignore_ascii_case(family));
                if (named && face.italic == italic && (face.weight >= 600) == bold)
                    || face.post_script_name.as_deref() == Some(family)
                {
                    matches.push((
                        face.weight.abs_diff(if bold { 700 } else { 400 }),
                        file,
                        face.index,
                    ));
                }
            }
        }
        matches.sort_by_key(|m| m.0);
        let Some(&(score, file, index)) = matches.first() else {
            return Err(format!(
                "unregistered font: {family} (bold={bold}, italic={italic})"
            ));
        };
        if matches.get(1).is_some_and(|m| m.0 == score) {
            return Err(format!(
                "ambiguous font: {family}, select a PostScript name"
            ));
        }
        Ok((file.data.clone(), index))
    })
}

/// # Safety
/// Family spans len UTF-8 bytes. out points to a writable length.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_resolve_font(
    family: *const u8,
    len: usize,
    bold: bool,
    italic: bool,
    codepoint: u32,
    out: *mut usize,
) -> *mut u8 {
    let result = (|| {
        let name = std::str::from_utf8(unsafe { slice::from_raw_parts(family, len) })
            .map_err(|e| e.to_string())?;
        let faces = resolve_face_bytes(name, bold, italic, "")?;
        let (data, index) = if codepoint == 0 {
            &faces[0]
        } else {
            let ch = char::from_u32(codepoint).ok_or("invalid codepoint")?;
            faces
                .iter()
                .find(|(bytes, i)| {
                    Face::parse(bytes, *i)
                        .ok()
                        .and_then(|f| f.glyph_index(ch))
                        .is_some()
                })
                .ok_or_else(|| {
                    format!("{name} and its fallback fonts do not cover {ch} U+{codepoint:04X}")
                })?
        };
        let info = inspect(data, *index)?;
        Ok(
            serde_json::json!({"family":info.families[0],"style":info.style,"registered":true,
            "index":index,"bytes_len":data.len(),"ptr":data.as_ptr() as usize}),
        )
    })();
    crate::ass::response(result, unsafe { &mut *out })
}
