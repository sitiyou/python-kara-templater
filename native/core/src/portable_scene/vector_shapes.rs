//! Intern vector path/appearance combinations in first-use order for authored scenes.
use super::shapes::{Appearance, Shape, Side, Source};
use super::Result;
use crate::hook_index::Reader;
use std::{rc::Rc, str};

type Paint = [u8; 80];
const MAGIC: &[u8] = b"VSH1";


fn appearance(bytes: &Paint) -> Result<Appearance> {
    let mut r = Reader(bytes);
    let flags = r.u32()?;
    if flags & !63 != 0 || flags & 32 != 0 && flags & 16 == 0 {
        return Err("invalid vector shape flags");
    }
    let color = r.u32()?;
    let outline_color = r.u32()?;
    let shadow_color = r.u32()?;
    let side_color = r.u32()?;
    let back_color = r.u32()?;
    let border = r.time()?;
    let blur = r.time()?;
    let shadow = [r.time()?, r.time()?];
    let alpha = r.time()?;
    let offset = [r.time()?, r.time()?];
    Ok(Appearance {
        variable_blur: None,
        filled: flags & 1 != 0,
        scale_border: flags & 2 != 0,
        solid_backing: flags & 4 != 0,
        face_opacity: (flags & 8 != 0).then_some(alpha),
        side: (flags & 16 != 0).then_some(Side {
            offset,
            color: side_color,
            back_color: (flags & 32 != 0).then_some(back_color),
        }),
        color,
        outline_color,
        shadow_color,
        border,
        blur,
        shadow,
    })
}

pub(super) fn append(bytes: &[u8], shapes: &mut Vec<Rc<Shape>>) -> Result<()> {
    let mut r = Reader(bytes);
    if r.take(4)? != MAGIC {
        return Err("invalid vector shape table");
    }
    let mut paths = Vec::new();
    for _ in 0..r.u32()? {
        let n = r.u32()? as usize;
        paths.push(Rc::<str>::from(
            str::from_utf8(r.take(n)?).map_err(|_| "invalid vector path name")?,
        ));
    }
    let count = r.u32()? as usize;
    let records = r.take(count.checked_mul(80).ok_or("invalid appearance count")?)?;
    let paints: Vec<_> = records
        .chunks_exact(80)
        .map(|record| appearance(record.try_into().unwrap()).map(Rc::new))
        .collect::<Result<_>>()?;
    if !r.0.len().is_multiple_of(8) {
        return Err("invalid vector shape pairs");
    }
    while !r.0.is_empty() {
        let path = paths
            .get(r.u32()? as usize)
            .ok_or("invalid vector path index")?;
        let paint = paints
            .get(r.u32()? as usize)
            .ok_or("invalid vector appearance index")?;
        shapes.push(Rc::new(Shape {
            source: Source::Vector {
                shape: path.clone(),
            },
            paint: paint.clone(),
        }));
    }
    Ok(())
}






