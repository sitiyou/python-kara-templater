//! Row-aligned resources for hosts that upload the textures directly.
use super::{DATA_WIDTH, PackageError, Texture};
use serde_json::{json, Map, Value};

pub(crate) fn encode_reply(
    mask: &crate::atlas::Packed,
    data: &[u8],
    shader: &str,
    window: [f64; 2],
    parameters: Map<String, Value>,
) -> Result<Vec<u8>, PackageError> {
    let mask_size = mask.pixels.len();
    let data_size = Texture::data(data.len())?.bytes;
    let mut metadata = json!({
        "KARAMASK": [mask.width, mask_size / mask.width],
        "KARADATA": [DATA_WIDTH, data_size / (DATA_WIDTH * 16)],
        "time": {"version":1, "start":window[0], "end":window[1]},
    });
    if !parameters.is_empty() {
        metadata["parameters"] = Value::Object(parameters);
    }
    let metadata = metadata.to_string();
    let (_, fragment) = shader
        .split_once("//!BIND KARADATA\n")
        .expect("scene shader bindings");
    // Align the float texture for a direct Float32Array view in the browser.
    // The JSON reader accepts whitespace at the end of the metadata segment.
    let text_size = metadata.len() + fragment.len();
    let padding = text_size.next_multiple_of(4) - text_size;
    let metadata_size = metadata.len() + padding;
    let mut bytes = Vec::with_capacity(13 + metadata_size + fragment.len() + mask_size + data_size);
    bytes.push(0);
    for size in [metadata_size, fragment.len(), mask_size] {
        bytes.extend(
            u32::try_from(size)
                .map_err(|_| PackageError::Write)?
                .to_le_bytes(),
        );
    }
    bytes.extend(metadata.as_bytes());
    bytes.resize(bytes.len() + padding, b' ');
    bytes.extend(fragment.as_bytes());
    bytes.extend(&mask.pixels);
    let end_mask = bytes.len();
    bytes.extend(data);
    bytes.resize(end_mask + data_size, 0);
    Ok(bytes)
}
