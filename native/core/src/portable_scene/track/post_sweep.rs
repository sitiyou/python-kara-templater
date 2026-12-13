//! Resolve one final fill crossing per glyph against the shaped lyric and local wipes.
use super::{
    Error, TrackLayout, TrackLine, local_wipes,
    wipe::{BodySweep, Wipe},
};
use crate::transitions::preset::{CrossingPoint, PostSweep};

fn starts(
    plan: &TrackLayout,
    line: &TrackLine,
    wipe: &Wipe,
    bindings: &local_wipes::Bindings,
    post: PostSweep,
) -> Result<Vec<Option<f64>>, Error> {
    let layout = &line.layout;
    let mut sweep = BodySweep::new(wipe, plan, line, bindings, local_wipes::Target::Fill)?;
    let mut hits = Vec::new();
    for cell in &layout.body.cells {
        if !cell.has_ink() {
            continue;
        }
        let unit = cell.unit.ok_or("PostSweep requires timed body glyphs")?;
        let last = sweep.crossings(cell, unit)?.pop().ok_or_else(|| {
            Error::Message(format!(
                "line {}: PostSweep needs a complete fill sweep over {:?}",
                line.id, cell.text
            ))
        })?;
        hits.push((cell.slot, unit, last.times));
    }
    // Stable order keeps simultaneous entries in reading order, even for a reverse wipe.
    hits.sort_by(|a, b| a.2[0].total_cmp(&b.2[0]));
    let end = hits.iter().map(|h| h.2[2]).fold(line.timing[1], f64::max);
    let tail = hits.len().saturating_sub(post.lag);
    let mut times = vec![None; layout.body.cells.len()];
    let mut units = vec![None::<f64>; layout.clocks.len()];
    for (i, &(slot, unit, own)) in hits.iter().enumerate() {
        let at = if i < tail {
            let target = hits[i + post.lag].2;
            let selected = match post.at {
                CrossingPoint::Enter => target[0],
                CrossingPoint::Center => target[1],
                CrossingPoint::Complete => target[2],
            };
            // Independent phrase sweeps can overlap the reference glyph.
            if post.lag == 0 {
                selected
            } else {
                selected.max(own[2])
            }
        } else {
            end + post.tail_offset(i - tail)
        } + post.delay;
        times[slot] = Some(at);
        units[unit] = Some(units[unit].map_or(at, |prev| prev.max(at)));
    }
    for row in &layout.readings {
        times.extend(row.row.cells.iter().map(|_| units[row.unit]));
    }
    Ok(times)
}

pub(super) fn bind(
    plan: &mut TrackLayout,
    wipe: Option<&Wipe>,
    bindings: &local_wipes::Bindings,
) -> Result<(), Error> {
    for i in 0..plan.lines.len() {
        let line = &plan.lines[i];
        let Some(post) = line.schedule.post_sweep else {
            continue;
        };
        let wipe = wipe.ok_or("PostSweep requires WipeHighlight")?;
        let times = starts(plan, line, wipe, bindings, post)?;
        let line = &mut plan.lines[i];
        line.schedule
            .bind_post_exits(times, line.layout.body.cells.len());
        line.transitions = line.schedule.playback(
            &line.layout,
            [&plan.style, &plan.ruby_style],
            plan.height,
            line.occupancy.singing,
            line.display,
            line.row.unwrap_or(0),
        );
    }
    Ok(())
}
