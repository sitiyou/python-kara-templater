//! Bind motions and shared coverage planes in canonical texture order.
use super::{bands, batches, command_records_into, paint, word, FixedStroke, Reader, Result};
use crate::{
    clips, motion_records,
    records::{FxBuildHasher, Table},
};
use std::collections::HashMap;

fn real(r: &mut Reader) -> Result<f64> {
    r.time().map_err(|_| "nonfinite or truncated resolved draw")
}
fn scalar(v: f64) -> u32 {
    (v as f32).to_bits()
}

pub(crate) struct Header {
    order: u32,
    clipping: clips::Resolved,
    inherited: i32,
}
pub(crate) struct Span<'a> {
    pub window: [f64; 2],
    pub matrix: [f64; 6],
    pub opacity: f64,
    pub face: f64,
    pub motion: &'a [u8],
    pub envelope: &'a [u8],
}
pub(crate) struct PlaneSet {
    geometry: Vec<u8>,
    descriptors: Vec<u8>,
    mode: i32,
}
pub(crate) struct SpanBuilder {
    flags: u32,
    grid: [u8; 12],
    layouts: HashMap<Vec<u8>, Vec<u8>, FxBuildHasher>,
    layout_bytes: usize,
    stroke_records: Vec<Option<u32>>,
    geometry_buf: Vec<u8>,
    desc_buf: Vec<u8>,
    rect_buf: Vec<u8>,
    cmd_buf: Vec<u8>,
    addr_buf: Vec<u32>,
    pub spans: Vec<u8>,
}
impl SpanBuilder {
    pub fn new(flags: u32, grid: [u8; 12]) -> Self {
        Self {
            flags,
            grid,
            layouts: HashMap::default(),
            layout_bytes: 0,
            stroke_records: Vec::new(),
            geometry_buf: Vec::new(),
            desc_buf: Vec::new(),
            rect_buf: Vec::new(),
            cmd_buf: Vec::new(),
            addr_buf: Vec::new(),
            spans: vec![0],
        }
    }
    pub fn header(&self, table: &mut Table, r: &mut Reader) -> Result<Header> {
        let flags = self.flags;
        let local = flags & 1;
        let order = r.u32()?;
        if order > i32::MAX as u32 {
            return Err("invalid draw order");
        }
        let clipping = if flags & 16 != 0 {
            crate::clips::read(table, r, local as u8)?
        } else {
            crate::clips::Resolved::default()
        };
        let inherited = if flags & 512 != 0 {
            crate::clips::ancestors(table, r, local as u8)?
        } else {
            -1
        };

        Ok(Header {
            order,
            clipping,
            inherited,
        })
    }

