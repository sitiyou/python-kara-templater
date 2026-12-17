//! Lower source tracks and ordinary draws in the caller's painter order before atlas packing.
mod handoffs;
mod input;
use super::{track, Draw, Error, Font, Scene};
use crate::row_layout::source::Source;
pub(super) use input::{reject_mixed, Input};
use serde::Deserialize;
use serde_json::{Map, Value};
use std::collections::{btree_map::Entry, BTreeMap};

#[derive(Clone, Copy, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum LayoutRole {
    #[default]
    Vocal,
    Overlay,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct TrackLayer {
    id: Option<String>,
    #[serde(default)]
    layout_role: LayoutRole,
    source: Option<Source>,
    source_ref: Option<usize>,
    pub(super) layout: Map<String, Value>,
    #[serde(default)]
    pub(super) output: Map<String, Value>,
    pub(super) fonts: Option<Vec<usize>>,
    #[serde(default)]
    pub(super) ruby_fonts: Vec<usize>,
    #[allow(dead_code)]
    #[serde(default)]
    pub(super) font: Option<super::fonts::FontSpec>,
    #[allow(dead_code)]
    #[serde(default)]
    pub(super) ruby_font: Option<super::fonts::FontSpec>,
}
impl TrackLayer {
    pub(super) fn lyrics<'a>(&'a self, sources: &'a [Source]) -> Result<&'a Source, Error> {
        match (&self.source, self.source_ref) {
            (Some(source), None) => Ok(source),
            (None, Some(index)) => sources.get(index).ok_or_else(|| "unknown lyric source index".into()),
            _ => Err("track requires exactly one of source or sourceRef".into()),
        }
    }

    fn prepare(
        mut self,
        fonts: &[&Font],
        paths: &BTreeMap<String, Vec<crate::path::Contour>>,
        sources: &[Source],
    ) -> Result<track::Prepared, Error> {
        let mut track = match self.layout.remove("track") {
            None => Map::new(),
            Some(Value::Object(track)) => track,
            Some(_) => return Err("expected track layout options".into()),
        };
        track.insert("layout".into(), Value::Object(std::mem::take(&mut self.layout)));
        track.insert("output".into(), Value::Object(std::mem::take(&mut self.output)));
        let input: track::Input = serde_json::from_value(Value::Object(track))
            .map_err(|e| Error::Message(e.to_string()))?;
        let indices = self.fonts.take().unwrap_or_else(|| (0..fonts.len()).collect());
        let ruby_fonts = std::mem::take(&mut self.ruby_fonts);
        let mut prepared = input.prepare(self.lyrics(sources)?, fonts, indices, ruby_fonts, paths)?;
        prepared.id = self.id;
        prepared.layout_role = self.layout_role;
        Ok(prepared)
    }
}

pub(super) fn merge_programs<T: PartialEq>(
    target: &mut BTreeMap<String, T>,
    source: BTreeMap<String, T>,
    kind: &str,
) -> Result<(), Error> {
    for (name, definition) in source {
        match target.entry(name) {
            Entry::Vacant(e) => {
                e.insert(definition);
            }
            Entry::Occupied(e) if e.get() == &definition => {}
            Entry::Occupied(e) => {
                return Err(Error::Message(format!(
                    "conflicting {kind} program: {}",
                    e.key()
                )))
            }
        }
    }
    Ok(())
}

impl super::Definitions {
    fn bind(&self, draw: &mut Draw) -> Result<(), Error> {
        if let Some(super::Motion::DeclaredLayers { layers }) = &mut draw.motion {
            let layers = super::layers::definitions(std::mem::take(layers), &self.animations)?;
            draw.motion = Some(super::Motion::Layers { layers });
        }
        if let Some(band) = &mut draw.band {
            band.bind_palette(&self.band_palettes)?;
        }
        if let Some(id) = draw.shape_ref.take() {
            if draw.shape.is_some() {
                return Err("a draw accepts either a shape or shapeRef".into());
            }
            draw.shape = Some(
                self.shapes
                    .get(id)
                    .cloned()
                    .ok_or("invalid drawing shape index")?,
            );
        }
        if let Some(id) = draw.clip_ref.take() {
            if draw.clip.is_some() {
                return Err("a draw accepts either clip or clipRef".into());
            }
            draw.clip = Some(
                self.clips
                    .get(id)
                    .cloned()
                    .ok_or("invalid rectangle clip index")?,
            );
        }
        if let Some(ids) = draw.material_refs.take() {
            if !draw.materials.is_empty() {
                return Err("a draw accepts either materials or materialRefs".into());
            }
            draw.materials = ids
                .into_iter()
                .map(|i| {
                    self.material_clips
                        .get(i)
                        .cloned()
                        .ok_or("invalid material clip index")
                })
                .collect::<Result<Vec<_>, _>>()?;
        }
        Ok(())
    }
}

