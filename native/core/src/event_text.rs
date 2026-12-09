//! Interpret timed ASS event markup while retaining the original tokens.
//! All source and body offsets are Unicode scalar indices.
use serde_json::{json, Value};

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
    let mut issues = Vec::new();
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
        json!({"tokens":tokens,"runs":runs,"timing":timing_tags,"issues":issues,"resets":resets}),
    )
}

