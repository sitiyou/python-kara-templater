//! Lossless ASS record structure and Unicode-aware event text tokenization.
use serde_json::{json, Map, Value};
use std::{slice, str};

pub(super) fn whitespace(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\x1c'..='\x1f')
}

fn fields(line: &str, columns: &[&str]) -> Result<Value, String> {
    let items: Vec<_> = line.splitn(columns.len(), ',').collect();
    if items.len() != columns.len() {
        return Err(format!("Expected {} fields: {line:?}", columns.len()));
    }
    Ok(Value::Object(
        columns
            .iter()
            .zip(items)
            .map(|(&key, v)| (key.to_owned(), Value::from(v)))
            .collect(),
    ))
}

pub(super) fn document(text: &str) -> Result<Value, String> {
    let mut meta = Map::new();
    let mut records = Vec::new();
    let mut section = String::new();
    let mut columns = Vec::new();
    // splitlines treats CRLF as one delimiter and drops the terminal newline.
    let normalized = text.trim_start_matches('\u{feff}').replace("\r\n", "\n");
    for raw in normalized.split_terminator([
        '\n', '\r', '\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\u{0085}', '\u{2028}', '\u{2029}',
    ]) {
        let stripped = raw.trim_matches(whitespace);
        if stripped.starts_with('[') && stripped.ends_with(']') {
            section = stripped.to_lowercase();
            columns.clear();
        }
        let pair = raw.split_once(':');
        let (key, value) = pair.unwrap_or((raw, ""));
        let kind = key.trim_matches(whitespace).to_lowercase();
        match (section.as_str(), kind.as_str()) {
            ("[v4 styles]", "format") => {
                return Err("SSA styles are not supported; use ASS v4.00+".into())
            }
            ("[v4+ styles]" | "[events]", "format") => {
                columns = value
                    .split(',')
                    .map(|s| s.trim_matches(whitespace))
                    .collect();
                if section == "[events]"
                    && !columns
                        .last()
                        .is_some_and(|s| s.eq_ignore_ascii_case("text"))
                {
                    return Err("ASS event Text must be the final field".into());
                }
            }
            ("[script info]", _) if pair.is_some() && !kind.starts_with(';') => {
                meta.insert(kind, Value::from(value.trim_matches(whitespace)));
            }
            ("[v4+ styles]", "style") | ("[events]", "dialogue" | "comment") => {
                if columns.is_empty() {
                    return Err(if kind == "style" {
                        "Missing style Format"
                    } else {
                        "Missing event Format"
                    }
                    .into());
                }
                records.push(json!([
                    kind,
                    fields(value.trim_start_matches(whitespace), &columns)?
                ]));
                continue;
            }
            _ => {}
        }
        records.push(Value::from(raw));
    }
    Ok(json!({"meta":meta,"records":records}))
}

pub(super) type Token<'a> = (usize, &'a str, Option<String>);

pub(super) fn tokens<'a>(
    text: &'a str,
    soft_break: &str,
    record: isize,
) -> Result<Vec<Token<'a>>, String> {
    let mut result = Vec::new();
    let mut chars = text.char_indices().peekable();
    let mut position = 0;
    while let Some(&(start, first)) = chars.peek() {
        let index = position;
        if first == '{' {
            let end = loop {
                let Some((byte, ch)) = chars.next() else {
                    return Err(format!(
                        "record {record}, text offset {index}: unclosed block"
                    ));
                };
                position += 1;
                if ch == '}' {
                    break byte + 1;
                }
            };
            result.push((index, &text[start..end], None));
            continue;
        }
        let mut decoded = String::new();
        while let Some(&(_, ch)) = chars.peek() {
            if ch == '{' {
                break;
            }
            chars.next();
            position += 1;
            if ch == '\\' {
                let escape = match chars.peek().map(|c| c.1) {
                    Some('N') => Some("\n"),
                    Some('n') => Some(soft_break),
                    Some('h') => Some("\u{00a0}"),
                    Some('{') => Some("{"),
                    Some('}') => Some("}"),
                    Some('\u{2060}') => Some("\\"),
                    _ => None,
                };
                if let Some(value) = escape {
                    decoded.push_str(value);
                    chars.next();
                    position += 1;
                    continue;
                }
            }
            decoded.push(ch);
        }
        let end = chars.peek().map_or(text.len(), |c| c.0);
        result.push((index, &text[start..end], Some(decoded)));
    }
    Ok(result)
}

pub(super) fn response<T: serde::Serialize>(value: Result<T, String>, len: &mut usize) -> *mut u8 {
    let mut data = vec![u8::from(value.is_err())];
    match value {
        Ok(v) => serde_json::to_writer(&mut data, &v).expect("serializing JSON into memory"),
        Err(e) => data.extend(e.as_bytes()),
    }
    *len = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

/// # Safety
/// ptr spans len UTF-8 bytes and out is a writable usize. Release the
/// returned status-prefixed response with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_document(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    response(
        str::from_utf8(slice::from_raw_parts(ptr, len))
            .map_err(|e| e.to_string())
            .and_then(document),
        &mut *out,
    )
}

/// # Safety
/// ptr spans two length-prefixed UTF-8 strings; ownership matches kara_ass_document.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_tokens(
    record: isize,
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    response(
        super::shader::strings(slice::from_raw_parts(ptr, len))
            .ok_or_else(|| "invalid event input".to_owned())
            .and_then(|[text, soft_break]| tokens(text, soft_break, record))
            .map(|tokens| json!(tokens)),
        &mut *out,
    )
}
