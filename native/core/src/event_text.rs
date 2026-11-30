//! Interpret timed ASS event markup while retaining the original tokens.
//! All source and body offsets are Unicode scalar indices.
use serde_json::{json, Value};
use std::{collections::HashSet, slice};

fn overrides(block: &str) -> Vec<&str> {
    let mut tags = Vec::new();
    let mut depth = 0i64;
    let mut start = None;
    for (i, ch) in block.char_indices() {
        match ch {
            '(' => depth += 1,
            ')' => depth -= 1,
            '\\' if depth == 0 => {
                if let Some(s) = start {
                    tags.push(&block[s..i]);
                }
                start = Some(i);
            }
            _ => (),
        }
    }
    if let Some(s) = start {
        tags.push(&block[s..]);
    }
    tags
}

// Cue declarations use POSIX shell word quoting without comments, expansion
// or execution. Whitespace in a quoted value is part of the identifier.
fn words(source: &str) -> Result<Vec<String>, String> {
    let mut fields = Vec::new();
    let mut word = String::new();
    let mut started = false;
    let mut quote = None;
    let mut chars = source.chars();
    while let Some(ch) = chars.next() {
        if quote == Some(ch) {
            quote = None;
        } else if ch == '\\' && quote != Some('\'') {
            let next = chars.next().ok_or("No escaped character")?;
            if quote == Some('"') && !matches!(next, '"' | '\\') {
                word.push('\\');
            }
            word.push(next);
        } else if quote.is_none() && matches!(ch, '\'' | '"') {
            quote = Some(ch);
        } else if quote.is_none() && matches!(ch, ' ' | '\t' | '\r' | '\n') {
            if started {
                fields.push(std::mem::take(&mut word));
            }
            started = false;
            continue;
        } else {
            word.push(ch);
        }
        started = true;
    }
    if quote.is_some() {
        return Err("No closing quotation".into());
    }
    if started {
        fields.push(word);
    }
    Ok(fields)
}

fn cue(block: &str) -> Result<(String, String, String), String> {
    let args = words(block)?;
    if args.len() < 2 || args[0] != "kara:v1" || args[1] != "cue" {
        return Err("unsupported kara annotation version or kind".into());
    }
    let (mut id, mut preset, mut placement) = (None, None, None);
    for arg in &args[2..] {
        let slot = arg.split_once('=').and_then(|(k, v)| match k {
            "id" => id.replace(v),
            "preset" => preset.replace(v),
            "placement" => placement.replace(v),
            _ => Some(""),
        });
        if slot.is_some() || !arg.contains('=') {
            return Err(format!("invalid or duplicate cue parameter: '{arg}'"));
        }
    }
    let placement = placement.unwrap_or("inline");
    if !matches!(placement, "inline" | "independent") {
        return Err("cue placement must be inline or independent".into());
    }
    let (id, preset) = (id.unwrap_or(""), preset.unwrap_or(""));
    if id.is_empty() || preset.is_empty() {
        return Err("cue needs a nonempty id/preset and nonnegative offset".into());
    }
    if [id, preset]
        .iter()
        .any(|s| s.contains(['{', '}', '\r', '\n', '\\']))
    {
        return Err("cue identifiers cannot contain braces, slashes or newlines".into());
    }
    Ok((id.into(), preset.into(), placement.into()))
}

// ASS numeric tags accept Unicode decimal digits, like Python's Unicode
// decimal parser. Each entry is the zero scalar for one consecutive 0..9 set.
const ZEROES: &[u32] = &[
    0x30, 0x660, 0x6f0, 0x7c0, 0x966, 0x9e6, 0xa66, 0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66,
    0xde6, 0xe50, 0xed0, 0xf20, 0x1040, 0x1090, 0x17e0, 0x1810, 0x1946, 0x19d0, 0x1a80, 0x1a90,
    0x1b50, 0x1bb0, 0x1c40, 0x1c50, 0xa620, 0xa8d0, 0xa900, 0xa9d0, 0xa9f0, 0xaa50, 0xabf0, 0xff10,
    0x104a0, 0x10d30, 0x10d40, 0x11066, 0x110f0, 0x11136, 0x111d0, 0x112f0, 0x11450, 0x114d0,
    0x11650, 0x116c0, 0x116d0, 0x116da, 0x11730, 0x118e0, 0x11950, 0x11bf0, 0x11c50, 0x11d50,
    0x11da0, 0x11f50, 0x16130, 0x16a60, 0x16ac0, 0x16b50, 0x16d70, 0x1ccf0, 0x1d7ce, 0x1d7d8,
    0x1d7e2, 0x1d7ec, 0x1d7f6, 0x1e140, 0x1e2f0, 0x1e4f0, 0x1e5f1, 0x1e950, 0x1fbf0,
];