struct Composition<'a> {
    fonts: &'a [&'a Font<'a>],
    paths: BTreeMap<String, Vec<crate::path::Contour>>,
    definitions: super::Definitions,
    materials: std::collections::BTreeMap<String, crate::material::Definition>,
    motion_layers: Vec<std::rc::Rc<super::layers::Layer>>,
    layer_stacks: Vec<Vec<std::rc::Rc<super::layers::Layer>>>,
    draws: Vec<Draw>,
}
impl Composition<'_> {
    fn bind_layers(&self, draw: &mut Draw) -> Result<(), Error> {
        let refs = draw.layer_refs.take();
        let stack = draw.layer_stack.take();
        let (prefix, ids) = match (refs.as_deref(), stack.as_deref()) {
            (None, None) => return Ok(()),
            (Some(_), Some(_)) => {
                return Err("a draw accepts either layerRefs or layerStack".into())
            }
            (Some(ids), None) => (&[][..], ids),
            (None, Some(stack)) => {
                let (i, tail) = stack
                    .split_first()
                    .ok_or("layerStack requires a prefix index")?;
                (
                    self.layer_stacks
                        .get(*i)
                        .ok_or("invalid layer stack index")?
                        .as_slice(),
                    tail,
                )
            }
        };
        if draw.motion.is_some() || (ids.is_empty() && prefix.is_empty()) {
            return Err("layerRefs requires a nonempty independent layer stack".into());
        }
        let mut layers = Vec::with_capacity(prefix.len() + ids.len());
        layers.extend_from_slice(prefix);
        for i in ids {
            layers.push(
                self.motion_layers
                    .get(*i)
                    .ok_or("invalid motion layer index")?
                    .clone(),
            );
        }
        draw.motion = Some(super::Motion::Layers { layers });
        Ok(())
    }

    fn add_track(
        &mut self,
        track: track::TrackDraws,
        parent: &super::groups::Ancestry,
    ) -> Result<(), Error> {
        merge_programs(&mut self.materials, track.materials, "material")?;
        self.draws.extend(track.draws.into_iter().map(|mut draw| {
            let local = draw.ancestry.visible;
            draw.ancestry = parent.clone();
            if let Some([start, end]) = local {
                let outer = parent.visible.unwrap_or([0., f64::INFINITY]);
                draw.ancestry.visible = Some([start.max(outer[0]), end.min(outer[1])]);
            }
            draw
        }));
        Ok(())
    }
    fn push_draw(&mut self, mut draw: Draw, parent: &super::groups::Ancestry) -> Result<(), Error> {
        self.definitions.bind(&mut draw)?;
        self.bind_layers(&mut draw)?;
        draw.ancestry = parent.clone();
        self.draws.push(draw);
        Ok(())
    }

    fn expand(
        &mut self,
        entries: Vec<Input>,
        shape_draws: &[u8],
        parent: &super::groups::Ancestry,
    ) -> Result<(), Error> {
        let mut endpoints = track::morph::Endpoints::default();
        for entry in &entries {
            if let Input::LyricMorph(link) = entry {
                endpoints.request(link);
            }
        }
        let mut anchors = std::collections::HashMap::new();
        if entries
            .iter()
            .any(|e| matches!(e, Input::Group(g) if g.anchor.is_some()))
        {
            let tracks: Vec<_> = entries
                .iter()
                .filter_map(|e| {
                    if let Input::Prepared(p) = e {
                        Some(p.as_ref())
                    } else {
                        None
                    }
                })
                .collect();
            for (i, e) in entries.iter().enumerate() {
                if let Input::Group(g) = e {
                    if let Some(spec) = &g.anchor {
                        anchors.insert(i, spec.bind(&tracks)?);
                    }
                }
            }
        }
        let mut shapes = super::shape_draws::Records::new(shape_draws)?;
        let end = entries.len();
        for (index, entry) in entries.into_iter().enumerate() {
            while let Some(draw) = shapes.next_at(index)? {
                self.push_draw(draw, parent)?;
            }
            match entry {
                Input::Group(mut group) => {
                    let inherited = group.enter(parent)?;
                    let first = self.draws.len();
                    self.expand(std::mem::take(&mut group.draws), &[], &inherited)?;
                    group.attach(&mut self.draws[first..], &self.definitions.animations)?;
                    if let Some(anchor) = anchors.remove(&index) {
                        let children = self.draws.split_off(first);
                        anchor.attach(children, &mut self.draws)?;
                    }
                }
                Input::Track(_) => unreachable!("schedule prepares every track before drawing"),
                Input::Prepared(track) => {
                    self.add_track(track.lower(self.fonts, &mut endpoints)?, parent)?
                }
                Input::StarBurst(burst) => {
                    self.draws.extend(burst.draws()?.map(|mut draw| {
                        draw.ancestry = parent.clone();
                        draw
                    }));
                }
                Input::Particle(emission) => {
                    if let Some(mut draw) = emission.draw()? {
                        draw.ancestry = parent.clone();
                        self.draws.push(draw);
                    }
                }
                Input::LyricMorph(link) => {
                    for draw in endpoints.transition(&link)? {
                        self.push_draw(draw, parent)?;
                    }
                }
                Input::PathMorph(effect) => self.push_draw(effect.lower(&self.paths)?, parent)?,
                Input::StippleVignette(vignette) => {
                    for draw in vignette.draws(&self.paths)? {
                        self.push_draw(draw, parent)?;
                    }
                }
                Input::Draw(draw) => self.push_draw(*draw, parent)?,
            }
        }
        while let Some(draw) = shapes.next_at(end)? {
            self.push_draw(draw, parent)?;
        }
        if !shapes.is_empty() {
            return Err("shape draw position exceeds named draw count".into());
        }
        Ok(())
    }
}

