//! Unit clocks shared by editable highlight rows and directly compiled source tracks.
use super::{body, Note, Part};
use crate::text_bounds::{wipe, Cell};
use serde::Serialize;

#[derive(Serialize)]
pub(crate) struct Clock {
    pub timing: Vec<[f64; 2]>,
    pub(crate) checkpoints: Vec<[f64; 4]>,
    readings: Vec<[f64; 4]>,
    #[serde(rename = "readingWipe", skip_serializing_if = "Option::is_none")]
    pub(crate) reading_wipe: Option<Vec<[f64; 4]>>,
}

impl Clock {
    pub(crate) fn new(notes: &[Note], repeat: bool, note_wipes: bool) -> Self {
        let timing = body(notes, repeat);
        let parts = |items: Vec<Part>| {
            items
                .into_iter()
                .map(|(i, end, a, b)| [notes[i].0, end, a, b])
                .collect()
        };
        let mut checkpoints = parts(timing.checkpoints);
        if note_wipes && timing.spans.len() == 1 && notes.len() > 1 {
            let first = notes[0].0;
            let step = (notes.last().unwrap().1 - first) / notes.len() as f64;
            if notes
                .iter()
                .any(|note| (note.1 - note.0 - step).abs() > 1e-9)
            {
                let n = notes.len() as f64;
                checkpoints = notes
                    .iter()
                    .enumerate()
                    .map(|(i, note)| [note.0, note.1, i as f64 / n, (i + 1) as f64 / n])
                    .collect();
            }
        }
        Self {
            timing: timing
                .spans
                .into_iter()
                .map(|(i, end)| [notes[i].0, end])
                .collect(),
            checkpoints,
            readings: parts(timing.readings),
            reading_wipe: None,
        }
    }
    pub(crate) fn parts(&self, reading_units: bool) -> &[[f64; 4]] {
        self.reading_wipe
            .as_deref()
            .filter(|_| reading_units)
            .unwrap_or(&self.checkpoints)
    }
}

pub(crate) struct Projection<'a> {
    cells: &'a [Cell],
    ordered: bool,
    length: usize,
    flags: u32,
    vertical: bool,
}
impl<'a> Projection<'a> {
    pub(crate) fn new(cells: &'a [Cell], length: usize, flags: u32, vertical: bool) -> Self {
        Self {
            cells,
            ordered: Cell::ordered(cells),
            length,
            flags,
            vertical,
        }
    }
    pub(crate) fn apply(
        &self,
        clock: &mut Clock,
        [a, b]: [usize; 2],
        has_reading: bool,
    ) -> Result<(), &'static str> {
        clock.reading_wipe = Some(
            if !self.vertical && b - a >= 2 && has_reading && clock.timing.len() == 1 {
                let range = [a as f64, b as f64];
                wipe::plan(
                    Cell::measurement_slice(self.cells, range, self.ordered),
                    self.length,
                    range,
                    self.flags,
                    &clock.readings,
                )?
                .into_iter()
                .map(|(_, start, end, entry, release)| [start, end, entry, release])
                .collect()
            } else {
                clock.readings.clone()
            },
        );
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::{Clock, Projection};

    #[test]
    fn default_wipe_uses_the_whole_ruby_span() {
        for (second_start, end) in [(0.4, 0.6), (0.5, 0.7)] {
            let mut clock = Clock::new(
                &[
                    (0., 0.4, Some("か".into())),
                    (second_start, end, Some("い".into())),
                ],
                false,
                false,
            );
            Projection::new(&[], 1, 0, false)
                .apply(&mut clock, [0, 1], true)
                .unwrap();
            assert_eq!(clock.parts(false), &[[0., end, 0., 1.]]);
            assert_eq!(
                clock.parts(true),
                &[[0., 0.4, 0., 0.5], [second_start, end, 0.5, 1.]]
            );
        }
    }

    #[test]
    fn note_pacing_uses_equal_distance_even_when_readings_differ() {
        let mut clock = Clock::new(
            &[
                (0., 0.4, Some("さ".into())),
                (0.5, 0.7, Some("くら".into())),
            ],
            false,
            true,
        );
        Projection::new(&[], 1, 0, false)
            .apply(&mut clock, [0, 1], true)
            .unwrap();
        assert_eq!(
            clock.parts(false),
            &[[0., 0.4, 0., 0.5], [0.5, 0.7, 0.5, 1.]]
        );
        assert_eq!(
            clock.parts(true),
            &[[0., 0.4, 0., 1. / 3.], [0.5, 0.7, 1. / 3., 1.]]
        );
    }
}
