//! Reduce an exported ASS document to its source records for another compilation.
pub(crate) mod catalog;
pub(crate) mod select;

pub(crate) const GENERATED: &str = "kara:scene:v1:";
pub(crate) const SOURCE: &str = "karaoke:source:v1:";
pub(crate) const NATIVE_PAIR: &str = "kara native event follows";

pub(crate) fn owner_key(owner: &str) -> String {
    use std::fmt::Write;
    let mut key = String::new();
    for byte in owner.bytes() {
        if byte.is_ascii_alphanumeric() || b"-._~".contains(&byte) {
            key.push(byte as char);
        } else {
            write!(&mut key, "%{byte:02X}").unwrap();
        }
    }
    key
}

pub(crate) fn marker(marker: &str) -> Option<(String, String)> {
    let (id, effect) = marker.split_once(':')?;
    if id.is_empty() {
        return None;
    }
    Some((unquote(id), unquote(effect)))
}

fn unquote(text: &str) -> String {
    let mut data = Vec::with_capacity(text.len());
    let mut bytes = text.bytes();
    while let Some(b) = bytes.next() {
        if b == b'%' {
            let mut tail = bytes.clone();
            let pair = tail
                .next()
                .and_then(|a| (a as char).to_digit(16))
                .zip(tail.next().and_then(|b| (b as char).to_digit(16)));
            if let Some((a, b)) = pair {
                data.push((a * 16 + b) as u8);
                bytes = tail;
                continue;
            }
        }
        data.push(b);
    }
    String::from_utf8_lossy(&data).into_owned()
}

// 0 ordinary, 1 dialogue, 2 generated, 3 generated dialogue, 4 paired native marker.
pub(crate) fn retained(records: &[u8]) -> Result<Vec<u8>, &'static str> {
    let mut result = Vec::with_capacity(records.len());
    let mut pair = false;
    for &kind in records {
        if pair {
            if kind != 1 && kind != 3 {
                return Err("damaged native-event provenance marker");
            }
            pair = false;
            result.push(0);
        } else {
            pair = kind == 4;
            result.push(u8::from(kind < 2));
        }
    }
    if pair {
        return Err("native-event provenance marker has no following event");
    }
    Ok(result)
}

/// # Safety
/// records spans n kind bytes and size is writable. Free returned status-prefixed bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_retained_records(
    records: *const u8,
    n: usize,
    size: *mut usize,
) -> *mut u8 {
    let kinds = if n == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(records, n)
    };
    let bytes = match retained(kinds) {
        Ok(mut bits) => {
            bits.insert(0, 0);
            bits
        }
        Err(e) => {
            let mut data = vec![1];
            data.extend(e.as_bytes());
            data
        }
    };
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
