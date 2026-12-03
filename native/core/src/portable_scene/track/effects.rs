//! Bind lyric phrases once to shaped glyphs, then decorate the existing paint passes.
use super::{Draw, Error, TrackLayout};
use crate::{
    material::Clip,
    portable_scene::{layers::Layer, Motion},
    ruby_layout::source::EventLayout,
};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

#[derive(Deserialize)]
struct Span {
    line: String,
    phrase: String,
    occurrence: Option<usize>,
}
impl Span {
    fn range(&self, text: &str) -> Result<[usize; 2], Error> {
        if self.phrase.is_empty() || self.occurrence == Some(0) {
            return Err("lyric phrase must be nonempty and occurrence starts at one".into());
        }
        let mut matches = text
            .char_indices()
            .filter(|(i, _)| text[*i..].starts_with(&self.phrase));
        let (byte, _) = matches
            .nth(self.occurrence.unwrap_or(1) - 1)
            .ok_or_else(|| {
                Error::Message(format!(
                    "phrase {:?} occurrence not found on {}",
                    self.phrase, self.line
                ))
            })?;
        if self.occurrence.is_none() && matches.next().is_some() {
            return Err(Error::Message(format!(
                "ambiguous phrase {:?} on {}: select an occurrence",
                self.phrase, self.line
            )));
        }
        let start = text[..byte].chars().count();
        Ok([start, start + self.phrase.chars().count()])
    }
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Clock {
    #[default]
    Syllable,
    Span,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Target {
    #[default]
    Both,
    Body,
    Ruby,
}

#[derive(Deserialize)]
struct Fragment {
    mask: Clip,
    motion: Motion,
}
#[derive(Deserialize)]
pub(super) struct Effect {
    span: Span,
    #[serde(default)]
    clock: Clock,
    #[serde(default)]
    target: Target,
    material: Option<Clip>,
    motion: Option<Motion>,
    #[serde(default)]
    fragments: Vec<Fragment>,
}

struct Piece {
    mask: Rc<Clip>,
    motion: Vec<Rc<Layer>>,
}
struct Bound {
    onset: f64,
    material: Option<Rc<Clip>>,
    motion: Vec<Rc<Layer>>,
    pieces: Vec<Piece>,
}
impl Effect {
    fn select(&self, layout: &EventLayout) -> Result<Vec<(usize, [f64; 2])>, Error> {
        let [a, b] = self.span.range(&layout.body.text)?;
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
        if matches!(self.target, Target::Ruby) {
            selected.clear()
        }
        if !matches!(self.target, Target::Body) {
            for reading in &layout.readings {
                let [s, e] = layout.range(reading.unit);
                if !overlaps(s, e) {
                    continue;
                }
                if !inside(s, e) {
                    return Err("lyric phrase splits a shared reading; select its whole unit or target body".into());
                }
                for c in &reading.row.cells {
                    selected.push((c.slot, c.timing.ok_or("untimed lyric reading")?));
                }
            }
        }
        if selected.is_empty() {
            return Err("lyric phrase has no matching reading".into());
        }
        if matches!(self.clock, Clock::Span) {
            for (_, clock) in &mut selected {
                *clock = span_clock;
            }
        }
        Ok(selected)
    }

    fn bind(&self, clock: [f64; 2]) -> Result<Bound, Error> {
        if clock[0] >= clock[1] {
            return Err("lyric effect requires a positive singing interval".into());
        }
        let pieces = self
            .fragments
            .iter()
            .map(|p| {
                if !p.mask.is_fragment_mask() {
                    return Err("fragment mask needs target all, zero start and no duration".into());
                }
                Ok(Piece {
                    mask: p.mask.on_lyric(clock),
                    motion: Layer::at_lyric(&p.motion, clock)?,
                })
            })
            .collect::<Result<_, Error>>()?;
        Ok(Bound {
            onset: clock[0],
            material: self.material.as_ref().map(|c| c.on_lyric(clock)),
            motion: self
                .motion
                .as_ref()
                .map(|m| Layer::at_lyric(m, clock))
                .transpose()?
                .unwrap_or_default(),
            pieces,
        })
    }
}

#[derive(Default)]
pub(super) struct Bindings(HashMap<(usize, usize), Vec<Rc<Bound>>>);

impl Bindings {
    pub fn prepare(plan: &TrackLayout, effects: &[Effect]) -> Result<Self, Error> {
        let mut bindings = Self::default();
        for effect in effects {
            if effect.material.is_none() && effect.motion.is_none() && effect.fragments.is_empty() {
                return Err("empty lyric effect".into());
            }
            let line = plan
                .lines
                .iter()
                .find(|l| l.id == effect.span.line)
                .ok_or_else(|| {
                    Error::Message(format!("unknown lyric effect line: {}", effect.span.line))
                })?;
            let mut clocks = HashMap::new();
            for (slot, t) in effect.select(&line.layout)? {
                let key = t.map(f64::to_bits);
                let bound = match clocks.entry(key) {
                    std::collections::hash_map::Entry::Occupied(e) => Rc::clone(e.get()),
                    std::collections::hash_map::Entry::Vacant(e) => {
                        Rc::clone(e.insert(Rc::new(effect.bind(t)?)))
                    }
                };
                let stack = bindings.0.entry((line.record, slot)).or_default();
                if !bound.pieces.is_empty() && stack.iter().any(|other| !other.pieces.is_empty()) {
                    return Err("multiple fragment sets select the same lyric glyph".into());
                }
                stack.push(bound);
            }
        }
        Ok(bindings)
    }

    pub fn apply(&self, draws: &mut Vec<Draw>) {
        if self.0.is_empty() {
            return;
        }
        let input = std::mem::take(draws);
        draws.reserve(input.len());
        for draw in input {
            let Some((record, slot, face)) = draw.lyric_cell else {
                draws.push(draw);
                continue;
            };
            let Some(stack) = self.0.get(&(record, slot)) else {
                draws.push(draw);
                continue;
            };
            // The common material-only case neither splits nor duplicates the original draw.
            let mut draw = draw;
            let mut effects = stack.iter().peekable();
            while let Some(bound) = effects.next_if(|b| b.motion.is_empty() && b.pieces.is_empty())
            {
                bound.paint(&mut draw, face);
            }
            let Some(first) = effects.next() else {
                draws.push(draw);
                continue;
            };
            let mut copies = Vec::new();
            first.apply(draw, face, &mut copies);
            for bound in effects {
                let mut next = Vec::new();
                for draw in copies {
                    bound.apply(draw, face, &mut next);
                }
                copies = next;
            }
            draws.extend(copies);
        }
    }
}

impl Bound {
    fn paint(&self, draw: &mut Draw, face: bool) {
        if let Some(clip) = self.material.as_ref().filter(|c| face || !c.is_fill()) {
            draw.materials.push(clip.clone());
        }
    }

    fn apply(&self, mut draw: Draw, face: bool, out: &mut Vec<Draw>) {
        self.paint(&mut draw, face);
        // Visibility gates preserve the clocks of the original sweep, bands and materials.
        let [start, stop] = draw.ancestry.visible.unwrap_or([draw.first, draw.stop]);
        if (self.motion.is_empty() && self.pieces.is_empty()) || stop <= self.onset {
            out.push(draw);
            return;
        }
        if start < self.onset {
            let mut before = draw.clone();
            before.ancestry.visible = Some([start, self.onset]);
            out.push(before);
            draw.ancestry.visible = Some([self.onset, stop]);
        }
        append_motion(&mut draw, &self.motion);
        if self.pieces.is_empty() {
            out.push(draw);
            return;
        }
        for piece in &self.pieces {
            let mut part = draw.clone();
            part.materials.push(piece.mask.clone());
            append_motion(&mut part, &piece.motion);
            out.push(part);
        }
    }
}

fn append_motion(draw: &mut Draw, extra: &[Rc<Layer>]) {
    if extra.is_empty() {
        return;
    }
    let motion = draw
        .motion
        .get_or_insert_with(|| Motion::Layers { layers: Vec::new() });
    let Motion::Layers { layers } = motion else {
        unreachable!("track glyphs use composed motion")
    };
    layers.extend_from_slice(extra);
}
