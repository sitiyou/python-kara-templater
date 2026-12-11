//! Resolve each glyph's scanline on its own lyric timing.
use super::{encoded, front_paths, Result, SweepAxis};
use serde::Deserialize;
use std::slice;

#[derive(Deserialize)]
pub(crate) struct Glyph {
    pub unit: usize,
    pub reading: bool,
    pub axis: [f64; 2],
    pub delay: f64,
    pub parts: Vec<[f64; 4]>,
}
#[derive(Deserialize)]
pub(crate) struct Unit {
    pub reading_only: bool,
}
#[derive(Deserialize)]
pub(crate) struct Input {
    pub reverse: bool,
    pub transformed: bool,
    pub units: Vec<Unit>,
    pub glyphs: Vec<Glyph>,
}
pub(crate) struct Row {
    glyphs: Vec<Vec<[f64; 4]>>,
    transformed: bool,
}
impl Input {
    pub(crate) fn plan(self) -> Result<Row> {
        let mut glyphs = Vec::with_capacity(self.glyphs.len());
        for glyph in self.glyphs {
            let unit = self.units.get(glyph.unit).ok_or("invalid scanline unit")?;
            if unit.reading_only && !glyph.reading {
                glyphs.push(Vec::new());
                continue;
            }
            let axis = SweepAxis {
                left: glyph.axis[0],
                width: glyph.axis[1],
                delay: glyph.delay,
                reverse: self.reverse,
            };
            glyphs.push(axis.sweeps(&glyph.parts));
        }
        Ok(Row {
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
        let passes = self.glyphs.get(index).ok_or("invalid scanline glyph")?;
        if geometry[4] == 0.
            || geometry.iter().any(|v| !v.is_finite())
            || resume.is_some_and(|v| !v.is_finite())
        {
            return Err("invalid scanline path geometry");
        }
        Ok(front_paths(passes, geometry, resume))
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
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_scanline_row(ptr: *const u8, len: usize) -> *mut Row {
    serde_json::from_slice::<Input>(unsafe { slice::from_raw_parts(ptr, len) })
        .ok()
        .and_then(|input| input.plan().ok())
        .map_or(std::ptr::null_mut(), |row| Box::into_raw(Box::new(row)))
}

/// # Safety
/// row is a live handle returned by kara_scanline_row and released once.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_scanline_row_free(row: *mut Row) {
    drop(unsafe { Box::from_raw(row) });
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
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_scanline_glyph_bands(
    row: &Row,
    index: usize,
    input: *const f64,
    len: usize,
    start: f64,
    resume: u32,
    size: &mut usize,
) -> *mut u8 {
    let data = unsafe { slice::from_raw_parts(input, len) };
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
#[unsafe(no_mangle)]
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
        unsafe { slice::from_raw_parts(pulses, len) }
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
    fn overlapping_glyphs_sweep_only_on_their_own_note() {
        for reverse in [false, true] {
            let units = (0..2)
                .map(|_| Unit {
                    reading_only: false,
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
                        delay: 0.,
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
            let geometry = [-10., 185., 0., 0., 1.];
            let (first, handoff, next, end) = if reverse {
                (175., 75., 100., 0.)
            } else {
                (0., 100., 75., 175.)
            };
            assert_eq!(
                row.paths(0, geometry, None).unwrap(),
                [vec![[0., first], [1., handoff]]]
            );
            assert_eq!(
                row.paths(1, geometry, None).unwrap(),
                [vec![[1., next], [2., end]]]
            );

            let pulse = [0., 1., 1., 0.1, 0.1, 1.15];
            let (_, bands) = row.bands(1, geometry, None, 14., &pulse).unwrap();
            let peak = bands[0].iter().find(|key| key[0] == 1.1).unwrap();
            assert!((peak[1] - (next + (end - next) * 0.1)).abs() < 1e-8);
            assert!((peak[2] - 1. / 1.15).abs() < 1e-8);
        }
    }
}
