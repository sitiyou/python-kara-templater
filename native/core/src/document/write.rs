//! Compute canonical stable source IDs for parsed ASS event rows.
use super::{attribute, event_defaults, format_time};
use serde_json::{Map, Value};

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

fn scalar(value: &Value, clock: bool) -> Result<String, String> {
    let result = match value {
        Value::String(s) => s.clone(),
        Value::Bool(b) if clock => u8::from(*b).to_string(),
        Value::Bool(b) => if *b { "True" } else { "False" }.into(),
        Value::Number(n) if n.is_f64() => {
            let v = n.as_f64().unwrap();
            if v == 0. || (clock && v.abs() < 1.) {
                "0".into()
            } else if clock || v.fract() == 0. {
                format!("{:.0}", v.trunc())
            } else if v.abs() < 1e-4 {
                let sci = format!("{v:e}");
                let (mantissa, exp) = sci.split_once('e').unwrap();
                let exp = exp.parse::<i32>().unwrap();
                format!("{mantissa}e{exp:+03}")
            } else {
                n.to_string()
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

fn format_dialogue(fields: Vec<(String, String)>, values: Map<String, Value>) -> Result<String, String> {
    let comment = values
        .get("comment")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let mut out = String::from(if comment { "Comment: " } else { "Dialogue: " });
    let defaults = event_defaults(comment);
    let mut first = true;
    let mut column = |key: &str, raw: &str| -> Result<(), String> {
        if !first {
            out.push(',');
        }
        first = false;
        let key = key.to_lowercase();
        let attr = attribute(false, &key);
        if let Some(value) = values.get(attr).or_else(|| defaults.get(attr)) {
            out.push_str(&scalar(value, matches!(attr, "start_time" | "end_time"))?);
        } else {
            out.push_str(raw);
        }
        Ok(())
    };
    if fields.is_empty() {
        for &(key, raw) in EVENT {
            column(key, raw)?;
        }
    } else {
        for (key, raw) in fields {
            column(&key, &raw)?;
        }
    }
    Ok(out)
}

/// Identify the same ordered, canonical event that ASS documents represent.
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
    let text = format_dialogue(fields, values)?;
    use sha2::{Digest, Sha256};
    let hash = Sha256::digest(text.as_bytes());
    use std::fmt::Write;
    let mut id = String::from("ass:");
    for byte in &hash[..10] {
        write!(&mut id, "{byte:02x}").unwrap();
    }
    Ok(id)
}
