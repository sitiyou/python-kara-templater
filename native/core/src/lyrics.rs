//! Project timed Unicode text into body units, reading segments and cue anchors.
use serde_json::{json, Value};
use std::slice;

pub(super) type Span = (usize, usize, usize, f64, f64); // tag index, source bounds, absolute seconds
pub(super) type Reading = (usize, usize, &'static str);
pub(super) type Segment = (Span, Option<Reading>);

pub(super) fn resolve(
    tags: &[(usize, f64)],
    length: usize,
    start: f64,
) -> Result<Vec<Span>, String> {
    if start < 0. {
        return Err("timing start must be nonnegative".into());
    }
    let mut cursor = start;
    let mut spans = Vec::new();
    for (i, &(offset, duration)) in tags.iter().enumerate() {
        let end = tags.get(i + 1).map_or(length, |t| t.0);
        let stop = cursor + duration;
        if end > offset {
            if cursor < 0. || stop < cursor || !stop.is_finite() {
                return Err("invalid timing interval or source range".into());
            }
            spans.push((i, offset, end, cursor, stop));
        }
        cursor = stop;
    }
    Ok(spans)
}

#[derive(Default, serde::Serialize)]
pub(super) struct Body {
    #[serde(skip)]
    pub(super) size: usize,
    pub(super) slices: Vec<[usize; 4]>,
    pub(super) units: Vec<(usize, usize, Vec<Segment>)>,
    pub(super) cues: Vec<usize>,
}

impl Body {
    fn append(&mut self, a: usize, b: usize) {
        let start = self.size;
        self.size += b - a;
        self.slices.push([a, b, start, self.size]);
    }

    fn untimed(&mut self, chars: &[char], a: usize, b: usize, prefix: &str) -> Result<(), String> {
        if a == b {
            return Ok(());
        }
        if chars[a..b]
            .iter()
            .any(|c| matches!(c, '|' | '｜' | '#' | '＃'))
        {
            return Err(format!(
                "{prefix}ruby or continuation requires a timing tag"
            ));
        }
        let first = self.size;
        self.append(a, b);
        self.units.push((first, self.size, Vec::new()));
        Ok(())
    }
}

pub(super) fn project(
    text: &[char],
    spans: &[Span],
    cues: &[(String, usize)],
    record: &str,
    layout: bool,
) -> Result<Body, String> {
    let mut body = Body::default();
    let mut previous = spans.first().map_or(text.len(), |s| s.1);
    if previous > text.len() {
        return Err("invalid timing interval or source range".into());
    }
    body.untimed(text, 0, previous, &format!("record {record}: "))?;
    for &span @ (_, a, b, _, _) in spans {
        let value = text
            .get(a..b)
            .ok_or("invalid timing interval or source range")?;
        if a > previous {
            body.untimed(text, previous, a, "")?;
        }
        previous = b;
        let error = |reason: &str| format!("record {record}, text offset {a}: {reason}");
        let mut separators = value
            .iter()
            .enumerate()
            .filter(|(_, c)| matches!(c, '|' | '｜'));
        let separator = separators.next().map(|(i, _)| a + i);
        if separators.next().is_some() {
            return Err(error("multiple ruby separators"));
        }
        let split = separator.unwrap_or(b);
        let base = &text[a..split];
        let blank = |c: &char| matches!(c, ' ' | '\t');
        let mut visible = base.iter().filter(|c| !blank(c));
        let continuation = matches!(visible.next(), Some('#' | '＃')) && visible.next().is_none();
        if !continuation && base.iter().any(|c| matches!(c, '#' | '＃')) {
            return Err(error("continuation must be a standalone #"));
        }
        let ruby_end = if separator.is_some() {
            b - value.iter().rev().take_while(|c| blank(c)).count()
        } else {
            b
        };
        if continuation {
            if !body
                .units
                .last()
                .is_some_and(|(lo, hi, s)| lo < hi && !s.is_empty())
            {
                return Err(error("continuation needs a preceding timed text unit"));
            }
        } else {
            let first = body.size;
            body.append(a, split);
            if ruby_end < b {
                body.append(ruby_end, b);
            }
            body.units.push((first, body.size, Vec::new()));
        }
        let (lo, hi, segments) = body.units.last_mut().unwrap();
        let mut reading = None;
        if separator.is_some() {
            let mut start = split + 1;
            let mut mode = "join";
            if start < ruby_end && matches!(text[start], '!' | '！' | '<' | '＜' | '>' | '＞') {
                if layout {
                    mode = match text[start] {
                        '!' | '！' => "break",
                        '<' | '＜' => "spill",
                        _ => "join",
                    };
                }
                start += 1;
            }
            if lo == hi && start < ruby_end {
                return Err(error("ruby needs visible body text"));
            }
            reading = Some((start, ruby_end, mode));
        }
        segments.push((span, reading));
    }
    if previous < text.len() {
        body.untimed(text, previous, text.len(), "")?;
    }
    let mut anchors = Vec::new();
    for (id, offset) in cues {
        let anchor = if *offset == text.len() {
            body.size
        } else if *offset == 0 {
            0
        } else {
            let &[a, _, first, _] = body
                .slices
                .iter()
                .rev()
                .find(|[a, b, _, _]| a < b && a <= offset && offset <= b)
                .ok_or_else(|| {
                    format!(
                        "record {record}, cue {id}: anchor lies inside ruby or continuation syntax"
                    )
                })?;
            first + (offset - a)
        };
        anchors.push(anchor);
    }
    body.cues = anchors;
    Ok(body)
}

type Input = (
    String,
    Vec<(usize, f64)>,
    Vec<(String, usize)>,
    Option<isize>,
    f64,
    bool,
);

fn compile(bytes: &[u8], timing_only: bool) -> Result<Value, String> {
    let (text, tags, cues, record, start, layout): Input =
        serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
    let record = record.map_or_else(|| "None".to_string(), |i| i.to_string());
    if !timing_only && text.contains(['\r', '\n']) {
        return Err(format!(
            "record {record}: multiline lyric layout is not yet supported"
        ));
    }
    let chars: Vec<_> = text.chars().collect();
    let spans = resolve(&tags, chars.len(), start)?;
    if timing_only {
        Ok(json!(spans))
    } else {
        project(&chars, &spans, &cues, &record, layout).map(|projection| json!(projection))
    }
}

/// # Safety
/// Input spans len bytes of serialized source text, timing tags and anchors.
/// The returned status-prefixed JSON is released with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_project_lyrics(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    timing_only: u32,
) -> *mut u8 {
    super::ass::response(
        compile(slice::from_raw_parts(ptr, len), timing_only != 0),
        &mut *out,
    )
}
