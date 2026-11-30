//! Plan the timed paint contributions and scanline clocks of an entire measured lyric row.
use crate::{
    text_bounds::Cell,
    unit_timing::{
        clock::{Clock, Projection},
        Note,
    },
};
use serde::{Deserialize, Serialize};
use std::slice;

type Result<T> = std::result::Result<T, &'static str>;
#[derive(Deserialize)]
struct Unit {
    range: [usize; 2],
    notes: Vec<Note>,
    #[serde(default)]
    repeat: bool,
    axis: Option<[f64; 2]>,
    colors: Option<Vec<Option<u32>>>,
}
fn wipe_default() -> bool {
    true
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Row {
    length: usize,
    units: Vec<Unit>,
    #[serde(default = "wipe_default")]
    wipe: bool,
    #[serde(default)]
    reverse: bool,
    #[serde(default)]
    reading_units: bool,
    #[serde(default)]
    vertical: bool,
    #[serde(default)]
    studio: bool,
    #[serde(default)]
    right_to_left: bool,
}
#[derive(Serialize)]
struct Layer {
    segment: Option<usize>,
    color: Option<u32>,
    reset: bool,
    reverse: bool,
    passes: Vec<(f64, f64, f64, f64, usize)>,
}
#[derive(Serialize)]
struct PaintUnit {
    parts: Vec<[f64; 4]>,
    layers: Vec<Layer>,
}
impl Unit {
    fn layers(
        &self,
        clock: &Clock,
        parts: &[[f64; 4]],
        wipe: bool,
        reverse: bool,
    ) -> Result<Vec<Layer>> {
        let Some([l, r]) = self.axis else {
            return Ok(vec![]);
        };
        if r < l {
            return Err("region is reversed");
        }
        if self.notes.is_empty() {
            return Ok(vec![]);
        }
        let at = |p: f64| l + (r - l) * p;
        let passes: Vec<_> = if wipe {
            parts
                .iter()
                .enumerate()
                .map(|(i, &[a, b, entry, release])| {
                    let (lo, hi) = if reverse {
                        (1. - release, 1. - entry)
                    } else {
                        (entry, release)
                    };
                    (
                        a,
                        b,
                        at(lo),
                        if hi == 1. { r } else { at(hi) },
                        if clock.timing.len() > 1 { i } else { 0 },
                    )
                })
                .collect()
        } else {
            clock
                .timing
                .iter()
                .enumerate()
                .map(|(i, &[a, _])| (a, a, l, r, i))
                .collect()
        };
        if passes.windows(2).any(|p| p[0].1 > p[1].0) {
            return Err("highlight passes must be ordered and nonoverlapping");
        }
        let Some(colors) = self
            .colors
            .as_ref()
            .filter(|v| v.iter().any(Option::is_some))
        else {
            return Ok(vec![Layer {
                segment: None,
                color: None,
                reset: true,
                reverse: wipe && reverse,
                passes,
            }]);
        };
        let count = colors.len();
        let passages = self.notes.iter().enumerate().map(|(i, (a, b, _))| {
            let k = if reverse { count - 1 - i } else { i };
            (
                *a,
                if wipe { *b } else { *a },
                at(k as f64 / count as f64),
                at((k + 1) as f64 / count as f64),
                0,
            )
        });
        if colors.iter().all(|&c| c == colors[0]) {
            let passes: Vec<_> = passages.collect();
            if passes.windows(2).any(|p| p[0].1 > p[1].0) {
                return Err("highlight passes must be ordered and nonoverlapping");
            }
            return Ok(vec![Layer {
                segment: None,
                color: colors[0],
                reset: false,
                reverse,
                passes,
            }]);
        }
        Ok(passages
            .enumerate()
            .map(|(i, p)| Layer {
                segment: Some(i),
                color: colors[i],
                reset: false,
                reverse,
                passes: vec![p],
            })
            .collect())
    }
}
impl Row {
    fn plan(self, cells: &[Cell]) -> Result<Vec<PaintUnit>> {
        let flags = u32::from(self.studio)
            | u32::from(self.right_to_left) << 1
            | u32::from(self.reverse) << 2;
        let projection = Projection::new(cells, self.length, flags, self.vertical);
        self.units
            .into_iter()
            .map(|unit| {
                let [a, b] = unit.range;
                if a > b || b > self.length {
                    return Err("timed unit outside source");
                }
                if unit
                    .colors
                    .as_ref()
                    .is_some_and(|c| c.len() != unit.notes.len())
                {
                    return Err("expected one paint per segment");
                }
                if unit.notes.iter().any(|n| n.1 < n.0) {
                    return Err("interval end must not precede start");
                }
                if unit.axis.is_some() && unit.notes.iter().any(|n| n.0 < 0.) {
                    return Err("highlight pass needs a nonnegative start");
                }
                let mut clock = Clock::new(&unit.notes, unit.repeat);
                if self.reading_units {
                    projection.apply(
                        &mut clock,
                        unit.range,
                        unit.notes
                            .iter()
                            .any(|n| n.2.as_ref().is_some_and(|s| !s.is_empty())),
                    )?;
                }
                let parts = clock.parts(self.reading_units);
                let layers = unit.layers(&clock, parts, self.wipe, self.reverse)?;
                Ok(PaintUnit {
                    parts: parts.to_vec(),
                    layers,
                })
            })
            .collect()
    }
}

/// # Safety
/// ptr spans len UTF-8 bytes and cells spans count measured cells. Free the
/// status-prefixed result with kara_free_bytes using the returned size.
#[no_mangle]
pub unsafe extern "C" fn kara_timing_highlights(
    ptr: *const u8,
    len: usize,
    size: &mut usize,
    cells: *const Cell,
    count: usize,
) -> *mut u8 {
    let cells = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(cells, count)
    };
    let result = serde_json::from_slice::<Row>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|row| row.plan(cells).map_err(str::to_owned));
    crate::ass::response(result, size)
}
