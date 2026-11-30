//! Row-aligned resources for hosts that upload the textures directly.
use super::{PackageError, Texture};
use serde_json::{json, Map, Value};

pub(crate) fn encode_reply(
    mask: &[u8],
    data: &[u8],
    shader: &str,
    window: [f64; 2],
    parameters: Map<String, Value>,
) -> Result<Vec<u8>, PackageError> {
    let mask_size = Texture::new(true, mask.len())
        .ok_or(PackageError::Texture("mask exceeds texture capacity"))?
        .bytes;
    let data_size = Texture::new(false, data.len())
        .ok_or(PackageError::Texture("records exceed texture capacity"))?
        .bytes;
    let mut metadata = json!({
        "KARAMASK": [2048, mask_size / 2048],
        "KARADATA": [2048, data_size / (2048 * 16)],
        "time": {"version":1, "start":window[0], "end":window[1]},
    });
    if !parameters.is_empty() {
        metadata["parameters"] = Value::Object(parameters);
    }
    let metadata = metadata.to_string();
    let (_, fragment) = shader
        .split_once("//!BIND KARADATA\n")
        .expect("scene shader bindings");
    let mut bytes =
        Vec::with_capacity(13 + metadata.len() + fragment.len() + mask_size + data_size);
    bytes.push(0);
    for size in [metadata.len(), fragment.len(), mask_size] {
        bytes.extend(
            u32::try_from(size)
                .map_err(|_| PackageError::Write)?
                .to_le_bytes(),
        );
    }
    bytes.extend(metadata.as_bytes());
    bytes.extend(fragment.as_bytes());
    let end_mask = bytes.len() + mask_size;
    bytes.extend(mask);
    bytes.resize(end_mask, 0);
    bytes.extend(data);
    bytes.resize(end_mask + data_size, 0);
    Ok(bytes)
}
