//! Keep the rows of each section readable across line handoffs.
use super::PositionedLyric;
use serde::Deserialize;
use std::collections::HashSet;
use std::ops::Range;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct RowContinuity {
    chapters: Option<HashSet<String>>,
    #[serde(default = "super::yes")]
    hold_unpaired_rows: bool,
}

fn row_set(lines: impl Iterator<Item = (usize, Option<usize>)>) -> Vec<usize> {
    let mut seen = [false; 8];
    let mut set = Vec::new();
    for (i, row) in lines {
        if let Some(row) = row {
            if std::mem::replace(&mut seen[row], true) {
                break;
            }
            set.push(i);
        }
    }
    set
}

fn closing_set_start(lines: &[PositionedLyric]) -> usize {
    let mut rows = [false; 8];
    let mut start = 0;
    for (i, line) in lines.iter().enumerate() {
        if let Some(row) = line.placement.row {
            if rows[row] {
                rows.fill(false);
                start = i;
            }
            rows[row] = true;
        }
    }
    start
}

impl RowContinuity {
    fn ranges(&self, lines: &[PositionedLyric]) -> Vec<Range<usize>> {
        let selected = |line: &PositionedLyric| {
            self.chapters.as_ref().is_none_or(|ids| {
                line.event.chapter.as_ref().is_some_and(|id| ids.contains(id))
            })
        };
        let mut start = 0;
        let mut ranges = Vec::new();
        for section in lines.chunk_by(|a, b| {
            a.placement.section == b.placement.section && selected(a) == selected(b)
        }) {
            let end = start + section.len();
            if selected(&section[0]) {
                ranges.push(start..end);
            }
            start = end;
        }
        ranges
    }

    pub(super) fn preview(&self, lines: &mut [PositionedLyric]) -> Result<(), String> {
        if let Some(chapters) = &self.chapters {
            let known: HashSet<_> = lines
                .iter()
                .filter_map(|l| l.event.chapter.as_deref())
                .collect();
            if let Some(unknown) = chapters
                .iter()
                .filter(|id| !known.contains(id.as_str()))
                .min()
            {
                return Err(format!("unknown row-continuity chapter: {unknown}"));
            }
        }
        for range in self.ranges(lines) {
            let section_id = range.start;
            let section = &mut lines[range];
            for line in section
                .iter_mut()
                .filter(|line| line.placement.row.is_some())
            {
                line.continuity_section = Some(section_id);
            }
            let opening = row_set(
                section
                    .iter()
                    .enumerate()
                    .map(|(i, l)| (i, l.placement.row)),
            );
            let first = opening
                .iter()
                .map(|&i| section[i].display[0])
                .fold(f64::INFINITY, f64::min);
            for i in opening {
                let line = &mut section[i];
                let show = first.max(line.event.cue_plan.lyric_entrance.unwrap_or(0.));
                line.display[0] = show;
                line.window.requested_display[0] = show;
            }
        }
        Ok(())
    }

    pub(super) fn keep_visible(
        &self,
        lines: &mut [PositionedLyric],
        gap: f64,
        morph_sources: &HashSet<&str>,
    ) -> bool {
        let mut changed = false;
        for range in self.ranges(lines) {
            let section = &mut lines[range];
            let last_set = if self.hold_unpaired_rows {
                0
            } else {
                closing_set_start(section)
            };
            let end = section[last_set..]
                .iter()
                .filter(|line| line.placement.row.is_some())
                .map(|line| line.display[1])
                .fold(0., f64::max);
            let mut next_preview: [Option<f64>; 8] = [None; 8];
            for (i, line) in section.iter_mut().enumerate().rev() {
                if let Some(row) = line.placement.row {
                    let next = next_preview[row].replace(line.display[0]);
                    let stop = next
                        .map(|start| start - gap)
                        .or_else(|| (i >= last_set).then_some(end));
                    if let Some(stop) = stop.filter(|stop| *stop > line.display[1]) {
                        if !morph_sources.contains(line.event.id.as_str()) {
                            line.window.requested_display[1] = stop;
                            line.display[1] = stop;
                            changed = true;
                        }
                    }
                }
            }
        }
        changed
    }
}
