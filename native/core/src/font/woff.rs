//! Decode WOFF 1.0 containers into standard SFNT bytes for rustybuzz and ttf-parser.
use std::borrow::Cow;

const WOFF_SIGNATURE: &[u8; 4] = b"wOFF";
const WOFF_HEADER_LEN: usize = 44;
const WOFF_ENTRY_LEN: usize = 20;
const SFNT_HEADER_LEN: usize = 12;
const SFNT_RECORD_LEN: usize = 16;
const MAX_SFNT_BYTES: usize = 128 * 1024 * 1024;

fn u16_be(bytes: &[u8], offset: usize) -> u16 {
    u16::from_be_bytes([bytes[offset], bytes[offset + 1]])
}

fn u32_be(bytes: &[u8], offset: usize) -> u32 {
    u32::from_be_bytes([
        bytes[offset],
        bytes[offset + 1],
        bytes[offset + 2],
        bytes[offset + 3],
    ])
}

pub(crate) fn decode_if_woff(data: &[u8]) -> Result<Cow<'_, [u8]>, &'static str> {
    if data.len() < 4 || &data[..4] != WOFF_SIGNATURE {
        return Ok(Cow::Borrowed(data));
    }
    decode(data).map(Cow::Owned)
}

pub(crate) fn decode(data: &[u8]) -> Result<Vec<u8>, &'static str> {
    if data.len() < WOFF_HEADER_LEN || &data[..4] != WOFF_SIGNATURE {
        return Err("invalid WOFF header");
    }
    let flavor = u32_be(data, 4);
    let declared_len = u32_be(data, 8) as usize;
    let num_tables = u16_be(data, 12) as usize;
    let total_sfnt = u32_be(data, 16) as usize;
    if num_tables == 0
        || declared_len > data.len()
        || total_sfnt > MAX_SFNT_BYTES
        || total_sfnt < SFNT_HEADER_LEN + num_tables * SFNT_RECORD_LEN
    {
        return Err("invalid WOFF table directory");
    }
    let dir_end = WOFF_HEADER_LEN
        .checked_add(num_tables * WOFF_ENTRY_LEN)
        .ok_or("invalid WOFF table count")?;
    if dir_end > data.len() {
        return Err("truncated WOFF table directory");
    }

    let mut out = Vec::with_capacity(total_sfnt);
    out.extend_from_slice(&flavor.to_be_bytes());
    out.extend_from_slice(&(num_tables as u16).to_be_bytes());
    let max_pow2 = 1u16 << (15 - (num_tables as u16).leading_zeros());
    let search_range = max_pow2 * 16;
    let entry_selector = (15 - (num_tables as u16).leading_zeros()) as u16;
    let range_shift = (num_tables as u16) * 16 - search_range;
    out.extend_from_slice(&search_range.to_be_bytes());
    out.extend_from_slice(&entry_selector.to_be_bytes());
    out.extend_from_slice(&range_shift.to_be_bytes());

    let records_start = out.len();
    out.resize(records_start + num_tables * SFNT_RECORD_LEN, 0);

    for i in 0..num_tables {
        let entry = WOFF_HEADER_LEN + i * WOFF_ENTRY_LEN;
        let tag = &data[entry..entry + 4];
        let offset = u32_be(data, entry + 4) as usize;
        let comp_len = u32_be(data, entry + 8) as usize;
        let orig_len = u32_be(data, entry + 12) as usize;
        let checksum = &data[entry + 16..entry + 20];

        let end = offset.checked_add(comp_len).ok_or("invalid WOFF table offset")?;
        if end > data.len() || comp_len > orig_len {
            return Err("invalid WOFF table bounds");
        }
        let table_offset = out.len();
        if table_offset.checked_add(orig_len).is_none_or(|n| n > MAX_SFNT_BYTES) {
            return Err("decompressed WOFF exceeds limit");
        }
        let raw = &data[offset..end];
        if comp_len == orig_len {
            out.extend_from_slice(raw);
        } else {
            let inflated = miniz_oxide::inflate::decompress_to_vec_zlib_with_limit(raw, orig_len)
                .map_err(|_| "corrupt WOFF zlib table")?;
            if inflated.len() != orig_len {
                return Err("WOFF table length mismatch");
            }
            out.extend_from_slice(&inflated);
        }
        let pad = (4 - (out.len() & 3)) & 3;
        out.resize(out.len() + pad, 0);

        let rec = records_start + i * SFNT_RECORD_LEN;
        out[rec..rec + 4].copy_from_slice(tag);
        out[rec + 4..rec + 8].copy_from_slice(checksum);
        out[rec + 8..rec + 12].copy_from_slice(&(table_offset as u32).to_be_bytes());
        out[rec + 12..rec + 16].copy_from_slice(&(orig_len as u32).to_be_bytes());
    }
    Ok(out)
}
