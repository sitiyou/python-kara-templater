//! Body checkpoints and reading-glyph clocks from karaoke timing segments.
pub(crate) mod clock;
pub(crate) mod pulses;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

pub(super) type Note = (f64, f64, Option<String>);
pub(super) type Part = (usize, f64, f64, f64); // source segment, end override, sweep start/stop
#[derive(Serialize)]
pub(super) struct Timing {
    pub spans: Vec<(usize, f64)>,
    pub checkpoints: Vec<Part>,
    pub readings: Vec<Part>,
}
fn joined(notes: &[Note], repeat: bool) -> bool {
    notes.len() > 1
        && !repeat
        && notes.iter().all(|n| n.2.is_some())
        && notes.windows(2).all(|w| w[0].1 <= w[1].0 + 1e-8)
}
pub(super) fn body(notes: &[Note], repeat: bool) -> Timing {
    let merged = joined(notes, repeat);
    let spans = if merged {
        vec![(0, notes.last().unwrap().1)]
    } else {
        notes.iter().enumerate().map(|(i, n)| (i, n.1)).collect()
    };
    let parts = |weighted: bool| {
        if merged {
            let mut weights: Vec<usize> = notes
                .iter()
                .map(|n| {
                    n.2.as_deref()
                        .unwrap_or("")
                        .chars()
                        .enumerate()
                        .filter(|&(i, c)| i == 0 || !matches!(c, '\u{3099}' | '\u{309a}'))
                        .count()
                })
                .collect();
            if !weighted || weights.iter().all(|&n| n == 0) {
                weights.fill(1);
            }
            let total = weights.iter().sum::<usize>() as f64;
            let mut dist = 0;
            let parts: Vec<_> = notes
                .iter()
                .zip(weights)
                .enumerate()
                .map(|(i, (n, w))| {
                    let first = dist;
                    dist += w;
                    (i, n.1, first as f64 / total, dist as f64 / total)
                })
                .collect();
            let duration = notes.last().unwrap().1 - notes[0].0;
            if parts
                .iter()
                .any(|&(i, end, a, b)| (end - notes[i].0 - duration * (b - a)).abs() > 1e-9)
            {
                return parts;
            }
        }
        spans.iter().map(|&(i, end)| (i, end, 0., 1.)).collect()
    };
    Timing {
        checkpoints: parts(false),
        readings: parts(true),
        spans,
    }
}

/// Nonempty body range, repeat policy and its ordered source notes.
pub(super) type Unit = (bool, bool, Vec<Note>);
pub(super) fn reverse(units: &[Unit]) -> Vec<Vec<[f64; 2]>> {
    let mut windows = Vec::new();
    let mut result: Vec<Vec<_>> = units
        .iter()
        .map(|(visible, repeat, notes)| {
            let merged = joined(notes, *repeat);
            let count = if merged { 1 } else { notes.len() };
            let row: Vec<_> = notes.iter().take(count).map(|n| [n.0, n.1]).collect();
            if *visible {
                if merged {
                    windows.push([notes[0].0, notes.last().unwrap().1]);
                } else {
                    windows.extend_from_slice(&row);
                }
            }
            row
        })
        .collect();
    let mut windows = windows.into_iter();
    for (row, (visible, _, _)) in result.iter_mut().zip(units).rev() {
        if *visible {
            for t in row {
                *t = windows.next().unwrap();
            }
        }
    }
    result
}

pub(super) fn reading(
    start: f64,
    end: f64,
    count: usize,
    onset: Option<f64>,
    stop: f64,
) -> Vec<[f64; 2]> {
    let a = (1000. * start).round_ties_even();
    let b = (1000. * end).round_ties_even();
    let cut = |i: usize| {
        if i == 0 {
            start
        } else if i == count {
            end
        } else {
            start.max(end.min((a + ((b - a) * i as f64 / count as f64).floor()) / 1000.))
        }
    };
    (0..count)
        .map(|i| {
            let (a, b) = (cut(i), cut(i + 1));
            if a == b && onset == Some(a) {
                let t = ((a * 1000.).round_ties_even().div_euclid(10.) + 1.) / 100.;
                [stop.min(t); 2]
            } else {
                [a, b]
            }
        })
        .collect()
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Input {
    Reverse {
        units: Vec<Unit>,
    },
    Body {
        notes: Vec<Note>,
        #[serde(default)]
        repeat: bool,
    },
    Reading {
        start: f64,
        end: f64,
        count: usize,
        onset: Option<f64>,
        stop: f64,
    },
}
fn run(input: Input) -> Result<Value, &'static str> {
    Ok(match input {
        Input::Reverse { units } => json!(reverse(&units)),
        Input::Body { notes, repeat } => json!(body(&notes, repeat)),
        Input::Reading {
            start,
            end,
            count,
            onset,
            stop,
        } => {
            if count > 1_000_000 || end < start {
                return Err("invalid reading clock");
            }
            json!(reading(start, end, count, onset, stop))
        }
    })
}

/// # Safety
/// Input spans len JSON bytes and out is writable. Free the returned status-prefixed bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_unit_timing(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let r = serde_json::from_slice(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| run(r).map_err(str::to_owned));
    super::ass::response(r, &mut *out)
}

/// Normalized time of the Utopia attack peak, or zero for a note shorter
/// than one attack tick. The duration and attack cap are in milliseconds.
#[no_mangle]
pub extern "C" fn kara_utopia_peak(duration: f64) -> f64 {
    if duration <= 0. {
        return 0.;
    }
    let milliseconds = duration * 1000.;
    let attack = (milliseconds.round_ties_even() / 4.).floor().min(100.);
    attack / milliseconds
}
