//! Coordinate tracks in one layout space before constructing paint or motion.
use crate::{
    pages::source::TrackLayout,
    tracks::{self, PlacedLine},
};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Serialize)]
pub(super) struct Conflict {
    // Group track index and its stable source ID.
    previous: (usize, String),
    next: (usize, String),
    window: [f64; 2],
}
pub(super) fn coordinate(plans: &mut [&mut TrackLayout]) -> Result<Vec<Conflict>, super::Error> {
    let mut entries = Vec::new();
    let mut placed = Vec::new();
    let mut ids = BTreeMap::new();
    let canvas = plans.first().map(|p| [p.width, p.height]);
    for (track, p) in plans.iter().enumerate() {
        if Some([p.width, p.height]) != canvas {
            return Err("track canvas dimensions differ".into());
        }
        for (i, l) in p.lines.iter().enumerate() {
            let n = ids.len();
            let id = *ids.entry(l.id.clone()).or_insert(n);
            entries.push((track, i));
            let [x, y, w, h] = l.layout.bounds;
            placed.push(PlacedLine::new(
                l.occupancy,
                track,
                id,
                [x + l.position[0], y + l.position[1], w, h],
                p.lane_gap,
                l.display,
            ));
        }
    }
    let mut conflicts = Vec::new();
    let mut changed = std::collections::BTreeSet::new();
    for h in tracks::resolve(&placed) {
        let (a, i) = entries[h.previous];
        let (b, j) = entries[h.next];
        if h.conflict {
            conflicts.push(Conflict {
                previous: (a, plans[a].lines[i].id.clone()),
                next: (b, plans[b].lines[j].id.clone()),
                window: h.times,
            });
        } else {
            for (track, row, side, t) in [(a, i, 1, h.times[0]), (b, j, 0, h.times[1])] {
                let clock = &mut plans[track].lines[row].display[side];
                if *clock != t {
                    *clock = t;
                    changed.insert((track, row));
                }
            }
        }
    }
    for (track, i) in changed {
        let plan = &mut plans[track];
        let l = &mut plan.lines[i];
        l.sync_cue_preview([&plan.style, &plan.ruby_style], plan.vertical)
            .map_err(super::Error::Message)?;
        l.transitions = l.schedule.playback(
            &l.layout,
            [&plan.style, &plan.ruby_style],
            plan.height,
            [l.occupancy.start, l.occupancy.end],
            l.display,
            l.row,
        );
    }
    Ok(conflicts)
}

/// # Safety
/// The input spans len JSON bytes; faces contains count live bound handles.
/// Release the status-prefixed JSON with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_layout_tracks(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    faces: *const &super::Font,
    count: usize,
) -> *mut u8 {
    let result = (|| {
        #[derive(serde::Deserialize)]
        struct Requested {
            #[serde(default)]
            queries: BTreeMap<String, super::track::selection::Query>,
            #[serde(flatten)]
            layer: super::TrackLayer,
        }
        #[derive(serde::Deserialize)]
        struct BatchRequest {
            tracks: Vec<Requested>,
            reconcile: bool,
        }
        let BatchRequest {
            tracks: requests,
            reconcile,
        } = serde_json::from_slice(std::slice::from_raw_parts(ptr, len))
            .map_err(|e| super::Error::Message(e.to_string()))?;
        let (queries, mut layers): (Vec<_>, Vec<_>) =
            requests.into_iter().map(|r| (r.queries, r.layer)).unzip();
        let caller_fonts = if count == 0 {
            &[][..]
        } else {
            std::slice::from_raw_parts(faces, count)
        };
        let mut pool = super::super::fonts::ResolvedPool::new(caller_fonts.len());
        for layer in &mut layers {
            pool.resolve_track_layer(layer)?;
        }
        let resolved_owned = pool.parse_fonts()?;
        let mut all_fonts: Vec<&super::Font> =
            Vec::with_capacity(caller_fonts.len() + resolved_owned.len());
        all_fonts.extend_from_slice(caller_fonts);
        all_fonts.extend(resolved_owned.iter());
        let mut tracks = layers
            .into_iter()
            .map(|l| l.prepare(&all_fonts).map(|t| t.plan))
            .collect::<Result<Vec<_>, _>>()?;
        let conflicts = if reconcile {
            coordinate(&mut tracks.iter_mut().collect::<Vec<_>>())?
        } else {
            Vec::new()
        };
        #[derive(Serialize)]
        struct Batch {
            tracks: Vec<TrackLayout>,
            conflicts: Vec<Conflict>,
            #[serde(skip_serializing_if = "Vec::is_empty")]
            measurements: Vec<BTreeMap<String, serde_json::Value>>,
        }
        let measurements = if queries.iter().all(BTreeMap::is_empty) {
            Vec::new()
        } else {
            queries
                .into_iter()
                .zip(&tracks)
                .map(|(queries, track)| {
                    queries
                        .into_iter()
                        .map(|(key, q)| Ok((key, q.measure(track)?)))
                        .collect::<Result<_, super::Error>>()
                })
                .collect::<Result<_, _>>()?
        };
        let mut reply = vec![0];
        serde_json::to_writer(
            &mut reply,
            &Batch {
                tracks,
                conflicts,
                measurements,
            },
        )
        .map_err(|e| super::Error::Message(e.to_string()))?;
        Ok(reply)
    })();
    super::super::response(result, &mut *out)
}
