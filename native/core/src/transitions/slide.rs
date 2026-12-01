//! Script-pixel travel for whole-row and staggered lyric slides.
pub(crate) fn offset(kind: u32, em: f64, spread: f64, entering: bool, row: usize) -> [f64; 2] {
    match kind {
        0 => {
            let reach = (0.9 * em).max(36.);
            [if row == 0 { -reach } else { reach }, 0.]
        }
        1 => {
            let reach = (em * 0.35).max(18.);
            [0., if entering { reach } else { -reach }]
        }
        2 => [0., (em * 0.5).max(24.)],
        3 => [spread * em * 1.6, 0.],
        _ => unreachable!(),
    }
}
