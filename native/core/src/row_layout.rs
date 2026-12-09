//! Assign rows in source order and place lyrics in canvas space.
pub(crate) mod metrics;
pub(crate) mod source;

use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Clone, Copy, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub(super) enum Anchor {
    Top,
    Center,
    #[default]
    Bottom,
}

#[derive(Clone, Copy, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub(super) enum Align {
    Left,
    Center,
    Right,
}

impl Align {
    fn offset(self, room: f64) -> f64 {
        match self {
            Self::Left => 0.,
            Self::Center => room / 2.,
            Self::Right => room,
        }
    }
}

#[derive(Clone, Copy, Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
pub(super) enum LinePlacement {
    Row {
        row: Option<usize>,
        align: Option<Align>,
        #[serde(default)]
        offset: [f64; 2],
        #[serde(default, rename = "startSection")]
        start_section: bool,
    },
    Solo {
        anchor: Anchor,
        align: Align,
        region: Option<Region>,
    },
}

impl Default for LinePlacement {
    fn default() -> Self {
        Self::Row {
            row: None,
            align: None,
            offset: [0., 0.],
            start_section: false,
        }
    }
}

impl LinePlacement {
    pub fn uses_track_rows(self) -> bool {
        matches!(self, Self::Row { .. })
    }

    pub fn starts_section(self) -> bool {
        matches!(
            self,
            Self::Row {
                start_section: true,
                ..
            }
        )
    }

    pub fn validate(self, rows: usize) -> Result<(), &'static str> {
        match self {
            Self::Row { row: Some(row), .. } if row >= rows => {
                Err("override row is outside the track")
            }
            Self::Solo {
                region: Some(region),
                ..
            } => region.validate(),
            _ => Ok(()),
        }
    }
}

#[derive(Clone, Copy, Deserialize)]
pub(super) struct Region(f64, f64, f64, f64);

impl Region {
    pub fn canvas(width: u32, height: u32) -> Self {
        Self(0., 0., width as f64, height as f64)
    }

    pub fn validate(self) -> Result<(), &'static str> {
        if self.2 <= 0. || self.3 <= 0. {
            return Err("layout region needs positive dimensions");
        }
        Ok(())
    }
}

pub(super) struct Geometry {
    pub bounds: [f64; 4],
    pub metrics: [f64; 4],
}

#[derive(Clone, Copy)]
pub(super) struct Placement {
    pub row: Option<usize>,
    section: usize,
    align: Align,
    anchor: Anchor,
    region: Region,
    offset: [f64; 2],
    auto_align: bool,
}

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum RowReference {
    #[default]
    Baseline,
    Top,
}

pub(super) struct Layout {
    pub rows: usize,
    pub anchor: Anchor,
    pub align: Option<Align>,
    pub region: Region,
    pub row_step: Option<f64>,
    pub row_reference: RowReference,
    pub row_offsets: BTreeMap<usize, [f64; 2]>,
    pub center_unpaired_last_line: bool,
    pub vertical: bool,
    pub height: u32,
}

impl Layout {
    fn side_margin(&self, width: f64) -> f64 {
        (50. * (self.height as f64 / 1080.)).min(width / 4.)
    }

    fn row_margin(&self, extent: f64) -> f64 {
        let margin = if self.rows == 1 { 80. } else { 60. };
        (margin * (self.height as f64 / 1080.)).min(extent / 4.)
    }

    fn default_clearance(&self) -> f64 {
        45. * (self.height as f64 / 1080.)
    }

    pub fn assign(
        &self,
        section: usize,
        cycle_index: usize,
        last_line_in_rows: bool,
        edit: LinePlacement,
    ) -> Placement {
        match edit {
            LinePlacement::Solo {
                anchor,
                align,
                region,
            } => Placement {
                row: None,
                section,
                anchor,
                align,
                region: region.unwrap_or(self.region),
                offset: [0., 0.],
                auto_align: false,
            },
            LinePlacement::Row {
                row,
                align,
                offset: [x, y],
                ..
            } => {
                let slot = row.unwrap_or(cycle_index % self.rows);
                let unpaired = self.center_unpaired_last_line
                    && self.rows == 2
                    && last_line_in_rows
                    && slot == 0
                    && row.is_none();
                let auto_align = align.is_none() && self.align.is_none() && !unpaired;
                let align = align
                    .or_else(|| unpaired.then_some(Align::Center))
                    .or(self.align)
                    .unwrap_or(if self.rows == 1 {
                        Align::Center
                    } else if slot % 2 == 0 {
                        Align::Left
                    } else {
                        Align::Right
                    });
                let [dx, dy] = self.row_offsets.get(&slot).copied().unwrap_or([0., 0.]);
                Placement {
                    row: Some(slot),
                    section,
                    align,
                    anchor: self.anchor,
                    region: self.region,
                    offset: [dx + x, dy + y],
                    auto_align,
                }
            }
        }
    }

    pub fn positions(&self, placements: &[Placement], boxes: &[Geometry]) -> Vec<[f64; 2]> {
        let mut above: f64 = 0.;
        let mut below: f64 = 0.;
        let mut height: f64 = 0.;
        for (_, g) in placements
            .iter()
            .zip(boxes)
            .filter(|(p, _)| p.row.is_some())
        {
            let [baseline, ascent, descent, ruby] = g.metrics;
            if self.vertical {
                above = above.max(g.bounds[2]);
            } else {
                above = above.max((ascent + ruby).max(baseline - g.bounds[1]));
                below = below.max(descent.max(g.bounds[1] + g.bounds[3] - baseline));
                height = height.max(g.bounds[3]);
            }
        }
        let extent = match self.row_reference {
            RowReference::Baseline => above + below,
            RowReference::Top => height,
        };
        let step = self.row_step.unwrap_or(extent + self.default_clearance());
        let occupied = extent + (self.rows - 1) as f64 * step;
        placements
            .iter()
            .zip(boxes)
            .map(|(p, g)| {
                let Region(left_edge, top_edge, w, h) = p.region;
                let x = left_edge + p.offset[0];
                let y = top_edge + p.offset[1];
                let [left, top, width, height] = g.bounds;
                let margin_x = self.side_margin(w);
                let margin_y = self.row_margin(h);
                let align = |anchor, room, margin| match anchor {
                    Anchor::Top => margin,
                    Anchor::Center => room / 2.,
                    Anchor::Bottom => room - margin,
                };
                let lane = p.row.unwrap_or(0) as f64 * step;
                if self.vertical {
                    let column = if p.row.is_none() || self.rows == 1 && !p.auto_align {
                        margin_x + p.align.offset(w - 2. * margin_x - width)
                    } else {
                        w - self.row_margin(w) - lane - width
                    };
                    return [
                        x + column - left,
                        y + align(p.anchor, h - height, margin_y) - top,
                    ];
                }
                let x = x + margin_x + p.align.offset(w - 2. * margin_x - width) - left;
                let y = if p.row.is_none() || self.rows == 1 && p.anchor == Anchor::Center {
                    y + align(p.anchor, h - height, margin_y) - top
                } else {
                    let origin = y + align(p.anchor, h - occupied, margin_y);
                    match self.row_reference {
                        RowReference::Baseline => origin + above + lane - g.metrics[0],
                        RowReference::Top => origin + lane - top,
                    }
                };
                [x, y]
            })
            .collect()
    }
}
