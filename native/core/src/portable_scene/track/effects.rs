//! Bind lyric phrases once to shaped glyphs, then decorate the existing paint passes.
use super::{Draw, Error, TrackLayout};
use crate::{
    clips::FragmentClip,
    material::Clip,
    portable_scene::{Motion, layers::Layer},
};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

use super::selection::{Clock, Span, Target, body_clock};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fragment {
    mask: Option<Clip>,
    motion: Motion,
    clip: Option<FragmentClip>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Effect {
    relative_to: Option<Span>,
    binding: Option<String>,
    #[serde(default)]
    mode: Mode,
    sung_fill: Option<u32>,
    sung_outline: Option<u32>,
    span: Span,
    #[serde(default)]
    clock: Clock,
    #[serde(default)]
    clock_offset: f64,
    #[serde(default)]
    target: Target,
    material: Option<Clip>,
    motion: Option<Motion>,
    #[serde(default)]
    fragments: Vec<Fragment>,
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode {
    #[default]
    Add,
    Replace,
    Remove,
}
struct Piece {
    mask: Option<Rc<Clip>>,
    motion: Vec<Rc<Layer>>,
    clip: Option<FragmentClip>,
}
struct Bound {
    onset: f64,
    material: Option<Rc<Clip>>,
    motion: Vec<Rc<Layer>>,
    pieces: Vec<Piece>,
}
impl Effect {
    fn bind(&self, clock: [f64; 2]) -> Result<Bound, Error> {
        if clock[0] >= clock[1] {
            return Err("lyric effect requires a positive singing interval".into());
        }
        let pieces = self
            .fragments
            .iter()
            .map(|p| {
                if p.mask.is_none() && p.clip.is_none() {
                    return Err("fragment needs a geometric clip or shader mask".into());
                }
                if p.mask.as_ref().is_some_and(|m| !m.is_fragment_mask()) {
                    return Err("fragment mask needs target all, zero start and no duration".into());
                }
                Ok(Piece {
                    mask: p.mask.as_ref().map(|m| m.on_lyric(clock)),
                    motion: Layer::at_lyric(&p.motion, clock)?,
                    clip: p.clip.map(FragmentClip::validate).transpose()?,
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Animations {
    definitions: Vec<Animation>,
    instances: Vec<Instance>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Animation {
    dissolve: Option<super::stipple_dissolve::Dissolve>,
    motion: Option<Motion>,
    material: Option<Clip>,
}

// Positional wire record: source record, half-open body range, scene seconds, definition, optional fitted duration.
#[derive(Deserialize)]
struct Instance(
    usize,
    usize,
    usize,
    f64,
    usize,
    #[serde(default)] Option<f64>,
);

impl Animations {
    pub(super) fn dissolve(&self, index: usize) -> &super::stipple_dissolve::Dissolve {
        self.definitions[index].dissolve.as_ref().unwrap()
    }

    fn append(&self, plan: &TrackLayout, bindings: &mut Bindings) -> Result<(), Error> {
        for definition in &self.definitions {
            if let Some(spec) = &definition.dissolve {
                spec.validate()?;
            }
        }
        let mut cells = HashMap::new();
        for line in &plan.lines {
            for cell in &line.layout.body.cells {
                cells.insert((line.record, cell.start, cell.end), (&line.layout, cell));
            }
        }
        let mut templates = vec![None; self.definitions.len()];
        for &Instance(record, start, end, at, index, duration) in &self.instances {
            let definition = self.definitions.get(index).ok_or_else(|| {
                Error::Message(format!(
                    "unknown animation definition {index} on record {record}"
                ))
            })?;
            let &(layout, cell) = cells.get(&(record, start, end)).ok_or_else(|| {
                Error::Message(format!(
                    "record {record}: animation range {start}..{end} must match one shaped body glyph"
                ))
            })?;
            if duration.is_some_and(|d| !d.is_finite() || d <= 0.) {
                return Err("animation duration must be finite and positive".into());
            }
            if let Some(spec) = &definition.dissolve {
                bindings.dissolves.insert(
                    record,
                    cell.slot,
                    index,
                    at,
                    duration.unwrap_or(spec.feather),
                    spec.include_ruby,
                )?;
                if definition.motion.is_none() && definition.material.is_none() {
                    continue;
                }
            }
            let length = match duration {
                Some(length) => length,
                None => {
                    let [first, last] = body_clock(layout, cell)?;
                    last - first
                }
            };
            let clock = [at, at + length];
            if !clock[1].is_finite() || clock[1] <= at {
                return Err("lyric animation requires a positive singing interval".into());
            }
            let motion = match &definition.motion {
                Some(motion @ Motion::DeclaredLayers { .. }) => {
                    let template = match &mut templates[index] {
                        Some(template) => template,
                        slot => slot.insert(Layer::at_lyric(motion, [0., 1.])?),
                    };
                    Layer::place_template(template, at, duration.unwrap_or(1.))
                }
                Some(motion) => Layer::at_lyric(motion, clock)?,
                None if definition.material.is_some() => Vec::new(),
                None => return Err("empty lyric animation definition".into()),
            };
            // A callback may deliberately keep a cell past the fitted handoff.
            // Inferred singing durations are playback clocks, not new visibility requests.
            let mut end = duration.map(|_| clock[1]);
            if end.is_none() {
                if !matches!(
                    definition.motion,
                    Some(Motion::Glyph { duration: None, .. })
                ) {
                    end = motion
                        .iter()
                        .filter_map(|layer| layer.finish())
                        .reduce(f64::max);
                }
                if let Some(stop) = definition
                    .material
                    .as_ref()
                    .and_then(|clip| clip.finish(at))
                {
                    end = Some(end.map_or(stop, |t| t.max(stop)));
                }
            }
            if let Some(stop) = end {
                bindings.keep_until(record, cell.slot, stop);
            }
            let bound = Bound {
                onset: at,
                material: definition
                    .material
                    .as_ref()
                    .map(|clip| clip.on_animation(clock, duration)),
                motion,
                pieces: Vec::new(),
            };
            bindings
                .stacks
                .entry((record, cell.slot))
                .or_default()
                .push(Rc::new(bound));
        }
        Ok(())
    }
}

type TimedBindings = Vec<(usize, [f64; 2])>;

#[derive(Default)]
pub(super) struct Bindings {
    pub(super) dissolves: super::stipple_dissolve::Schedule,
    finishes: HashMap<(usize, usize), f64>,
    stacks: HashMap<(usize, usize), Vec<Rc<Bound>>>,
    pub(super) colors: super::paint::GlyphColors,
    display_clocks: HashMap<usize, [f64; 2]>,
}

impl Bindings {
    pub(super) fn keep_until(&mut self, record: usize, slot: usize, stop: f64) {
        self.finishes
            .entry((record, slot))
            .and_modify(|t| *t = t.max(stop))
            .or_insert(stop);
    }

    // Only extend the final paint pass. Earlier repeat windows, scanline overlays
    // and the row schedule must retain their original endpoints.
    pub(super) fn extend_draws(&self, plan: &TrackLayout, draws: &mut [Draw]) {
        if self.finishes.is_empty() {
            return;
        }
        let ends: HashMap<_, _> = plan
            .lines
            .iter()
            .map(|l| (l.record, l.display[1]))
            .collect();
        for draw in draws {
            let Some((record, slot, _)) = draw.lyric_cell else {
                continue;
            };
            let Some(&stop) = self.finishes.get(&(record, slot)) else {
                continue;
            };
            if draw.stop == ends[&record] && draw.clock_start.is_none() && draw.band.is_none() {
                draw.stop = draw.stop.max(stop);
            }
        }
    }

    pub(super) fn motions(&self, record: usize, slot: usize) -> Vec<(f64, Vec<Rc<Layer>>)> {
        self.stacks
            .get(&(record, slot))
            .into_iter()
            .flatten()
            .filter(|b| !b.motion.is_empty())
            .map(|b| (b.onset, b.motion.clone()))
            .collect()
    }

    pub fn needs_refit(&self, plan: &TrackLayout) -> bool {
        !self.display_clocks.is_empty()
            && plan.lines.iter().any(|l| {
                self.display_clocks
                    .get(&l.record)
                    .is_some_and(|t| *t != l.display)
            })
    }
    pub fn prepare(plan: &TrackLayout, output: &super::Output) -> Result<Self, Error> {
        let effects = &output.effects;
        let mut bindings = Self::default();
        let mut resolved: HashMap<(usize, usize), TimedBindings> = HashMap::new();
        for (index, effect) in effects.iter().enumerate() {
            let empty = effect.material.is_none()
                && effect.motion.is_none()
                && effect.fragments.is_empty()
                && effect.sung_fill.is_none()
                && effect.sung_outline.is_none();
            if empty != matches!(effect.mode, Mode::Remove) {
                return Err("empty lyric effect or removal with an operation".into());
            }
            if effect.binding.as_deref() == Some("")
                || !matches!(effect.mode, Mode::Add) && effect.binding.is_none()
            {
                return Err("lyric override needs a nonempty binding name".into());
            }
            let mut matched = false;
            for line in plan
                .lines
                .iter()
                .filter(|line| effect.span.applies_to(line, &effect.target))
            {
                matched = true;
                if matches!(effect.clock, Clock::Display | Clock::Release) {
                    bindings.display_clocks.insert(line.record, line.display);
                }
                let selected = effect
                    .span
                    .select(&line.layout, &effect.target, &effect.clock)
                    .map_err(|e| match e {
                        Error::Message(m) => Error::Message(format!("line {}: {m}", line.id)),
                        other => other,
                    })?;
                let reference = effect
                    .relative_to
                    .as_ref()
                    .map(|s| s.singing(line))
                    .transpose()?;
                for (slot, timing) in selected {
                    let timing = reference.unwrap_or(timing);
                    let t = match effect.clock {
                        Clock::Display => line.display,
                        Clock::Release => [timing[1], line.display[1]],
                        _ => timing,
                    };
                    let t = t.map(|seconds| seconds + effect.clock_offset);
                    let stack = resolved.entry((line.record, slot)).or_default();
                    let existing = effect.binding.as_ref().and_then(|id| {
                        stack
                            .iter()
                            .position(|(idx, _)| effects[*idx].binding.as_ref() == Some(id))
                    });
                    match (&effect.mode, existing) {
                        (Mode::Add, None) => stack.push((index, t)),
                        (Mode::Replace, Some(pos)) => stack[pos] = (index, t),
                        (Mode::Remove, Some(pos)) => {
                            stack.remove(pos);
                        }
                        _ => {
                            return Err(Error::Message(format!(
                                "binding {:?} {} on line {}, glyph {}",
                                effect.binding.as_deref().unwrap(),
                                if existing.is_some() {
                                    "already exists"
                                } else {
                                    "does not exist"
                                },
                                line.id,
                                slot
                            )));
                        }
                    }
                }
            }
            if !matched {
                return Err(Error::Message(format!(
                    "unknown lyric effect line or chapter, or no target glyphs: {:?} {:?}",
                    effect.span.line, effect.span.chapter
                )));
            }
        }
        let mut cache = HashMap::new();
        for (cell, stack) in resolved {
            let mut pieces = false;
            for (index, clock) in stack {
                let effect = &effects[index];
                if effect.sung_fill.is_some() || effect.sung_outline.is_some() {
                    let colors = bindings.colors.entry(cell).or_default();
                    colors.0 = effect.sung_fill.or(colors.0);
                    colors.1 = effect.sung_outline.or(colors.1);
                }
                if (effect.material.is_none()
                    && effect.motion.is_none()
                    && effect.fragments.is_empty())
                    || (matches!(effect.clock, Clock::Release) && clock[1] <= clock[0])
                {
                    continue;
                }
                if !effect.fragments.is_empty() && std::mem::replace(&mut pieces, true) {
                    return Err("multiple fragment sets select the same lyric glyph".into());
                }
                let bound = match cache.entry((index, clock.map(f64::to_bits))) {
                    std::collections::hash_map::Entry::Occupied(e) => Rc::clone(e.get()),
                    std::collections::hash_map::Entry::Vacant(e) => {
                        Rc::clone(e.insert(Rc::new(effect.bind(clock)?)))
                    }
                };
                bindings.stacks.entry(cell).or_default().push(bound);
            }
        }
        if let Some(animations) = &output.animations {
            animations.append(plan, &mut bindings)?;
        }
        Ok(bindings)
    }

    pub fn apply(&self, draws: &mut Vec<Draw>) {
        if self.stacks.is_empty() {
            return;
        }
        let input = std::mem::take(draws);
        draws.reserve(input.len());
        for draw in input {
            let Some((record, slot, face)) = draw.lyric_cell else {
                draws.push(draw);
                continue;
            };
            let Some(stack) = self.stacks.get(&(record, slot)) else {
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
            part.materials.extend(piece.mask.iter().cloned());
            part.fragment_clip = piece.clip;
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