pub(super) fn expand(
    mut scene: Scene<Input>,
    fonts: &[&Font],
    shape_draws: &[u8],
) -> Result<Scene<Draw>, Error> {
    if let Some(conflict) = handoffs::prepare(&mut scene, fonts)?.first() {
        return Err(Error::Message(conflict.to_string()));
    }
    let Scene {
        _schema_version: (),
        width,
        height,
        start,
        end,
        source_fps,
        max_bytes,
        overlay,
        lyric_sources: _,
        mut definitions,
        materials,
        motions,
        motion_layers,
        paths,
        packed_paths: _,
        packed_clip_keys: _,
        packed_shape_draw_bytes: _,
        packed_paint_key_bytes: _,
        packed_motion_layer_bytes: _,
        packed_vector_shape_bytes: _,
        paint_keys,
        draws: entries,
    } = scene;
    let motion_layers = super::layers::definitions(motion_layers, &definitions.animations)?;
    let layer_stacks = std::mem::take(&mut definitions.layer_stacks)
        .into_iter()
        .map(|ids| {
            ids.into_iter()
                .map(|i| {
                    motion_layers
                        .get(i)
                        .cloned()
                        .ok_or("invalid motion layer index")
                })
                .collect::<Result<Vec<_>, _>>()
        })
        .collect::<Result<_, _>>()?;
    let mut composition = Composition {
        fonts,
        paths,
        definitions,
        materials,
        motion_layers,
        layer_stacks,
        draws: Vec::with_capacity(entries.len()),
    };
    composition.expand(entries, shape_draws, &Default::default())?;
    for draw in &mut composition.draws {
        draw.prepare_border()?;
    }
    Ok(Scene {
        _schema_version: (),
        width,
        height,
        start,
        end,
        source_fps,
        max_bytes,
        overlay,
        lyric_sources: Vec::new(),
        definitions: Default::default(),
        materials: composition.materials,
        motions,
        motion_layers: Vec::new(),
        packed_paths: Vec::new(),
        packed_clip_keys: Vec::new(),
        packed_shape_draw_bytes: 0,
        packed_paint_key_bytes: 0,
        packed_motion_layer_bytes: 0,
        packed_vector_shape_bytes: 0,
        paint_keys,
        paths: composition.paths,
        draws: composition.draws,
    })
}
