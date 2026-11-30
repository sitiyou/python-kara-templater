//! Serialize ordered ASS records after edits, including fields outside the standard schema.
mod events;
mod rectangle;
mod visual;
use super::{attribute, event_defaults, format_time, integer, style_defaults};
use serde::Deserialize;
use serde_json::{Map, Value};
use std::{collections::HashSet, slice};

const STYLE: &[(&str, &str)] = &[
    ("Name", "Default"),
    ("Fontname", "Arial"),
    ("Fontsize", "20"),
    ("PrimaryColour", "&H00FFFFFF"),
    ("SecondaryColour", "&H000000FF"),
    ("OutlineColour", "&H00000000"),
    ("BackColour", "&H00000000"),
    ("Bold", "0"),
    ("Italic", "0"),
    ("Underline", "0"),
    ("StrikeOut", "0"),
    ("ScaleX", "100"),
    ("ScaleY", "100"),
    ("Spacing", "0"),
    ("Angle", "0"),
    ("BorderStyle", "1"),
    ("Outline", "2"),
    ("Shadow", "2"),
    ("Alignment", "2"),
    ("MarginL", "10"),
    ("MarginR", "10"),
    ("MarginV", "10"),
    ("Encoding", "1"),
];
const EVENT: &[(&str, &str)] = &[
    ("Layer", ""),
    ("Start", ""),
    ("End", ""),
    ("Style", ""),
    ("Name", ""),
    ("MarginL", ""),
    ("MarginR", ""),
    ("MarginV", ""),
    ("Effect", ""),
    ("Text", ""),
];

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Kind {
    Style,
    Dialogue,
    Comment,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Record {
    Raw(String),
    Typed(Kind, Vec<(String, String)>, Map<String, Value>),
}

fn scalar(value: &Value, style: bool, clock: bool) -> Result<String, String> {
    let result = match value {
        Value::String(s) => s.clone(),
        Value::Bool(b) if style => if *b { "-1" } else { "0" }.into(),
        Value::Bool(b) if clock => u8::from(*b).to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.into(),
        Value::Number(n) if n.is_f64() => {
            let v = n.as_f64().unwrap();
            if v == 0. || (clock && v.abs() < 1.) {
                "0".into()
            } else if clock || v.fract() == 0. {
                format!("{:.0}", v.trunc())
            } else {
                // Python's shortest float spelling uses scientific notation below 1e-4.
                if v.abs() < 1e-4 {
                    let sci = format!("{v:e}");
                    let (mantissa, exp) = sci.split_once('e').unwrap();
                    let exp = exp.parse::<i32>().unwrap();
                    format!("{mantissa}e{exp:+03}")
                } else {
                    n.to_string()
                }
            }
        }
        Value::Number(n) => n.to_string(),
        _ => return Err("expected a scalar ASS field".into()),
    };
    if clock {
        format_time(&result)
    } else {
        Ok(result)
    }
}

impl Record {
    fn write(self, out: &mut String) -> Result<(), String> {
        let (kind, fields, values) = match self {
            Self::Raw(text) => {
                out.push_str(&text);
                return Ok(());
            }
            Self::Typed(kind, fields, values) => (kind, fields, values),
        };
        let style = matches!(kind, Kind::Style);
        let comment = values
            .get("comment")
            .and_then(Value::as_bool)
            .unwrap_or(matches!(kind, Kind::Comment));
        out.push_str(if style {
            "Style: "
        } else if comment {
            "Comment: "
        } else {
            "Dialogue: "
        });
        let defaults = if style {
            style_defaults()
        } else {
            event_defaults(comment)
        };
        let mut first = true;
        let mut column = |key: &str, raw: &str| -> Result<(), String> {
            if !first {
                out.push(',');
            }
            first = false;
            let key = key.to_lowercase();
            let attr = attribute(style, &key);
            if let Some(value) = values.get(attr).or_else(|| defaults.get(attr)) {
                out.push_str(&scalar(
                    value,
                    style,
                    !style && matches!(attr, "start_time" | "end_time"),
                )?);
            } else {
                out.push_str(raw);
            }
            Ok(())
        };
        if fields.is_empty() {
            for &(key, raw) in if style { STYLE } else { EVENT } {
                column(key, raw)?;
            }
        } else {
            for (key, raw) in fields {
                column(&key, &raw)?;
            }
        }
        Ok(())
    }
}

fn digest(record: Record) -> Result<String, String> {
    use sha2::{Digest, Sha256};
    let mut text = String::new();
    record.write(&mut text)?;
    let hash = Sha256::digest(text.as_bytes());
    use std::fmt::Write;
    let mut id = String::from("ass:");
    for byte in &hash[..10] {
        write!(&mut id, "{byte:02x}").unwrap();
    }
    Ok(id)
}

/// Identify the same ordered, canonical event that the editable Document serializes.
pub(super) fn read_id(row: &Value) -> Result<String, String> {
    let fields = row[1]
        .as_object()
        .ok_or("missing ASS columns")?
        .iter()
        .map(|(name, v)| {
            Ok((
                name.clone(),
                v.as_str().ok_or("invalid ASS column")?.to_owned(),
            ))
        })
        .collect::<Result<_, String>>()?;
    let mut values = row[2].as_object().ok_or("missing ASS fields")?.clone();
    for v in values.values_mut() {
        if let Some(s) = v
            .get("integer")
            .or_else(|| v.get("float"))
            .and_then(Value::as_str)
        {
            *v = Value::String(s.into());
        }
    }
    digest(Record::Typed(Kind::Dialogue, fields, values))
}

fn format(columns: &[(&str, &str)]) -> String {
    columns
        .iter()
        .map(|&(name, _)| name)
        .collect::<Vec<_>>()
        .join(", ")
}

#[derive(Deserialize)]
#[serde(tag = "operation", rename_all = "camelCase")]
enum Request {
    Formats,
    SourceIds {
        records: Vec<(usize, Option<String>, Option<Record>)>,
    },
    EventInsertion {
        raw: Vec<Option<String>>,
    },
    PeakEvents {
        intervals: Vec<[events::Clock; 2]>,
    },
    Visual {
        event: Box<visual::Event>,
    },
    Tween {
        tween: visual::Tween,
    },
    Rectangle {
        plan: rectangle::Plan,
    },
    Create {
        dimensions: [String; 2],
        records: Vec<Record>,
    },
    Serialize {
        records: Vec<Record>,
        newline: bool,
    },
}

fn create([width, height]: [String; 2], mut styles: Vec<Record>) -> Result<String, String> {
    for value in [&width, &height] {
        if !integer(value).is_ok_and(|n| n > 0.into()) {
            return Err("document dimensions must be positive integers".into());
        }
    }
    if styles.is_empty() {
        styles.push(Record::Typed(Kind::Style, Vec::new(), Map::new()));
    }
    let mut names = HashSet::new();
    let mut out = format!("[Script Info]\nScriptType: v4.00+\nYCbCr Matrix: None\nPlayResX: {width}\nPlayResY: {height}\nScaledBorderAndShadow: yes\nWrapStyle: 2\n[V4+ Styles]\nFormat: {}\n", format(STYLE));
    for style in styles {
        if let Record::Typed(kind, _, values) = &style {
            if !matches!(kind, Kind::Style) {
                return Err("expected a document style".into());
            }
            let name = values
                .get("name")
                .and_then(Value::as_str)
                .unwrap_or("Default");
            if !names.insert(name.to_owned()) {
                return Err("duplicate document style names".into());
            }
        }
        style.write(&mut out)?;
        out.push('\n');
    }
    out.push_str("[Events]\nFormat: ");
    out.push_str(&format(EVENT));
    out.push('\n');
    Ok(out)
}

fn write(input: &[u8]) -> Result<String, String> {
    let request: Request = serde_json::from_slice(input).map_err(|e| e.to_string())?;
    match request {
        Request::EventInsertion { raw } => Ok(events::insert(&raw)?.to_string()),
        Request::PeakEvents { intervals } => Ok(events::peak(intervals)?.to_string()),
        Request::SourceIds { records } => {
            let mut identities = crate::source_records::catalog::Identities::default();
            let ids: Vec<_> = records
                .into_iter()
                .map(|(index, marked, record)| {
                    identities.assign(index, marked, || {
                        digest(record.ok_or("missing source event")?)
                    })
                })
                .collect::<Result<_, _>>()?;
            serde_json::to_string(&ids).map_err(|e| e.to_string())
        }
        Request::Formats => Ok(format!("{}\n{}", format(STYLE), format(EVENT))),
        Request::Visual { event } => event.format(),
        Request::Tween { tween } => tween.format(),
        Request::Rectangle { plan } => plan.format(),
        Request::Create {
            dimensions,
            records,
        } => create(dimensions, records),
        Request::Serialize { records, newline } => {
            let mut out = String::new();
            for (i, record) in records.into_iter().enumerate() {
                if i > 0 {
                    out.push('\n');
                }
                record.write(&mut out)?;
            }
            if newline {
                out.push('\n');
            }
            Ok(out)
        }
    }
}

/// # Safety
/// The input spans len JSON bytes and out is writable. Free returned bytes with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_serialize_ass(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    crate::shader::text_response(write(slice::from_raw_parts(ptr, len)), &mut *out)
}
