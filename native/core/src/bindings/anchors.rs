//! Expand a rule into animation-factory calls in selection and authored note order.
use serde::Deserialize;
use std::slice;

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Anchor {
    Enter,
    Exit,
    Timing,
    AfterTiming,
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Source {
    timing: Vec<[f64; 2]>,
    delay: f64,
}

#[derive(Deserialize)]
struct Rule {
    anchor: Anchor,
    #[serde(default)]
    stagger: f64,
    targets: Vec<Source>,
    source: Option<Source>,
}
type Call = (usize, Option<[f64; 2]>, Option<f64>, f64);

impl Rule {
    fn calls(&self) -> Result<Vec<Call>, String> {
        if self.stagger < 0. {
            return Err("lyric stagger must be nonnegative seconds".into());
        }
        let mut calls = Vec::new();
        for (index, target) in self.targets.iter().enumerate() {
            let ordinal = if matches!(self.anchor, Anchor::Exit) {
                index as f64 + 1. - self.targets.len() as f64
            } else {
                index as f64
            };
            let stagger = self.stagger * ordinal;
            if !stagger.is_finite() {
                return Err("lyric stagger exceeds finite seconds".into());
            }
            if matches!(self.anchor, Anchor::Enter | Anchor::Exit) {
                calls.push((index, None, None, stagger));
                continue;
            }
            let source = self.source.as_ref().unwrap_or(target);
            let mut last = None::<(f64, f64)>;
            for &[a, b] in &source.timing {
                let (start, end) = (a + source.delay, b + source.delay);
                if a > b
                    || !start.is_finite()
                    || !end.is_finite()
                    || !(end - start).is_finite()
                    || !(b - a).is_finite()
                {
                    return Err("invalid lyric timing interval".into());
                }
                match self.anchor {
                    Anchor::Timing => {
                        calls.push((index, Some([start, end]), Some(end - start), stagger))
                    }
                    Anchor::AfterTiming if last.is_none_or(|(stop, _)| b > stop) => {
                        last = Some((b, b - a));
                    }
                    _ => {}
                }
            }
            if let Some((stop, note)) = last {
                let end = stop + source.delay;
                calls.push((index, Some([end, end]), Some(note), stagger));
            }
        }
        Ok(calls)
    }
}

/// # Safety
/// ptr spans len JSON bytes; free the result with kara_free_bytes using size.
#[no_mangle]
pub unsafe extern "C" fn kara_rule_clocks(ptr: *const u8, len: usize, size: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice::<Rule>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| r.calls());
    crate::ass::response(result, &mut *size)
}
