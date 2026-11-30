//! Typed ASS style/event fields with preserved raw columns and source order.
mod write;

pub(crate) fn source_id(row: &Value) -> Result<String, String> {
    write::read_id(row)
}
use super::{
    ass,
    event_text::{decimal_digit, digits},
};
use num_bigint::BigInt;
use num_integer::Integer;
use serde_json::{json, Map, Value};
use std::{slice, str};

fn numeric(s: &str) -> Option<String> {
    let mut chars = s.trim_matches(ass::whitespace).chars().peekable();
    let mut out = String::new();
    let mut previous_digit = false;
    while let Some(c) = chars.next() {
        if c == '_' {
            if !previous_digit || chars.peek().and_then(|&c| decimal_digit(c)).is_none() {
                return None;
            }
            previous_digit = false;
        } else if let Some(d) = decimal_digit(c) {
            out.push(d);
            previous_digit = true;
        } else {
            out.push(c);
            previous_digit = false;
        }
    }
    Some(out)
}

fn integer(s: &str) -> Result<BigInt, String> {
    numeric(s)
        .and_then(|v| v.parse().ok())
        .ok_or_else(|| format!("invalid literal for int() with base 10: {s:?}"))
}

fn int_value(v: BigInt) -> Value {
    if let Ok(i) = i64::try_from(&v) {
        if i.unsigned_abs() < 1 << 53 {
            return json!(i);
        }
    }
    // JavaScript reconstructs large integers as BigInt. Python uses its native int.
    json!({"integer":v.to_string()})
}

fn float_value(s: &str) -> Result<Value, String> {
    let v: f64 = numeric(s)
        .and_then(|n| n.parse().ok())
        .ok_or_else(|| format!("could not convert string to float: {s:?}"))?;
    Ok(if v.is_finite() {
        json!(v)
    } else {
        json!({"float":if v.is_nan() { "NaN" } else if v.is_sign_positive() {"Infinity"} else {"-Infinity"}})
    })
}

fn timestamp(s: &str) -> Option<BigInt> {
    let s = s.trim_matches(ass::whitespace);
    let (h, rest) = s.split_once(':')?;
    let (m, rest) = rest.split_once(':')?;
    let (sec, sub) = rest.split_once('.')?;
    let pair = |s: &str| -> Option<u32> {
        let d = digits(s)?;
        if d.len() != 2 {
            return None;
        }
        d.parse().ok()
    };
    let (h, m, sec, cs) = (
        digits(h)?.parse::<BigInt>().ok()?,
        pair(m)?,
        pair(sec)?,
        pair(sub)?,
    );
    if m >= 60 || sec >= 60 {
        return None;
    }
    Some(h * 3_600_000 + m * 60_000 + sec * 1_000 + cs * 10)
}

fn style_defaults() -> Value {
    json!({"name":"Default","fontname":"Arial","fontsize":20,"bold":false,"italic":false,
           "scale_x":100,"scale_y":100,"spacing":0,"encoding":1,"align":2,"margin_l":10,
           "margin_r":10,"margin_v":10,"outline":2,"shadow":2})
}
fn event_defaults(comment: bool) -> Value {
    json!({"text":"","start_time":0,"end_time":0,"style":"Default","actor":"","layer":0,
           "margin_l":0,"margin_r":0,"margin_v":0,"effect":"","comment":comment})
}
fn attribute(style: bool, key: &str) -> &str {
    match (style, key) {
        (true, "scalex") => "scale_x",
        (true, "scaley") => "scale_y",
        (true, "alignment") => "align",
        (false, "start") => "start_time",
        (false, "end") => "end_time",
        (false, "name") => "actor",
        (_, "marginl") => "margin_l",
        (_, "marginr") => "margin_r",
        (_, "marginv") => "margin_v",
        (_, k) => k,
    }
}

