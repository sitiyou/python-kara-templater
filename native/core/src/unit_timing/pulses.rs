//! Note attack and release clocks shared by editable and source-compiled highlights.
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
                [start, note, super::utopia_peak(note)]
            }
        })
        .collect()
}
