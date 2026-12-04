//! Resolve body ranges and their owned readings on the shaped lyric line.
use super::Error;
use crate::ruby_layout::source::EventLayout;
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Span {
    pub line: Option<String>,
    pub(super) chapter: Option<String>,
    phrase: Option<String>,
    bounds: Option<[usize; 2]>,
    reading: Option<String>,
    reading_occurrence: Option<Occurrence>,
    occurrence: Option<Occurrence>,
    #[serde(default)]
    boundary: Boundary,
}
#[derive(Deserialize)]
#[serde(untagged)]
enum Occurrence {
    Number(usize),
    All(AllMatches),
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum AllMatches {
    All,
}

#[derive(Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Boundary {
    #[default]
    Strict,
    Expand,
}

impl Span {
    pub(super) fn matches(&self, line: &super::TrackLine) -> bool {
        self.line.as_ref().is_none_or(|id| id == &line.id)
            && self
                .chapter
                .as_ref()
                .is_none_or(|chapter| Some(chapter) == line.chapter.as_ref())
    }
    pub(super) fn applies_to(&self, line: &super::TrackLine, target: &Target) -> bool {
        self.matches(line)
            && !(self.line.is_none()
                && self.phrase.is_none()
                && matches!(target, Target::Ruby)
                && line.layout.readings.is_empty())
    }
    pub(super) fn singing(&self, line: &super::TrackLine) -> Result<[f64; 2], Error> {
        if !self.matches(line) {
            return Err("clock reference must belong to the target line".into());
        }
        let slots = self.select(&line.layout, &Target::Body, &Clock::Span)?;
        Ok(slots.iter().fold(
            [f64::INFINITY, f64::NEG_INFINITY],
            |[a, b], (_, [lo, hi])| [a.min(*lo), b.max(*hi)],
        ))
    }

    pub(super) fn ranges(
        &self,
        layout: &EventLayout,
        target: &Target,
    ) -> Result<Vec<[usize; 2]>, Error> {
        let text = &layout.body.text;
        let mut ranges = match &self.phrase {
            Some(phrase) => self.find(text, phrase, self.occurrence.as_ref())?,
            None if self.occurrence.is_none() => vec![[0, text.chars().count()]],
            None => return Err("an occurrence needs a phrase".into()),
        };
        for interval in &mut ranges {
            let [start, end] = *interval;
            if let Some([lo, hi]) = self.bounds {
                if lo >= hi || hi > end - start {
                    return Err(Error::Message(format!(
                        "lyric slice {lo}..{hi} outside selected text {start}..{end}"
                    )));
                }
                *interval = [start + lo, start + hi];
            }
            if self.boundary == Boundary::Expand {
                loop {
                    let previous = *interval;
                    let mut include = |[lo, hi]: [usize; 2]| {
                        if lo < interval[1] && interval[0] < hi {
                            *interval = [lo.min(interval[0]), hi.max(interval[1])];
                        }
                    };
                    for c in &layout.body.cells {
                        include([c.start, c.end]);
                    }
                    if !matches!(target, Target::Body) {
                        for r in &layout.readings {
                            include(layout.range(r.unit));
                        }
                    }
                    if previous == *interval {
                        break;
                    }
                }
            }
        }
        if ranges.windows(2).any(|w| w[1][0] < w[0][1]) {
            return Err("expanded lyric matches overlap; select one occurrence".into());
        }
        Ok(ranges)
    }

