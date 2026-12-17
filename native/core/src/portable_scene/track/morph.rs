//! Resolve both endpoint appearances while the track still has its fonts and measured cells.
use super::{Brush, Draw, Error, Font, Glow, PlacedCell, Rim, Role, TrackLayout, TrackLine};
use crate::{
    gradient::{Axis, Gradient},
    path::{self, Contour},
    portable_scene::{shapes::Source, GlslProgram, Plane, ShaderPaint},
    transitions::preset::{MorphMatching, MorphStyle},
};
use serde::Deserialize;
use std::collections::{BTreeMap, VecDeque};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(in crate::portable_scene) struct Link {
    pub(super) source: Target,
    pub(super) target: Target,
    #[serde(default)]
    pub(super) style: MorphStyle,
    #[serde(default)]
    pub(super) matching: MorphMatching,
    #[serde(default)]
    pub(super) transform_mismatches: bool,
    #[serde(default)]
    pub(super) accent: Option<u32>,
    pub(super) particle_shape: Option<path::ParticleShape>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Target {
    track: Option<String>,
    line: String,
}

impl Target {
    pub(super) fn local(line: String) -> Self {
        Self { track: None, line }
    }
}

impl std::fmt::Display for Target {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if let Some(track) = &self.track {
            write!(f, "{track:?}/")?;
        }
        write!(f, "{:?}", self.line)
    }
}

// A line may be the incoming endpoint of one handoff and the outgoing endpoint of another.
type LineEndpoints = BTreeMap<String, [Endpoint; 2]>;

#[derive(Default)]
pub(in crate::portable_scene) struct Endpoints {
    unqualified: LineEndpoints,
    qualified: BTreeMap<String, LineEndpoints>,
}

pub(super) struct Row {
    pub(super) time: f64,
    pub(super) glyphs: [Vec<Glyph>; 2],
}

#[derive(Default)]
enum Endpoint {
    #[default]
    Unrequested,
    Requested { match_shapes: bool },
    Captured(Row),
}
pub(super) struct Glyph {
    pub(super) path: Vec<Contour>,
    signature: Option<Vec<i32>>,
    pub(super) brush: Brush,
    pub(super) rim: Rim,
    pub(super) glow: Glow,
    pub(super) gradient: Option<Gradient>,
    pub(super) shape: std::rc::Rc<super::Shape>,
    pub(super) pose: [f64; 6],
    pub(super) bounds: [f64; 4],
}

impl Endpoints {
    pub(in crate::portable_scene) fn request(&mut self, link: &Link) {
        for (state, target) in [&link.source, &link.target].into_iter().enumerate() {
            let rows = match &target.track {
                Some(id) => self.qualified.entry(id.clone()).or_default(),
                None => &mut self.unqualified,
            };
            let slot = &mut rows.entry(target.line.clone()).or_default()[state];
            let match_shapes = link.matching == MorphMatching::Shape
                || matches!(slot, Endpoint::Requested { match_shapes: true });
            *slot = Endpoint::Requested { match_shapes };
        }
    }
    pub(super) fn capture(
        &mut self,
        track: Option<&str>,
        plan: &TrackLayout,
        roles: [&Role; 2],
        rims: [Option<Rim>; 2],
        glows: [Option<Glow>; 2],
        fonts: &[&Font],
    ) -> Result<(), Error> {
        let qualified = track.and_then(|id| self.qualified.get_mut(id));
        for rows in std::iter::once(&mut self.unqualified).chain(qualified) {
            if rows.is_empty() {
                continue;
            }
            for line in &plan.lines {
                let Some(pair) = rows.get_mut(&line.id) else {
                    continue;
                };
                for (index, slot) in pair.iter_mut().enumerate() {
                    let match_shapes = match slot {
                        Endpoint::Unrequested => continue,
                        Endpoint::Captured(_) => {
                            return Err(Error::Message(format!(
                                "ambiguous lyric morph line {:?}; specify its track with LineRef",
                                line.id
                            )));
                        }
                        Endpoint::Requested { match_shapes } => *match_shapes,
                    };
                    let waiting = index == 1;
                    let state = usize::from(!waiting);
                    let glyph = |role: &Role, cell: &PlacedCell| {
                        let paint = usize::from(!waiting && role.after.is_some());
                        Glyph::capture(
                            role,
                            line,
                            cell,
                            waiting,
                            (rims[paint], glows[paint]),
                            fonts,
                            match_shapes,
                        )
                    };
                    let body = line
                        .layout
                        .body
                        .cells
                        .iter()
                        .filter_map(|c| glyph(roles[0], c).transpose())
                        .collect::<Result<_, _>>()?;
                    let ruby = line
                        .layout
                        .readings
                        .iter()
                        .flat_map(|r| &r.row.cells)
                        .filter_map(|c| glyph(roles[1], c).transpose())
                        .collect::<Result<_, _>>()?;
                    *slot = Endpoint::Captured(Row {
                        time: line.display[state],
                        glyphs: [body, ruby],
                    });
                }
            }
        }
        Ok(())
    }

