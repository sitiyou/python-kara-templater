//! Link independently lowered scenes before visibility selection and atlas allocation.
use super::{planned_row, read_scene, shapes::Source, Draw, Error, Font, Scene};
use crate::{hook_index::Reader, path::Contour};
use std::{
    borrow::Cow,
    cmp::Reverse,
    collections::{BTreeMap, BinaryHeap, HashMap},
    rc::Rc,
};

type Part<'a> = (Scene, Cow<'a, [u8]>, Vec<(i64, u32)>);
type Result<T> = std::result::Result<T, Error>;
const MAGIC: &[u8] = b"KFR1";

const APPEND: u32 = u32::MAX;
const POSITIONS: u32 = APPEND - 1;
const LAYERED: u32 = APPEND - 2;

enum Order<'a> {
    Append,
    Explicit(&'a [u8]),
    Positions(Vec<&'a [u8]>),
    Layered(Vec<Option<&'a [u8]>>),
}

fn records<'a>(reader: &mut Reader<'a>, count: u32) -> Result<&'a [u8]> {
    let length = (count as usize)
        .checked_mul(4)
        .ok_or("fragment order too long")?;
    Ok(reader.take(length)?)
}

fn layered_records<'a>(reader: &mut Reader<'a>, count: u32) -> Result<&'a [u8]> {
    let length = (count as usize)
        .checked_mul(12)
        .ok_or("fragment order too long")?;
    Ok(reader.take(length)?)
}

fn indices(bytes: &[u8]) -> impl ExactSizeIterator<Item = u32> + '_ {
    bytes
        .chunks_exact(4)
        .map(|r| u32::from_le_bytes(r.try_into().unwrap()))
}

fn layer_keys(bytes: &[u8]) -> Vec<(i64, u32)> {
    bytes
        .chunks_exact(12)
        .map(|r| {
            (
                i64::from_le_bytes(r[..8].try_into().unwrap()),
                u32::from_le_bytes(r[8..12].try_into().unwrap()),
            )
        })
        .collect()
}

enum Job<'a> {
    Read(&'a [u8]),
    Join(usize, Order<'a>),
}

pub(super) fn read<'a>(bytes: &'a [u8], fonts: &[&Font]) -> Result<(Scene, Cow<'a, [u8]>)> {
    let local = |data: &'a [u8]| -> Result<Part<'a>> {
        if data.starts_with(planned_row::MAGIC) {
            return planned_row::read(data);
        }
        read_scene(data, fonts).map(|(scene, masks)| (scene, Cow::Borrowed(masks), Vec::new()))
    };
    if !bytes.starts_with(MAGIC) {
        let (scene, masks, _) = local(bytes)?;
        return Ok((scene, masks));
    }
    let mut jobs = vec![Job::Read(bytes)];
    let mut parts = Vec::new();
    while let Some(job) = jobs.pop() {
        match job {
            Job::Read(data) => {
                let Some(envelope) = data.strip_prefix(MAGIC) else {
                    parts.push(local(data)?);
                    continue;
                };
                let mut reader = Reader(envelope);
                let count = reader.u32()? as usize;
                let ordered = reader.u32()?;
                if count == 0 || count > reader.0.len() / 4 {
                    return Err("invalid fragment count".into());
                }
                let mut children = Vec::with_capacity(count);
                for _ in 0..count {
                    let length = reader.u32()? as usize;
                    children.push(Job::Read(reader.take(length)?));
                }
                let order = match ordered {
                    APPEND => Order::Append,
                    POSITIONS => {
                        let mut positions = Vec::with_capacity(count);
                        for _ in 0..count {
                            let n = reader.u32()?;
                            positions.push(records(&mut reader, n)?);
                        }
                        Order::Positions(positions)
                    }
                    LAYERED => {
                        let mut keys = Vec::with_capacity(count);
                        for _ in 0..count {
                            let n = reader.u32()?;
                            if n == u32::MAX {
                                keys.push(None);
                            } else {
                                keys.push(Some(layered_records(&mut reader, n)?));
                            }
                        }
                        Order::Layered(keys)
                    }
                    n => Order::Explicit(records(&mut reader, n)?),
                };
                if !reader.0.is_empty() {
                    return Err("trailing fragment bytes".into());
                }
                if count != 1 || !matches!(order, Order::Append) {
                    jobs.push(Job::Join(count, order));
                }
                jobs.extend(children.into_iter().rev());
            }
            Job::Join(count, order) => {
                let sources = parts.split_off(parts.len() - count);
                parts.push(join(sources, order)?);
            }
        }
    }
    let (scene, masks, _) = parts.pop().unwrap();
    Ok((scene, masks))
}

