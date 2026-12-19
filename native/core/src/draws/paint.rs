//! Additional plane records for extruded sides and authored shader paint.
use crate::{
    hook_index::Reader,
    records::{MASK_UV, Table},
};

pub(super) fn shaded_side(table: &mut Table, r: &mut Reader) -> Result<i32, &'static str> {
    let uv = [r.u32()?, r.u32()?].map(|v| (v as f32).to_bits());
    let [red, green, blue, alpha] = crate::records::color_words(r.u32()?);
    Ok(table.add(
        &[uv[0], uv[1], red, green, blue, alpha],
        &[MASK_UV, 0, 0, 0, 0, 0],
        false,
    )? as i32)
}

fn parameters(table: &mut Table, r: &mut Reader) -> Result<i32, &'static str> {
    let n = r.u32()?;
    let mut parameters = Vec::new();
    for _ in 0..n {
        parameters.push(r.u32()?);
    }
    // Only tagged parameter pairs reference coverage. Authored parameters
    // can have exactly the same bits as a temporary mask index.
    let mut tags = Vec::new();
    for _ in 0..r.u32()? {
        let offset = r.u32()? as usize;
        if offset + 1 >= parameters.len() {
            return Err("invalid paint mask offset");
        }
        tags.resize(parameters.len(), 0);
        tags[offset] = MASK_UV;
    }
    if parameters.is_empty() {
        Ok(-1)
    } else {
        Ok(table.add(&parameters, &tags, false)? as i32)
    }
}

pub(super) fn shader(
    table: &mut Table,
    r: &mut Reader,
    kind: u32,
    local: u8,
    combined: bool,
) -> Result<i32, &'static str> {
    let program = r.u32()?;
    let data = parameters(table, r)?;
    // Keep the contour grid or peel timeline shared across blur planes.
    let next = if combined { parameters(table, r)? } else { -1 };
    let fields = [
        (program as f32).to_bits(),
        (data as f32).to_bits(),
        r.u32()?,
        (kind as f32).to_bits(),
        r.u32()?,
        (next as f32).to_bits(),
    ];
    let tags = [4 * local, if data >= 0 { local } else { 0 }, 0, 0, 0, local];
    let len = 5 + usize::from(combined);
    Ok(table.add(&fields[..len], &tags[..len], false)? as i32)
}