    pub(in crate::portable_scene) fn transition(&self, link: &Link) -> Result<Vec<Draw>, Error> {
        if link.style == MorphStyle::Stipple && link.matching != MorphMatching::Order {
            return Err("matching requires path morph style".into());
        }
        if link.accent.is_some() && link.style != MorphStyle::Stipple {
            return Err("accent requires stipple morph style".into());
        }
        if link.particle_shape.is_some() && link.style != MorphStyle::Stipple {
            return Err("particleShape requires stipple morph style".into());
        }
        if link.transform_mismatches && link.matching != MorphMatching::Shape {
            return Err("transformMismatches requires shape matching".into());
        }
        let row = |target: &Target, state: usize| {
            let rows = match &target.track {
                Some(id) => self.qualified.get(id),
                None => Some(&self.unqualified),
            };
            let endpoint = rows
                .and_then(|rows| rows.get(&target.line))
                .map(|pair| &pair[state]);
            match endpoint {
                Some(Endpoint::Captured(row)) => Ok(row),
                _ => Err(Error::Message(format!(
                    "add the sibling track before its lyric morph: {target}"
                ))),
            }
        };
        let source = row(&link.source, 0)?;
        let target = row(&link.target, 1)?;
        if source.time >= target.time {
            return Err("lyric morph needs a positive display gap".into());
        }
        let window = [source.time, target.time];
        if link.style == MorphStyle::Stipple {
            return super::stipple::transition(
                source, target, window, link.accent, link.particle_shape.clone(),
            );
        }
        let mut draws = Vec::new();
        if link.matching == MorphMatching::Shape {
            for (from, to) in source.glyphs.iter().zip(&target.glyphs) {
                let mut pairs = shape_pairs(
                    from.iter().map(|glyph| glyph.signature.as_deref()),
                    to.iter().map(|glyph| glyph.signature.as_deref()),
                );
                if link.transform_mismatches {
                    morph_unmatched(&mut pairs);
                }
                for GlyphPair {
                    indices: [source, target],
                    visible,
                } in pairs
                {
                    let glyph = source.map(|i| &from[i]);
                    let next = target.map(|i| &to[i]);
                    let current = glyph.or(next).expect("a shape pair has an endpoint");
                    draws.push(current.draw(next.unwrap_or(current), window, visible)?);
                }
            }
            return Ok(draws);
        }
        for role in 0..source.glyphs.len() {
            let count = source.glyphs[role].len().max(target.glyphs[role].len());
            for slot in 0..count {
                let (from, show_from) = source.glyph(role, slot, count);
                let (to, show_to) = target.glyph(role, slot, count);
                // A completely blank line has no shape to contribute.
                if let (Some(first), Some(last)) = (from.or(to), to.or(from)) {
                    draws.push(first.draw(last, window, [show_from, show_to])?);
                }
            }
        }
        Ok(draws)
    }
}

#[derive(Debug, PartialEq, Eq)]
struct GlyphPair {
    indices: [Option<usize>; 2],
    visible: [bool; 2],
}

impl GlyphPair {
    fn new(source: Option<usize>, target: Option<usize>) -> Self {
        let indices = [source, target];
        Self {
            indices,
            visible: indices.map(|index| index.is_some()),
        }
    }
}

fn shape_pairs<'a>(
    source: impl Iterator<Item = Option<&'a [i32]>>,
    target: impl ExactSizeIterator<Item = Option<&'a [i32]>>,
) -> Vec<GlyphPair> {
    let mut matched = vec![false; target.len()];
    let mut by_shape = BTreeMap::<_, VecDeque<_>>::new();
    for (i, key) in target.enumerate() {
        if let Some(key) = key {
            by_shape.entry(key).or_default().push_back(i);
        }
    }
    let mut pairs: Vec<_> = source
        .enumerate()
        .map(|(i, key)| {
            let dest = key
                .and_then(|key| by_shape.get_mut(key))
                .and_then(VecDeque::pop_front);
            if let Some(j) = dest {
                matched[j] = true;
            }
            GlyphPair::new(Some(i), dest)
        })
        .collect();
    pairs.extend(
        matched
            .into_iter()
            .enumerate()
            .filter_map(|(j, used)| (!used).then_some(GlyphPair::new(None, Some(j)))),
    );
    pairs
}