    fn planes(
        &mut self,
        table: &mut Table,
        r: &mut Reader,
        strokes: &[FixedStroke],
        clipping: &clips::Resolved,
        face: f64,
    ) -> Result<PlaneSet> {
        let flags = self.flags;
        let local = flags & 1;
        let paint_flags = (local << 3) | (flags & 4);
        let mode = if flags & 128 != 0 { r.u32()? as i32 } else { 0 };
        if !(-1..=1).contains(&mode) {
            return Err("invalid alternate mask mode");
        }
        self.stroke_records.resize(strokes.len(), None);
        let mut geometry = Vec::new();
        let mut descriptors = Vec::new();
        for _ in 0..r.u32()? {
            let variant = if flags & 128 != 0 { r.u32()? } else { 0 };
            geometry.extend(variant.to_le_bytes());
            let mut geom = [0; 7];
            let mut rect = [0.; 4];
            for v in &mut rect {
                *v = real(r)?;
            }
            geom[..4].copy_from_slice(&rect.map(scalar));
            if flags & 16 != 0 {
                rect[1] = real(r)?;
                rect[3] = real(r)?;
            }
            for v in rect {
                geometry.extend(v.to_le_bytes());
            }
            for f in &mut geom[4..6] {
                let uv = r.u32()?;
                *f = scalar(if uv == u32::MAX { -1. } else { uv as f64 });
            }
            geom[6] = scalar(-1.);
            let color = r.u32()?;
            let kind = r.u32()?;
            if kind > 3 {
                return Err("invalid painted mask kind");
            }
            let fixed = if flags & 64 == 0 {
                None
            } else {
                let id = r.u32()?;
                if id == u32::MAX {
                    None
                } else {
                    Some((
                        id as usize,
                        strokes.get(id as usize).ok_or("invalid stroke geometry")?,
                    ))
                }
            };
            geometry.extend(
                fixed
                    .map_or(0., |(_, s)| s.radius + 4. * s.sigma + 1.)
                    .to_le_bytes(),
            );
            let band = if let Some(track) = clipping.band {
                bands::paint(table, r, track, kind, paint_flags)?
            } else {
                -1
            };
            let (gradient_flags, mut stops) = if flags & 32 != 0 {
                crate::gradient::read(table, r)?
            } else {
                (0, -1)
            };
            let extra = if flags & 1024 != 0 { r.u32()? } else { 0 };
            if extra > 3 {
                return Err("invalid plane paint features");
            }
            if extra & 1 != 0 {
                stops = paint::shaded_side(table, r, local as u8)?;
            }
            let feather = if flags & 256 != 0 && r.u32()? != 0 {
                crate::gradient::wipe_paint(table, r, local as u8)?
            } else {
                -1
            };
            if let Some((id, stroke)) = fixed {
                let addr = match self.stroke_records[id] {
                    Some(addr) => addr,
                    None => {
                        let addr = stroke.record(table, local as u8)?;
                        self.stroke_records[id] = Some(addr);
                        addr
                    }
                };
                geom[6] = scalar(addr as f64);
            }
            let bounds = table.add(
                &geom,
                &[
                    0,
                    0,
                    0,
                    0,
                    if local == 0 || geom[4] == scalar(-1.) {
                        0
                    } else {
                        3
                    },
                    0,
                    if fixed.is_some() { local as u8 } else { 0 },
                ],
                false,
            )?;
            let custom = if extra & 2 != 0 {
                paint::shader(table, r, kind, local as u8)?
            } else {
                -1
            };
            let mut material = -1;
            if flags & 8 != 0 {
                let count = r.u32()?;
                if count != 0 {
                    let mut calls = vec![(count as f32).to_bits()];
                    let mut tags = vec![0];
                    for _ in 0..count {
                        let addr = crate::material::invocation(table, r, local as u8)?;
                        calls.push((addr as f32).to_bits());
                        tags.push(local as u8);
                    }
                    material = table.add(&calls, &tags, false)? as i32;
                }
            }
            let paint = crate::records::plane_paint(
                table,
                color,
                kind,
                face,
                [stops, feather, custom, material],
                paint_flags | gradient_flags,
            )?;
            for v in [bounds as f64, paint as f64, f64::from(band)] {
                descriptors.extend(scalar(v).to_le_bytes());
            }
        }

        Ok(PlaneSet {
            geometry,
            descriptors,
            mode,
        })
    }

