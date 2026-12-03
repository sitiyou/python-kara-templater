//! Resolve a line's shared body front and independent reading fronts once.
use super::{encoded, front_paths, join_front, releases, Result, SweepAxis};
use serde::Deserialize;
use std::{collections::BTreeMap, slice};

#[derive(Deserialize)]
pub(crate) struct Glyph {
    pub unit: usize,
    pub reading: bool,
    pub axis: [f64; 2],
    pub restart_edge: Option<f64>,
    pub delay: f64,
    pub notes: Vec<[f64; 2]>,
    pub parts: Vec<[f64; 4]>,
}
#[derive(Deserialize)]
pub(crate) struct Unit {
    pub active: bool,
    pub reading_only: bool,
    pub end: f64,
}
#[derive(Deserialize)]
pub(crate) struct Input {
    pub reverse: bool,
    pub transformed: bool,
    pub units: Vec<Unit>,
    pub glyphs: Vec<Glyph>,
}
#[derive(Default)]
struct Group {
    notes: Vec<[f64; 2]>,
    finish: Option<f64>,
    first: Option<f64>,
    releases: Vec<[f64; 2]>,
    edges: BTreeMap<usize, [usize; 2]>,
}
struct Front {
    group: Option<usize>,
    slot: usize,
    hidden: bool,
    passes: Vec<[f64; 4]>,
}
pub(crate) struct Row {
    groups: BTreeMap<Option<usize>, Group>,
    glyphs: Vec<Front>,
    transformed: bool,
}
impl Input {
    pub(crate) fn plan(self) -> Result<Row> {
        let mut groups: BTreeMap<Option<usize>, Group> = BTreeMap::new();
        for g in &self.glyphs {
            let unit = self.units.get(g.unit).ok_or("invalid scanline unit")?;
            let group = groups.entry(g.reading.then_some(g.unit)).or_default();
            group.notes.extend(
                g.notes
                    .iter()
                    .filter(|n| n[1] > n[0])
                    .map(|n| n.map(|t| t + g.delay)),
            );
            if g.reading {
                group.finish = Some(unit.end + g.delay);
            }
        }
        for group in groups.values_mut() {
            (group.first, group.releases) =
                releases(std::mem::take(&mut group.notes), group.finish);
        }
        let mut glyphs: Vec<Front> = Vec::with_capacity(self.glyphs.len());
        for (index, glyph) in self.glyphs.iter().enumerate() {
            let group_id = glyph.reading.then_some(glyph.unit);
            let group = groups.get_mut(&group_id).unwrap();
            let slot = if glyph.reading { index } else { glyph.unit };
            let (first, holds) = if glyph.reading && self.transformed {
                (glyph.parts.first().map(|p| p[0] + glyph.delay), &[][..])
            } else {
                (group.first, group.releases.as_slice())
            };
            let axis = SweepAxis {
                left: glyph.axis[0],
                width: glyph.axis[1],
                delay: glyph.delay,
                first,
                pixel: if glyph.reading { 0. } else { 0.5 },
                reverse: self.reverse,
            };
            let passes = axis.sweeps(&glyph.parts, holds);
            group.edges.entry(slot).or_insert([index, index])[1] = index;
            glyphs.push(Front {
                group: group_id,
                slot,
                hidden: !glyph.reading && self.units[glyph.unit].reading_only,
                passes,
            });
        }
        if let Some(body) = groups.get(&None) {
            // Traverse the body in sweep direction, including RTL layouts and
            // reversed timing. A tilted band must also clear the old ink after a rest.
            let mut units: Vec<_> = body
                .edges
                .iter()
                .filter(|(unit, _)| self.units[**unit].active)
                .collect();
            let center = |edge: &[usize; 2]| {
                let [x, w] = self.glyphs[edge[0]].axis;
                x + w / 2.
            };
            units.sort_by(|(_, a), (_, b)| center(a).total_cmp(&center(b)));
            if self.reverse {
                units.reverse();
            }
            for pair in units.windows(2) {
                let [(prev, before), (next, after)] = [pair[0], pair[1]];
                let outgoing = before[usize::from(prev < next)];
                if let Some(&[_, end, _, edge]) = glyphs[outgoing].passes.last() {
                    for glyph in &mut glyphs[after[0]..=after[1]] {
                        if glyph.group.is_none() && glyph.slot == *next {
                            join_front(
                                &mut glyph.passes,
                                [end, edge],
                                self.glyphs[outgoing].restart_edge,
                                self.reverse,
                            );
                        }
                    }
                }
            }
        }
        Ok(Row {
            groups,
            glyphs,
            transformed: self.transformed,
        })
    }
}
impl Row {
    pub(crate) fn paths(
        &self,
        index: usize,
        geometry: [f64; 5],
        resume: Option<f64>,
    ) -> Result<Vec<Vec<[f64; 2]>>> {
        let g = self.glyphs.get(index).ok_or("invalid scanline glyph")?;
        if geometry[4] == 0.
            || geometry.iter().any(|v| !v.is_finite())
            || resume.is_some_and(|v| !v.is_finite())
        {
            return Err("invalid scanline path geometry");
        }
        let neighbors = self.groups[&g.group]
            .edges
            .iter()
            .filter(|(slot, _)| **slot != g.slot && !(g.group.is_some() && self.transformed))
            .map(|(&slot, edge)| &self.glyphs[edge[usize::from(slot < g.slot)]])
            .filter(|n| !n.hidden)
            .flat_map(|n| n.passes.iter().copied());
        Ok(front_paths(
            if g.hidden { &[] } else { &g.passes },
            neighbors,
            geometry,
            resume,
        ))
    }
    pub(crate) fn bands(
        &self,
        index: usize,
        geometry: [f64; 5],
        resume: Option<f64>,
        width: f64,
        pulses: &[f64],
    ) -> Result<(bool, Vec<Vec<[f64; 3]>>)> {
        if !width.is_finite() || width < 0. {
            return Err("invalid band width");
        }
        let pulses = super::pulse_list(pulses)?;
        let paths = self.paths(index, geometry, resume)?;
        let separate = paths
            .windows(2)
            .all(|w| w[0].last().unwrap()[0] < w[1][0][0]);
        let bands = paths
            .iter()
            .map(|p| super::mapped_band(p, geometry[4], geometry[2], width, &pulses))
            .collect::<Result<_>>()?;
        Ok((separate, bands))
    }
}