fn columns(fields: &Map<String, Value>, style: bool, comment: bool) -> Result<Value, String> {
    let mut values = if style {
        style_defaults()
    } else {
        event_defaults(comment)
    };
    for (key, v) in fields {
        let key = key.to_lowercase();
        let name = attribute(style, &key);
        if values.get(name).is_none() {
            continue;
        }
        let raw = v.as_str().ok_or("invalid ASS field")?;
        values[name] = match name {
            "text" => v.clone(),
            "start_time" | "end_time" => {
                int_value(timestamp(raw).ok_or_else(|| format!("Invalid ASS timestamp: {raw:?}"))?)
            }
            "fontsize" | "scale_x" | "scale_y" | "spacing" | "outline" | "shadow" => {
                float_value(raw)?
            }
            "bold" | "italic" | "comment" => json!(integer(raw)? != BigInt::ZERO),
            "encoding" | "align" | "margin_l" | "margin_r" | "margin_v" | "layer" => {
                int_value(integer(raw)?)
            }
            _ => json!(raw.trim_matches(ass::whitespace)),
        };
    }
    if !style {
        values["comment"] = json!(comment);
    }
    Ok(values)
}

pub(crate) fn read(text: &str) -> Result<Value, String> {
    let mut doc = ass::document(text)?;
    let meta = doc["meta"].as_object_mut().unwrap();
    let coord = |key| -> Result<BigInt, String> {
        meta.get(key)
            .map_or(Ok(BigInt::ZERO), |v| integer(v.as_str().unwrap()))
    };
    let (mut x, mut y) = (coord("playresx")?, coord("playresy")?);
    if x == BigInt::ZERO && y == BigInt::ZERO {
        x = 384.into();
        y = 288.into();
    } else if x == BigInt::ZERO {
        x = if y == 1024.into() {
            1280.into()
        } else {
            (&y * BigInt::from(4)).div_floor(&3.into())
        };
    } else if y == BigInt::ZERO {
        y = if x == 1280.into() {
            1024.into()
        } else {
            (&x * BigInt::from(3)).div_floor(&4.into())
        };
    }
    meta.insert("res_x".into(), int_value(x));
    meta.insert("res_y".into(), int_value(y));
    for record in doc["records"].as_array_mut().unwrap() {
        if let Some(row) = record.as_array_mut() {
            let kind = row[0].as_str().unwrap();
            let values = columns(
                row[1].as_object().unwrap(),
                kind == "style",
                kind == "comment",
            )?;
            row.push(values);
        }
    }
    Ok(doc)
}

/// # Safety
/// ptr spans len UTF-8 bytes and out is writable. Free the status-prefixed
/// result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_document(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    ordered_pairs: u32,
) -> *mut u8 {
    ass::response(
        str::from_utf8(slice::from_raw_parts(ptr, len))
            .map_err(|e| e.to_string())
            .and_then(read)
            .map(|mut doc| {
                // JavaScript reorders numeric object properties. Ship raw columns as
                // entries when the host cannot retain their source order in a map.
                if ordered_pairs != 0 {
                    for row in doc["records"]
                        .as_array_mut()
                        .unwrap()
                        .iter_mut()
                        .filter_map(Value::as_array_mut)
                    {
                        let fields = std::mem::take(row[1].as_object_mut().unwrap());
                        row[1] = json!(fields.into_iter().collect::<Vec<_>>());
                    }
                }
                doc
            }),
        &mut *out,
    )
}

fn format_time(s: &str) -> Result<String, String> {
    let v = integer(s)?.max(BigInt::ZERO);
    let (h, rem) = v.div_rem(&3_600_000.into());
    let rem = u32::try_from(rem).unwrap();
    Ok(format!(
        "{h}:{:02}:{:02}.{:02}",
        rem / 60_000,
        rem / 1_000 % 60,
        rem / 10 % 100
    ))
}

/// # Safety
/// ptr spans len UTF-8 bytes, and out is writable. The result is a
/// status-prefixed string, released with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_ass_clock(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    format: u32,
) -> *mut u8 {
    let result = str::from_utf8(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|s| {
            if format != 0 {
                format_time(s)
            } else {
                timestamp(s)
                    .map(|n| n.to_string())
                    .ok_or_else(|| format!("Invalid ASS timestamp: {s:?}"))
            }
        });
    crate::shader::text_response(result, &mut *out)
}