pub(super) fn decimal_digit(ch: char) -> Option<char> {
    if ch.is_ascii_digit() {
        return Some(ch);
    }
    let code = u32::from(ch);
    let i = ZEROES.partition_point(|&zero| zero <= code);
    let d = code - *ZEROES.get(i.checked_sub(1)?)?;
    char::from_digit(d, 10)
}

pub(super) fn digits(source: &str) -> Option<String> {
    if source.is_empty() {
        return None;
    }
    source.chars().map(decimal_digit).collect()
}

fn timing(tag: &str) -> Option<(&str, f64)> {
    for prefix in ["kf", "ko", "k", "K"] {
        if let Some(mut number) = tag.strip_prefix(prefix).and_then(digits) {
            // Parse exact centiseconds before rounding once to a double.
            number.push_str("e-2");
            return Some((prefix, number.parse().ok()?));
        }
    }
    None
}

fn color(tag: &str) -> Option<(usize, Option<u32>)> {
    let channel = match tag.as_bytes().first()? {
        b'1'..=b'4' => usize::from(tag.as_bytes()[0] - b'1'),
        b'c' => 0,
        _ => return None,
    };
    let value = tag
        .trim_start_matches(['1', '2', '3', '4'])
        .strip_prefix('c')?;
    // At most one channel digit may precede c.
    if tag.len() - value.len() > 2 {
        return None;
    }
    if value.is_empty() {
        return Some((channel, None));
    }
    let raw = value.strip_prefix("&H")?;
    let hex = raw.strip_suffix('&').unwrap_or(raw);
    if hex.is_empty() || hex.len() > 6 || !hex.bytes().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    Some((channel, Some(u32::from_str_radix(hex, 16).ok()?)))
}

pub(super) type Input = (String, String, isize, String, Vec<String>, bool);

pub(super) fn bind(
    (source, soft_break, record, default, styles, lyrics_only): Input,
) -> Result<Value, String> {
    read(&source, &soft_break, record, &default, &styles, lyrics_only)
}

pub(super) fn read(
    source: &str,
    soft_break: &str,
    record: isize,
    default: &str,
    styles: &[String],
    lyrics_only: bool,
) -> Result<Value, String> {
    let mut style = default;
    let mut colors = [None; 4];
    let mut resets = Vec::new();
    let mut tokens = Vec::new();
    let mut runs = Vec::new();
    let mut timing_tags = Vec::new();
    let mut cues = Vec::new();
    let mut issues = Vec::new();
    let mut cue_ids = HashSet::new();
    let mut offset = 0;
    let mut drawing = false;
    for (start, raw, text) in super::ass::tokens(source, soft_break, record)? {
        tokens.push((raw, offset, text.is_none()));
        if let Some(text) = text {
            if !drawing {
                let end = offset + text.chars().count();
                runs.push((text, offset, end, style, colors));
                offset = end;
            }
            continue;
        }
        let block = &raw[1..raw.len() - 1];
        if block.starts_with("kara:") {
            let (id, preset, placement) =
                cue(block).map_err(|e| format!("record {record}, text offset {start}: {e}"))?;
            if !cue_ids.insert(id.clone()) {
                return Err(format!(
                    "record {record}, text offset {start}: duplicate cue id '{id}'"
                ));
            }
            cues.push((id, preset, offset, placement));
            continue;
        }
        for raw_tag in overrides(block) {
            let tag = &raw_tag[1..];
            if tag.starts_with("kt") {
                continue;
            }
            if let Some((kind, seconds)) = timing(tag) {
                if !drawing {
                    if !seconds.is_finite() {
                        return Err("karaoke duration is too large".into());
                    }
                    timing_tags.push((offset, if lyrics_only { "k" } else { kind }, seconds));
                }
            } else if lyrics_only {
                if let Some(value) = tag.strip_prefix('p').and_then(digits) {
                    drawing = value.bytes().any(|b| b != b'0');
                }
            } else if let Some((channel, value)) = color(tag) {
                colors[channel] = value;
            } else if let Some(name) = tag.strip_prefix('r') {
                style = if name.is_empty() { default } else { name };
                if !styles.iter().any(|s| s == style) {
                    return Err(format!("record {record}: unknown reset style '{style}'"));
                }
                resets.push(style);
                colors = [None; 4];
            } else {
                issues.push((start, raw_tag));
            }
        }
    }
    Ok(
        json!({"tokens":tokens,"runs":runs,"timing":timing_tags,"cues":cues,"issues":issues,"resets":resets}),
    )
}

/// # Safety
/// Input spans len UTF-8 JSON bytes. Release the returned buffer using the
/// size written to out and kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_bind_ass_text(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(bind);
    super::ass::response(result, &mut *out)
}
