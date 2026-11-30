//! Resolve each rule against distinct target clocks, then share the ordered
//! clip lists of the body face, outline, glow and other paint aliases.
use super::{clock, FitWindow, Reader, Result};
use std::collections::HashMap;

pub(super) fn bind(bytes: &[u8]) -> Result<Vec<u8>> {
    let mut r = Reader(bytes);
    let context = FitWindow::read(&mut r)?;
    let n = r.u32()? as usize;
    let records = r.take(n.checked_mul(24).ok_or("invalid row size")?)?;
    let mut lists = vec![Vec::<u32>::new(); n];
    let mut out = Vec::new();
    let mut clip_count = 0u32;
    while !r.0.is_empty() {
        let fit = context.rule(&mut r)?;
        let count = r.u32()? as usize;
        let ids = r.take(count.checked_mul(4).ok_or("invalid alias count")?)?;
        let Some(fit) = fit else {
            out.extend(0u32.to_le_bytes());
            continue;
        };
        out.extend((1 + u32::from(fit.hold)).to_le_bytes());
        out.extend(fit.prefix.to_le_bytes());
        let mut seen = HashMap::new();
        let mut clips = Vec::new();
        for id in ids.chunks_exact(4) {
            let id = u32::from_le_bytes(id.try_into().unwrap()) as usize;
            let start = id.checked_mul(24).ok_or("invalid row target")?;
            let clock = clock(&mut Reader(
                records.get(start..).ok_or("invalid row target")?,
            ))?;
            let index = *seen.entry(super::clock_key(clock)).or_insert_with(|| {
                let offset = clips.len();
                clips.push(fit.position(clock));
                offset
            });
            lists[id].push(
                clip_count
                    .checked_add(index as u32)
                    .ok_or("too many lyric clips")?,
            );
        }
        let size = u32::try_from(clips.len()).map_err(|_| "too many lyric clips")?;
        clip_count = clip_count.checked_add(size).ok_or("too many lyric clips")?;
        out.extend(size.to_le_bytes());
        for [start, duration] in clips {
            out.extend(start.to_le_bytes());
            out.extend(duration.to_le_bytes());
        }
    }
    let mut timelines = HashMap::new();
    let mut defs = Vec::new();
    let mut indices = Vec::with_capacity(n * 4);
    for ids in &lists {
        let next = timelines.len() as u32;
        let slot = *timelines.entry(ids).or_insert_with(|| {
            defs.extend((ids.len() as u32).to_le_bytes());
            defs.extend(ids.iter().flat_map(|i| i.to_le_bytes()));
            next
        });
        indices.extend(slot.to_le_bytes());
    }
    out.extend((timelines.len() as u32).to_le_bytes());
    out.extend(defs);
    out.extend(indices);
    Ok(out)
}