    fn find(
        &self,
        text: &str,
        phrase: &str,
        occurrence: Option<&Occurrence>,
    ) -> Result<Vec<[usize; 2]>, Error> {
        if phrase.is_empty() || matches!(occurrence, Some(Occurrence::Number(0))) {
            return Err("lyric phrase must be nonempty and occurrence starts at one".into());
        }
        let length = phrase.chars().count();
        let hits: Vec<_> = if matches!(occurrence, Some(Occurrence::All(_))) {
            let mut skip_until = 0;
            text.char_indices()
                .enumerate()
                .filter_map(|(i, (byte, _))| {
                    if i < skip_until || !text[byte..].starts_with(phrase) {
                        return None;
                    }
                    skip_until = i + length;
                    Some([i, skip_until])
                })
                .collect()
        } else {
            let mut matches = text
                .char_indices()
                .enumerate()
                .filter(|(_, (byte, _))| text[*byte..].starts_with(phrase));
            let n = match occurrence {
                Some(Occurrence::Number(n)) => *n,
                _ => 1,
            };
            let hit = matches.nth(n - 1);
            if occurrence.is_none() && matches.next().is_some() {
                return Err(Error::Message(format!(
                    "ambiguous phrase {phrase:?}: select an occurrence"
                )));
            }
            hit.map(|(i, _)| [i, i + length]).into_iter().collect()
        };
        if hits.is_empty() {
            return Err(Error::Message(format!(
                "phrase {phrase:?} occurrence not found on {}",
                self.line.as_deref().unwrap_or("selected lines")
            )));
        }
        Ok(hits)
    }
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Clock {
    #[default]
    Syllable,
    Span,
    Release,
    Display,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Target {
    #[default]
    Both,
    Body,
    Ruby,
}

impl Span {
    pub(super) fn select(
        &self,
        layout: &EventLayout,
        target: &Target,
        clock_kind: &Clock,
    ) -> Result<Vec<(usize, [f64; 2])>, Error> {
        let mut selected = Vec::new();
        for range in self.ranges(layout, target)? {
            selected.extend(self.select_range(layout, target, clock_kind, range)?);
        }
        Ok(selected)
    }

    pub(super) fn select_range(
        &self,
        layout: &EventLayout,
        target: &Target,
        clock_kind: &Clock,
        [a, b]: [usize; 2],
    ) -> Result<Vec<(usize, [f64; 2])>, Error> {
        if self.reading.is_some() && matches!(target, Target::Body)
            || self.reading_occurrence.is_some() && self.reading.is_none()
        {
            return Err("reading filter needs a reading target and phrase".into());
        }
        let inside = |s, e| a <= s && e <= b;
        let overlaps = |s, e| s < b && a < e;
        let mut selected = Vec::new();
        for c in &layout.body.cells {
            if !overlaps(c.start, c.end) {
                continue;
            }
            if !inside(c.start, c.end) {
                return Err("lyric phrase splits a shaped cluster".into());
            }
            let u = c.unit.ok_or("missing lyric unit")?;
            let timing = &layout.clocks[u].timing;
            let clock = [
                timing.first().ok_or("untimed lyric unit")?[0],
                timing.last().unwrap()[1],
            ];
            if clock[0] == clock[1] && c.text.trim().is_empty() {
                continue; // An untimed separator contributes spacing but no ink.
            }
            selected.push((c.slot, clock));
        }
        if selected.is_empty() {
            return Err("lyric phrase has no shaped glyphs".into());
        }
        let span_clock = selected
            .iter()
            .fold([f64::INFINITY, f64::NEG_INFINITY], |[a, b], (_, t)| {
                [a.min(t[0]), b.max(t[1])]
            });
        if matches!(target, Target::Ruby) {
            selected.clear()
        }
        if !matches!(target, Target::Body) {
            let rows = layout
                .readings
                .iter()
                .filter(|r| {
                    let [s, e] = layout.range(r.unit);
                    overlaps(s, e)
                })
                .collect::<Vec<_>>();
            let filter = if let Some(phrase) = &self.reading {
                let text: String = rows.iter().map(|r| r.row.text.as_str()).collect();
                Some(self.find(&text, phrase, self.reading_occurrence.as_ref())?)
            } else {
                None
            };
            let mut offset = 0;
            for reading in rows {
                let [s, e] = layout.range(reading.unit);
                if !inside(s, e) {
                    return Err(Error::Message(format!(
                        "lyric phrase {a}..{b} splits a shared reading at {s}..{e}; select its whole unit, expand the boundary, or target body"
                    )));
                }
                for c in &reading.row.cells {
                    if let Some(hits) = &filter {
                        let (start, end) = (offset + c.start, offset + c.end);
                        let Some(&[lo, hi]) = hits.iter().find(|&&[lo, hi]| start < hi && lo < end)
                        else {
                            continue;
                        };
                        if (start < lo || end > hi) && self.boundary == Boundary::Strict {
                            return Err("reading phrase splits a shaped cluster".into());
                        }
                    }
                    selected.push((c.slot, c.timing.ok_or("untimed lyric reading")?));
                }
                offset += reading.row.text.chars().count();
            }
        }
        if selected.is_empty() {
            return Err("lyric phrase has no matching reading".into());
        }
        if matches!(clock_kind, Clock::Span | Clock::Release) {
            for (_, clock) in &mut selected {
                *clock = span_clock;
            }
        }
        Ok(selected)
    }
}

#[derive(Deserialize)]
pub(in crate::portable_scene) struct Query {
    span: Span,
    #[serde(default)]
    target: Target,
}

impl Query {
    pub(in crate::portable_scene) fn measure(
        &self,
        plan: &super::TrackLayout,
    ) -> Result<serde_json::Value, Error> {
        let mut lines = plan.lines.iter().filter(|line| self.span.matches(line));
        let line = lines.next().ok_or("no lyric line matches measurement")?;
        if lines.next().is_some() {
            return Err("measurement must select exactly one lyric line".into());
        }
        let layout = &line.layout;
        let selected = self.span.select(layout, &self.target, &Clock::Syllable)?;
        let readings: Vec<_> = layout
            .readings
            .iter()
            .flat_map(|row| row.row.cells.iter().map(move |c| (row.unit, c)))
            .collect();
        let mut glyphs = Vec::with_capacity(selected.len());
        let mut limits = [
            f64::INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NEG_INFINITY,
        ];
        let mut timing = [f64::INFINITY, f64::NEG_INFINITY];
        for (slot, t) in selected {
            let (cell, body, unit) = if let Some(c) = layout.body.cells.get(slot) {
                (c, true, c.unit.ok_or("missing glyph unit")?)
            } else {
                let (unit, c) = readings[slot - layout.body.cells.len()];
                (c, false, unit)
            };
            let [dx, dy] = line.position;
            let canvas = |[x, y, w, h]: [f64; 4]| [x + dx, y + dy, w, h];
            let [x, y, w, h] = canvas(cell.bounds);
            limits = [
                limits[0].min(x),
                limits[1].min(y),
                limits[2].max(x + w),
                limits[3].max(y + h),
            ];
            timing = [timing[0].min(t[0]), timing[1].max(t[1])];
            let [cx, cy, cw, ch] = cell.bounds;
            glyphs.push(serde_json::json!({"text":cell.text,"role":if body {"body"} else {"ruby"},
                "bounds":[x,y,w,h],"ink":cell.ink.map(canvas),"baseline":cell.baseline + dy,
                "localCenter":[cx+cw/2.-cell.position[0],cy+ch/2.-cell.position[1]],
                "timing":t,"bodyRange":if body { [cell.start,cell.end] } else {layout.range(unit)}
            }));
        }
        let [x, y, r, b] = limits;
        Ok(
            serde_json::json!({"line":line.id,"bounds":[x,y,r-x,b-y],"timing":timing,"display":line.display,"glyphs":glyphs}),
        )
    }
}