fn bind_paths(
    draws: &mut [Draw],
    paths: BTreeMap<String, Vec<Contour>>,
    geometry: &mut HashMap<Vec<u8>, Rc<Vec<Contour>>>,
) -> Result<()> {
    let mut local = HashMap::new();
    for (name, path) in paths {
        let shared = geometry
            .entry(crate::path::encode(&path))
            .or_insert_with(|| Rc::new(path));
        local.insert(name, shared.clone());
    }
    // Keep original shapes alive while their addresses identify shared definitions.
    let mut resolved = HashMap::new();
    for shape in draws.iter().filter_map(|d| d.shape.as_ref()) {
        if let Source::Vector { shape: name } = &shape.source {
            if let std::collections::hash_map::Entry::Vacant(e) = resolved.entry(Rc::as_ptr(shape))
            {
                let path = local
                    .get(name.as_ref())
                    .ok_or_else(|| Error::Message(format!("unknown vector path: {name}")))?;
                let mut value = (**shape).clone();
                value.source = Source::Guide(path.clone());
                e.insert(Rc::new(value));
            }
        }
    }
    for draw in draws {
        if let Some(value) = draw
            .shape
            .as_ref()
            .and_then(|s| resolved.get(&Rc::as_ptr(s)))
        {
            draw.shape = Some(value.clone());
        }
    }
    Ok(())
}

fn join<'a>(parts: Vec<Part<'a>>, order: Order) -> Result<Part<'a>> {
    let mut settings: Option<Scene> = None;
    let mut pixels = Vec::new();
    let mut geometry = HashMap::new();
    let mut streams = Vec::with_capacity(parts.len());
    let mut own_keys = Vec::with_capacity(parts.len());
    let mut total = 0usize;
    for (mut scene, masks, part_keys) in parts {
        if let Some(root) = &settings {
            if root.width != scene.width || root.height != scene.height {
                return Err("fragment canvas dimensions differ".into());
            }
        }
        bind_paths(
            &mut scene.draws,
            std::mem::take(&mut scene.paths),
            &mut geometry,
        )?;
        let keys: Rc<[[f64; 2]]> = std::mem::take(&mut scene.paint_keys).into();
        for draw in &mut scene.draws {
            if !draw.materials.is_empty() && draw.local_paint_keys.is_none() {
                draw.local_paint_keys = Some(keys.clone());
            }
            for plane in draw.planes.iter_mut().filter(|plane| !plane.solid) {
                if plane
                    .offset
                    .checked_add(plane.length)
                    .is_none_or(|end| end > masks.len())
                {
                    return Err("invalid fragment mask offset".into());
                }
                plane.offset = pixels
                    .len()
                    .checked_add(plane.offset)
                    .ok_or("invalid fragment mask offset")?;
            }
        }
        pixels.extend_from_slice(&masks);
        total = total
            .checked_add(scene.draws.len())
            .ok_or("too many fragment draws")?;
        streams.push(std::mem::take(&mut scene.draws).into_iter());
        own_keys.push(part_keys);
        if let Some(root) = &mut settings {
            super::composition::merge_programs(&mut root.materials, scene.materials, "material")?;
            super::composition::merge_programs(&mut root.motions, scene.motions, "motion")?;
        } else {
            settings = Some(scene);
        }
    }
    let mut scene = settings.unwrap();
    scene.draws.reserve(total);
    let mut merged_keys = Vec::new();
    match order {
        Order::Explicit(order) => {
            if order.len() / 4 != total {
                return Err("fragment order must consume every draw".into());
            }
            for index in indices(order) {
                let draw = streams
                    .get_mut(index as usize)
                    .and_then(Iterator::next)
                    .ok_or("invalid fragment draw order")?;
                scene.draws.push(draw);
            }
        }
        Order::Append => scene.draws.extend(streams.into_iter().flatten()),
        Order::Positions(tables) => {
            let mut queue = BinaryHeap::new();
            let mut positions: Vec<_> = tables.into_iter().map(indices).collect();
            for (source, (ranks, draws)) in positions.iter_mut().zip(&streams).enumerate() {
                if ranks.len() != draws.len() {
                    return Err("fragment positions must cover every expanded draw".into());
                }
                if let Some(first) = ranks.next() {
                    queue.push(Reverse((first, source)));
                }
            }
            while let Some(Reverse((rank, source))) = queue.pop() {
                scene.draws.push(streams[source].next().unwrap());
                if let Some(next) = positions[source].next() {
                    if next < rank {
                        return Err("fragment positions must be nondecreasing".into());
                    }
                    queue.push(Reverse((next, source)));
                }
            }
        }
        Order::Layered(tables) => {
            let mut queue = BinaryHeap::new();
            let mut key_iters: Vec<_> = tables
                .into_iter()
                .zip(own_keys)
                .map(|(explicit, own)| match explicit {
                    Some(bytes) => layer_keys(bytes).into_iter(),
                    None => own.into_iter(),
                })
                .collect();
            for (source, (keys, draws)) in key_iters.iter_mut().zip(&streams).enumerate() {
                if keys.len() != draws.len() {
                    return Err("fragment layer keys must cover every expanded draw".into());
                }
                if let Some(first) = keys.next() {
                    queue.push(Reverse((first, source)));
                }
            }
            merged_keys.reserve(total);
            while let Some(Reverse((key, source))) = queue.pop() {
                scene.draws.push(streams[source].next().unwrap());
                merged_keys.push(key);
                if let Some(next) = key_iters[source].next() {
                    if next < key {
                        return Err("fragment layer keys must be nondecreasing".into());
                    }
                    queue.push(Reverse((next, source)));
                }
            }
        }
    }
    Ok((scene, Cow::Owned(pixels), merged_keys))
}