fn morph_unmatched(pairs: &mut Vec<GlyphPair>) {
    let mut sources = Vec::new();
    let mut targets = Vec::new();
    for pair in pairs.iter() {
        match pair.indices {
            [Some(source), None] => sources.push(source),
            [None, Some(target)] => targets.push(target),
            _ => (),
        }
    }
    // With no destination (or no source), the remaining glyphs still fade.
    if sources.is_empty() || targets.is_empty() {
        return;
    }
    pairs.retain(|pair| pair.visible == [true, true]);
    let count = sources.len().max(targets.len());
    for slot in 0..count {
        let (source, show_source) = repeat_index(slot, sources.len(), count);
        let (target, show_target) = repeat_index(slot, targets.len(), count);
        pairs.push(GlyphPair {
            indices: [Some(sources[source]), Some(targets[target])],
            visible: [show_source, show_target],
        });
    }
}

impl Row {
    fn glyph(&self, role: usize, slot: usize, count: usize) -> (Option<&Glyph>, bool) {
        let glyphs = &self.glyphs[role];
        if glyphs.is_empty() {
            // A new reading branches from the departing text when it has no reading.
            let other = &self.glyphs[1 - role];
            return (other.get(slot * other.len() / count), false);
        }
        let (index, first_copy) = repeat_index(slot, glyphs.len(), count);
        (Some(&glyphs[index]), first_copy)
    }
}

// Expand the shorter sequence in reading order. Its extra copies start (or end)
// on the same full contour, with only the first copy visible at that endpoint.
fn repeat_index(slot: usize, len: usize, count: usize) -> (usize, bool) {
    let index = slot * len / count;
    (index, slot == 0 || (slot - 1) * len / count != index)
}

impl Glyph {
    fn capture(
        role: &Role,
        line: &TrackLine,
        cell: &PlacedCell,
        waiting: bool,
        (rim, glow): (Option<Rim>, Option<Glow>),
        fonts: &[&Font],
        match_shapes: bool,
    ) -> Result<Option<Self>, Error> {
        if cell.text.trim().is_empty() {
            return Ok(None);
        }
        let waiting = waiting || role.after.is_none();
        let (brush, gradient) = role.face_paint(cell, line, waiting);
        let draw = role.draw_rules(cell, line, line.display, brush, &[], false);
        let shape = draw.shape.unwrap();
        let path = match &shape.source {
            Source::Text(t) => t.contours(fonts).map_err(Error::Message)?,
            Source::Guide(p) => p.to_vec(),
            _ => return Err("expected a lyric glyph".into()),
        };
        if path.is_empty() {
            return Ok(None);
        }
        let signature = if match_shapes {
            path::morph::shape_signature(&path)
        } else {
            None
        };
        let path: Vec<_> = path.into_iter().map(|c| c.placed(draw.transform)).collect();
        let bounds = path::bounds(&path);
        Ok(Some(Self {
            path,
            signature,
            brush,
            gradient,
            shape,
            pose: draw.transform,
            rim: rim.unwrap_or_default(),
            glow: glow.unwrap_or_default(),
            bounds,
        }))
    }

    fn padding(&self) -> f64 {
        let b = self.brush;
        (b.border + self.rim.width + 3. * b.blur + b.shadow[0].abs().max(b.shadow[1].abs()))
            .max(self.glow.border + 3. * self.glow.blur)
    }

    fn pack(&self, data: &mut Vec<f32>) {
        let b = self.brush;
        let start = data.len();
        data.extend(
            [
                b.border,
                b.blur,
                self.rim.width,
                self.glow.border,
                self.glow.blur,
                b.shadow[0],
                b.shadow[1],
            ]
            .map(|v| v as f32),
        );
        for (value, opacity) in [
            (b.color, 1.),
            (b.outline_color, 1.),
            (self.rim.color, f64::from(self.rim.width > 0.)),
            (self.glow.color, self.glow.opacity),
            (b.shadow_color, f64::from(b.shadow != [0.; 2])),
        ] {
            let [r, g, blue, t] = value.to_be_bytes();
            data.extend([r, g, blue].map(|n| f32::from(n) / 255.));
            data.push((opacity * (1. - f64::from(t) / 255.)) as f32);
        }
        // Gradient directory, inverse projection onto the local gradient axis, glyph bounds.
        data.extend([0.; 5]);
        data.extend(self.bounds.map(|v| v as f32));
        if let Some(g) = &self.gradient {
            let [a, b, c, d, x, y] = self.pose;
            let det = a * d - b * c;
            if det.abs() < 1e-12 {
                return;
            }
            let [u, v] = match g.axis {
                Axis::X => [d / det, -c / det],
                Axis::Y => [-b / det, a / det],
            };
            data[start + 29..start + 32].copy_from_slice(&[u, v, -u * x - v * y].map(|v| v as f32));
            for (i, ramp) in [&g.fill, &g.outline].into_iter().enumerate() {
                if let Some(stops) = ramp {
                    data[start + 27 + i] = (data.len() - start) as f32;
                    data.extend(crate::gradient::packed_stops(stops));
                }
            }
        }
    }