/// # Safety
/// ptr spans len bytes of the row description. Release the handle with kara_scanline_row_free.
#[no_mangle]
unsafe extern "C" fn kara_scanline_row(ptr: *const u8, len: usize) -> *mut Row {
    serde_json::from_slice::<Input>(slice::from_raw_parts(ptr, len))
        .ok()
        .and_then(|input| input.plan().ok())
        .map_or(std::ptr::null_mut(), |row| Box::into_raw(Box::new(row)))
}

/// # Safety
/// row is a live handle returned by kara_scanline_row and released once.
#[no_mangle]
unsafe extern "C" fn kara_scanline_row_free(row: *mut Row) {
    drop(Box::from_raw(row));
}

fn band_values(mut header: Vec<f64>, disjoint: bool, bands: Vec<Vec<[f64; 3]>>) -> Vec<f64> {
    header.push(f64::from(disjoint));
    for band in bands {
        header.push(band.len() as f64);
        header.extend(band.iter().flatten().copied());
        let [front, scale] = super::paint_tracks(&band, 0.);
        header.extend(front.into_iter().flatten());
        header.extend(scale.into_iter().flatten());
    }
    header
}

/// # Safety
/// row is live and the input contains 14 measured paint fields followed by pulse records.
/// Free the returned row limits, path keys and material tracks with kara_free_bytes.
#[no_mangle]
unsafe extern "C" fn kara_scanline_glyph_bands(
    row: &Row,
    index: usize,
    input: *const f64,
    len: usize,
    start: f64,
    resume: u32,
    size: &mut usize,
) -> *mut u8 {
    let data = slice::from_raw_parts(input, len);
    let result = (|| {
        let &[x, y, w, h, cell_top, glyph_x, glyph_y, sx, sy, slope, pivot, origin, width, padding, ref pulses @ ..] =
            data
        else {
            return Err("invalid scanline ink geometry");
        };
        if data[..14].iter().any(|v| !v.is_finite())
            || sx <= 0.
            || sy <= 0.
            || width <= 0.
            || padding < 0.
        {
            return Err("invalid scanline ink geometry");
        }
        let geometry = super::paint::InkGeometry {
            ink: [x, y, w, h],
            cell_top,
            scale: [sx, sy],
            center_y: glyph_y + pivot * sy,
            tilt: slope.abs() * sx / sy,
        };
        let ([left, right], rows) = geometry.bounds(width, padding, row.transformed);
        let (separate, bands) = row.bands(
            index,
            [left, right, origin, glyph_x, sx],
            (resume != 0).then_some(start),
            width,
            pulses,
        )?;
        Ok(band_values(rows.to_vec(), separate, bands))
    })();
    encoded(result, size)
}

/// # Safety
/// row is live, geometry spans five doubles, pulses spans len doubles and size is
/// writable. Free the little-endian result using kara_free_bytes.
#[no_mangle]
unsafe extern "C" fn kara_scanline_row_bands(
    row: &Row,
    index: usize,
    geometry: &[f64; 5],
    start: f64,
    resume: u32,
    width: f64,
    pulses: *const f64,
    len: usize,
    size: &mut usize,
) -> *mut u8 {
    let pulses = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(pulses, len)
    };
    let result = row
        .bands(
            index,
            *geometry,
            (resume != 0).then_some(start),
            width,
            pulses,
        )
        .map(|(disjoint, bands)| band_values(Vec::new(), disjoint, bands));
    encoded(result, size)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn overlapping_body_bounds_hold_the_front_until_the_next_note_catches_up() {
        for reverse in [false, true] {
            let units = (0..2)
                .map(|i| Unit {
                    active: true,
                    reading_only: false,
                    end: f64::from(i + 1),
                })
                .collect();
            let glyphs = (0..2)
                .map(|unit| {
                    let start = unit as f64;
                    let x = if (unit == 0) == reverse { 75. } else { 0. };
                    Glyph {
                        unit,
                        reading: false,
                        axis: [x, 100.],
                        restart_edge: None,
                        delay: 0.,
                        notes: vec![[start, start + 1.]],
                        parts: vec![[start, start + 1., 0., 1.]],
                    }
                })
                .collect();
            let row = Input {
                reverse,
                transformed: true,
                units,
                glyphs,
            }
            .plan()
            .unwrap();
            let edge = if reverse { 75. } else { 100. };
            let end = if reverse { 0. } else { 175. };
            assert_eq!(
                row.glyphs[1].passes,
                [[1., 1.25, edge, edge], [1.25, 2., edge, end]]
            );
        }
    }
}
