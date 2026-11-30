//! Note attack and release clocks shared by editable and source-compiled highlights.
use std::slice;
pub(crate) const RELEASE: f64 = 0.30;

pub(crate) fn plan(notes: &[[f64; 2]], zoom: bool) -> Vec<[f64; 3]> {
    notes
        .iter()
        .enumerate()
        .map(|(i, &[start, end])| {
            let note = end - start;
            if zoom {
                let room = notes.get(i + 1).map_or(RELEASE, |next| next[0] - end);
                [start, note + room.clamp(0., RELEASE), note.max(0.001)]
            } else {
                [start, note, super::kara_utopia_peak(note)]
            }
        })
        .collect()
}
/// # Safety
/// notes and out contain n pairs and n triples of doubles respectively.
#[no_mangle]
pub unsafe extern "C" fn kara_note_pulses(
    notes: *const [f64; 2],
    n: usize,
    zoom: u32,
    out: *mut [f64; 3],
) {
    if n != 0 {
        let pulses = plan(slice::from_raw_parts(notes, n), zoom != 0);
        slice::from_raw_parts_mut(out, n).copy_from_slice(&pulses);
    }
}
