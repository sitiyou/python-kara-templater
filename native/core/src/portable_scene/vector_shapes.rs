//! Intern vector path/appearance combinations in first-use order for authored scenes.
use super::shapes::{Appearance, Shape, Side, Source};
use super::Result;
use crate::hook_index::Reader;
use indexmap::IndexSet;
use serde::{Deserialize, Serialize};
use std::{rc::Rc, slice, str};

type Paint = [u8; 80];
const MAGIC: &[u8] = b"VSH1";

#[derive(Default)]
pub struct Catalog {
    paths: IndexSet<String>,
    paints: IndexSet<Paint>,
    shapes: IndexSet<[u32; 2]>,
}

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

fn encode(p: &Appearance) -> Paint {
    let offset = p.side.as_ref().map_or([0.; 2], |side| side.offset);
    let side = p.side.as_ref();
    let back = side.and_then(|s| s.back_color);
    let flags = u32::from(p.filled)
        | u32::from(p.scale_border) << 1
        | u32::from(p.solid_backing) << 2
        | u32::from(p.face_opacity.is_some()) << 3
        | u32::from(side.is_some()) << 4
        | u32::from(back.is_some()) << 5;
    let mut paint = [0; 80];
    for (out, x) in paint[..24].chunks_exact_mut(4).zip([
        flags,
        p.color,
        p.outline_color,
        p.shadow_color,
        side.map_or(0, |s| s.color),
        back.unwrap_or(0),
    ]) {
        out.copy_from_slice(&x.to_le_bytes());
    }
    for (out, x) in paint[24..].chunks_exact_mut(8).zip([
        p.border,
        p.blur,
        p.shadow[0],
        p.shadow[1],
        p.face_opacity.unwrap_or(1.),
        offset[0],
        offset[1],
    ]) {
        out.copy_from_slice(&x.to_le_bytes());
    }
    paint
}

#[derive(Serialize, Deserialize)]
struct Named<T> {
    shape: String,
    #[serde(flatten)]
    appearance: T,
}

impl Catalog {
    fn add(&mut self, name: &str, bytes: &Paint) -> Result<u32> {
        u32::try_from(name.len()).map_err(|_| "vector path name too long")?;
        let path = self
            .paths
            .get_index_of(name)
            .unwrap_or_else(|| self.paths.insert_full(name.into()).0);
        self.add_at(path, bytes)
    }

    fn add_at(&mut self, path: usize, bytes: &Paint) -> Result<u32> {
        let paint = if let Some(index) = self.paints.get_index_of(bytes) {
            index
        } else {
            appearance(bytes)?;
            self.paints.insert_full(*bytes).0
        };
        let pair = [
            u32::try_from(path).map_err(|_| "too many vector paths")?,
            u32::try_from(paint).map_err(|_| "too many vector appearances")?,
        ];
        u32::try_from(self.shapes.insert_full(pair).0).map_err(|_| "too many vector shapes")
    }

    fn snapshot(&self, named: bool) -> Vec<u8> {
        if !named {
            return self.pack();
        }
        let paints: Vec<_> = self.paints.iter().map(|b| appearance(b).unwrap()).collect();
        let shapes: Vec<_> = self
            .shapes
            .iter()
            .map(|&[path, paint]| Named {
                shape: self.paths[path as usize].clone(),
                appearance: &paints[paint as usize],
            })
            .collect();
        serde_json::to_vec(&shapes).expect("finite vector appearances")
    }

    fn pack(&self) -> Vec<u8> {
        let mut out = MAGIC.to_vec();
        out.extend((self.paths.len() as u32).to_le_bytes());
        for path in &self.paths {
            out.extend((path.len() as u32).to_le_bytes());
            out.extend(path.as_bytes());
        }
        out.extend((self.paints.len() as u32).to_le_bytes());
        for paint in &self.paints {
            out.extend(paint);
        }
        for pair in &self.shapes {
            for i in pair {
                out.extend(i.to_le_bytes());
            }
        }
        out
    }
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

#[no_mangle]
pub extern "C" fn kara_vector_shapes_new() -> *mut Catalog {
    Box::into_raw(Box::default())
}

/// # Safety
/// Release an owned catalog exactly once.
#[no_mangle]
pub unsafe extern "C" fn kara_vector_shapes_free(catalog: *mut Catalog) {
    drop(Box::from_raw(catalog));
}

/// # Safety
/// The catalog is exclusively borrowed. Input is one JSON vector shape. Release the status-prefixed result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_vector_shape_add_named(
    catalog: &mut Catalog,
    ptr: *const u8,
    len: usize,
    out: &mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Named<Appearance>>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|s| {
            catalog
                .add(&s.shape, &encode(&s.appearance))
                .map_err(String::from)
        });
    crate::ass::response(result, out)
}

/// # Safety
/// The catalog stays live for the call. Release the result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_vector_shapes_snapshot(
    catalog: &Catalog,
    named: bool,
    out: &mut usize,
) -> *mut u8 {
    let bytes = catalog.snapshot(named);
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()).cast()
}

fn build(
    records: &[[u8; 84]],
    draws: &mut [u8],
    indices: &mut [u32],
    named: bool,
) -> Result<Vec<u8>> {
    let mut catalog = Catalog::default();
    for (record, index) in records.iter().zip(indices.iter_mut()) {
        let path = u32::from_le_bytes(record[..4].try_into().unwrap()) as usize;
        // The authoring bridge registers geometry in first-use order.
        if path == catalog.paths.len() {
            catalog.paths.insert(path.to_string());
        } else if path > catalog.paths.len() {
            return Err("nonconsecutive authored vector path index");
        }
        *index = catalog.add_at(path, record[4..].try_into().unwrap())?;
    }
    super::shape_draws::remap_shapes(draws, indices)?;
    Ok(catalog.snapshot(named))
}

/// # Safety
/// records and indices each span count entries. The disjoint writable draw
/// stream is owned by the caller. Release the status-prefixed response with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_build_vector_shapes(
    records: *const [u8; 84],
    count: usize,
    draws: *mut u8,
    draw_bytes: usize,
    indices: *mut u32,
    named: bool,
    out: &mut usize,
) -> *mut u8 {
    let draws = if draw_bytes == 0 {
        &mut [][..]
    } else {
        slice::from_raw_parts_mut(draws, draw_bytes)
    };
    let indices = if count == 0 {
        &mut [][..]
    } else {
        slice::from_raw_parts_mut(indices, count)
    };
    let result = build(slice::from_raw_parts(records, count), draws, indices, named)
        .map(|data| [b"\0".as_slice(), &data].concat())
        .map_err(super::Error::from);
    super::response(result, out)
}