    fn draw(
        &self,
        target: &Self,
        [first, stop]: [f64; 2],
        visible: [bool; 2],
    ) -> Result<Draw, Error> {
        let geom = path::morph::prepare(
            &self.path,
            &target.path,
            (stop - first) as f32,
            7,
            self.padding().max(target.padding()) as f32,
        )?;
        let mut data = vec![5., 0., 0., f32::from(visible[0]), f32::from(visible[1])];
        self.pack(&mut data);
        data[1] = data.len() as f32;
        target.pack(&mut data);
        data[2] = data.len() as f32;
        data.extend(geom.data);
        let [x, y, w, h] = geom.bounds;
        Ok(Draw {
            first,
            stop,
            transform: crate::portable_scene::identity(),
            opacity: 1.,
            _nested: (),
            animated_border: false,
            lyric_cell: None,
            wipe_waiting: false,
            fragment_clip: None,
            ancestry: Default::default(),
            layer_refs: None,
            layer_stack: None,
            material_refs: None,
            clock_start: None,
            clip_ref: None,
            shape_ref: None,
            band: None,
            sweep: None,
            shape: None,
            gradient: None,
            clip: None,
            motion: None,
            materials: vec![],
            planes: vec![Plane {
                x,
                y,
                width: w as u32,
                height: h as u32,
                offset: 0,
                length: 0,
                solid: true,
                color: 0xffffff00,
                kind: 0,
            }],
            paint: Some(ShaderPaint {
                program: GlslProgram {
                    source: include_str!("../../../shaders/lyric_transform.glsl").into(),
                    functions: include_str!("../../../shaders/lyric_transform_functions.glsl")
                        .into(),
                },
                parameters: data.into(),
                mask: None,
                border: 0.,
            }),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::{morph_unmatched, repeat_index, shape_pairs, GlyphPair};

    #[test]
    fn repeated_shapes_pair_once_in_reading_order() {
        let a = Some([1].as_slice());
        let b = Some([2].as_slice());
        let c = Some([3].as_slice());
        assert_eq!(
            shape_pairs([a, b, a, a, None].into_iter(), [a, c, a, None].into_iter()),
            [
                GlyphPair::new(Some(0), Some(0)),
                GlyphPair::new(Some(1), None),
                GlyphPair::new(Some(2), Some(2)),
                GlyphPair::new(Some(3), None),
                GlyphPair::new(Some(4), None),
                GlyphPair::new(None, Some(1)),
                GlyphPair::new(None, Some(3)),
            ]
        );
    }

    #[test]
    fn unequal_unmatched_counts_branch_without_reusing_a_shape_match() {
        let mut pairs = vec![
            GlyphPair::new(Some(0), Some(2)),
            GlyphPair::new(Some(1), None),
            GlyphPair::new(None, Some(0)),
            GlyphPair::new(None, Some(1)),
        ];
        morph_unmatched(&mut pairs);
        assert_eq!(
            pairs,
            [
                GlyphPair::new(Some(0), Some(2)),
                GlyphPair::new(Some(1), Some(0)),
                GlyphPair {
                    indices: [Some(1), Some(1)],
                    visible: [false, true],
                },
            ]
        );
    }

    #[test]
    fn one_sided_mismatches_still_fade() {
        let mut pairs = vec![GlyphPair::new(Some(0), Some(0)), GlyphPair::new(None, Some(1))];
        morph_unmatched(&mut pairs);
        assert_eq!(
            pairs,
            [GlyphPair::new(Some(0), Some(0)), GlyphPair::new(None, Some(1))]
        );
    }

    #[test]
    fn shorter_line_reuses_neighbors_in_reading_order() {
        let expanded = |len, count| {
            (0..count)
                .map(|s| repeat_index(s, len, count))
                .collect::<Vec<_>>()
        };
        assert_eq!(
            expanded(2, 5),
            [(0, true), (0, false), (0, false), (1, true), (1, false)]
        );
        assert_eq!(expanded(3, 3), [(0, true), (1, true), (2, true)]);
        assert_eq!(expanded(1, 3), [(0, true), (0, false), (0, false)]);
    }
}
