//! Shared moving strip boundaries and per-mask colors in a fused scanline.
use crate::{
    gradient,
    hook_index::Reader,
    records::{plane_paint, Table},
};

type Result<T> = std::result::Result<T, &'static str>;

pub(crate) fn track(table: &mut Table, r: &mut Reader, local: u8) -> Result<u32> {
    let count = r.u32()?;
    let width = r.u32()?;
    if count == 0 || width < 4 {
        return Err("invalid scanline band dimensions");
    }
    let mut keys = vec![(count as f32).to_bits()];
    let mut tags = vec![0];
    for _ in 0..count {
        let time = r.u32()?;
        let mut bounds = Vec::new();
        for _ in 0..width {
            bounds.push(r.u32()?);
        }
        let id = table.add(&bounds, &[], false)?;
        keys.extend([time, (id as f32).to_bits()]);
        tags.extend([0, local]);
    }
    table.add(&keys, &tags, false)
}

pub(super) fn paint(
    table: &mut Table,
    r: &mut Reader,
    track: u32,
    kind: u32,
    paint_flags: u32,
) -> Result<i32> {
    let count = r.u32()?;
    let relative = r.u32()?;
    if count == 0 || relative > 1 {
        return Err("invalid scanline band paint");
    }
    let local = ((paint_flags >> 3) & 1) as u8;
    let mut result = [track, count, relative]
        .map(|v| (v as f32).to_bits())
        .to_vec();
    let mut tags = vec![local, 0, 0];
    for _ in 0..count {
        let color = r.u32()?;
        let face = r.time()?;
        let (axis, stops) = gradient::read(table, r)?;
        let id = plane_paint(
            table,
            color,
            kind,
            face,
            [stops, -1, -1, -1],
            paint_flags | axis,
        )?;
        result.extend([(id as f32).to_bits(), r.u32()?, r.u32()?]);
        tags.extend([local, 0, 0]);
    }
    Ok(table.add(&result, &tags, false)? as i32)
}