    // The binary worker protocol supplies a new plane stream per span. The
    // scene compiler can reuse a draw's bound planes between motion boundaries.
    pub fn push(
        &mut self,
        table: &mut Table,
        header: &Header,
        span: Span,
        encoded_planes: &mut Reader,
        cached_planes: &mut Option<PlaneSet>,
        strokes: &[FixedStroke],
    ) -> Result<()> {
        let Span {
            window: [first, stop],
            matrix,
            opacity,
            face,
            motion,
            envelope,
        } = span;
        if first >= stop || !(0. ..=1.).contains(&opacity) || !(0. ..=1.).contains(&face) {
            return Err("invalid draw interval or opacity");
        }
        let clipping = &header.clipping;
        let local = self.flags & 1;
        let motion = if motion.is_empty() {
            None
        } else {
            Some(motion_records::encode(table, motion, local as u8)?)
        };
        let transform = table.add(&matrix.map(scalar), &[], false)?;
        let clip = if clipping.band.is_some() {
            -6.
        } else if let Some(bounds) = clipping.base {
            table.add(&bounds, &[], false)? as f64
        } else {
            clipping.wipe_edge.map_or(-1., |edge| -2. - edge as f64)
        };
        let projection = clipping
            .projection
            .map(|p| table.add(&p, &[], false))
            .transpose()?
            .map_or(-1., |v| v as f64);
        let planes = match cached_planes {
            Some(planes) => planes,
            None => {
                cached_planes.insert(self.planes(table, encoded_planes, strokes, clipping, face)?)
            }
        };
        self.geometry_buf.clear();
        self.geometry_buf.extend_from_slice(&self.grid);
        if !envelope.is_empty() {
            self.geometry_buf.extend_from_slice(envelope);
        } else if motion.as_ref().is_some_and(|m| m.endpoint.is_none()) {
            self.geometry_buf.extend_from_slice(&0u32.to_le_bytes());
        } else {
            let endpoint = motion.as_ref().and_then(|m| m.endpoint);
            self.geometry_buf.extend_from_slice(&1u32.to_le_bytes());
            self.geometry_buf
                .extend_from_slice(&(1 + u32::from(endpoint.is_some())).to_le_bytes());
            for v in matrix.into_iter().chain(endpoint.into_iter().flatten()) {
                self.geometry_buf.extend_from_slice(&v.to_le_bytes());
            }
            self.geometry_buf.extend_from_slice(&0f64.to_le_bytes());
        }
        self.geometry_buf.extend_from_slice(&planes.geometry);
        self.desc_buf.clear();
        for v in [
            transform as f64,
            clip,
            opacity,
            motion.map_or(-1., |m| m.address as f64),
            f64::from(clipping.track),
            f64::from(header.inherited),
            projection,
            f64::from(planes.mode),
            face,
        ] {
            self.desc_buf.extend_from_slice(&scalar(v).to_le_bytes());
        }

        self.desc_buf.extend_from_slice(&planes.descriptors);
        crate::coverage::rectangles_into(&self.geometry_buf, &mut self.rect_buf)?;
        if self.layout_bytes >= 8 * 1024 * 1024 {
            self.layouts.clear();
            self.layout_bytes = 0;
        }
        let layout = if let Some(existing) = self.layouts.get(&self.rect_buf) {
            existing.as_slice()
        } else {
            let result = batches(&self.rect_buf)?;
            self.layout_bytes += self.rect_buf.len() + result.len();
            self.layouts
                .entry(self.rect_buf.clone())
                .or_insert(result)
                .as_slice()
        };
        command_records_into(
            table,
            layout,
            &self.desc_buf,
            (self.flags & 1) | u32::from(planes.mode != 0) << 1,
            &mut self.addr_buf,
            &mut self.cmd_buf,
        )?;
        self.spans[0] |= self.cmd_buf[0];
        self.spans.extend_from_slice(&first.to_le_bytes());
        self.spans.extend_from_slice(&stop.to_le_bytes());
        self.spans.extend_from_slice(&header.order.to_le_bytes());
        word(&mut self.spans, (self.cmd_buf.len() - 1) / 12);
        self.spans.extend_from_slice(&self.cmd_buf[1..]);

        Ok(())
    }
}

pub(super) fn resolved(
    table: &mut Table,
    input: &[u8],
    flags: u32,
    strokes: &[FixedStroke],
) -> Result<Vec<u8>> {
    let mut r = Reader(input);
    let mut builder = SpanBuilder::new(flags, r.take(12)?.try_into().unwrap());
    while !r.0.is_empty() {
        let window = [real(&mut r)?, real(&mut r)?];
        let header = builder.header(table, &mut r)?;
        let n = r.u32()? as usize;
        let motion = r.take(n)?;
        let n = r.u32()? as usize;
        let envelope = r.take(n)?;
        let mut matrix = [0.; 6];
        for v in &mut matrix {
            *v = real(&mut r)?;
        }
        let span = Span {
            window,
            matrix,
            opacity: real(&mut r)?,
            face: real(&mut r)?,
            motion,
            envelope,
        };
        builder.push(table, &header, span, &mut r, &mut None, strokes)?;
    }
    Ok(builder.spans)
}
