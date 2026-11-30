//! Additional plane records for extruded sides and authored shader paint.
use crate::{hook_index::Reader, records::Table};

pub(super) fn shaded_side(
    table: &mut Table,
    r: &mut Reader,
    local: u8,
) -> Result<i32, &'static str> {
    let uv = [r.u32()?, r.u32()?].map(|v| (v as f32).to_bits());
    let color = r.u32()?;
    let rgb = [24, 16, 8].map(|s| (((color >> s) & 255u32) as f32 / 255.).to_bits());
    Ok(table.add(
        &[uv[0], uv[1], rgb[0], rgb[1], rgb[2]],
        &[3 * local, 0, 0, 0, 0],
        false,
    )? as i32)
}

pub(super) fn shader(
    table: &mut Table,
    r: &mut Reader,
    kind: u32,
    local: u8,
) -> Result<i32, &'static str> {
    let program = r.u32()?;
    let n = r.u32()?;
    let mut parameters = Vec::new();
    for _ in 0..n {
        parameters.push(r.u32()?);
    }
    let data = if parameters.is_empty() {
        -1
    } else {
        table.add(&parameters, &[], false)? as i32
    };
    let fields = [
        (program as f32).to_bits(),
        (data as f32).to_bits(),
        r.u32()?,
        (kind as f32).to_bits(),
        r.u32()?,
    ];
    Ok(table.add(
        &fields,
        &[4 * local, if data >= 0 { local } else { 0 }, 0, 0, 0],
        false,
    )? as i32)
}
