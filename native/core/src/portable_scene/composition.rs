//! Lower source tracks and ordinary draws in the caller's painter order before atlas packing.
mod handoffs;
mod input;
use super::{track, Draw, Error, Font, Scene};
pub(super) use input::{reject_mixed, Input};
use serde::Deserialize;
use serde_json::{Map, Value};
use std::collections::{btree_map::Entry, BTreeMap};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct TrackLayer {
    pub(super) source: Value,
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
    fn prepare(mut self, fonts: &[&Font]) -> Result<track::Prepared, Error> {
        let mut track = match self.layout.remove("track") {
            None => Map::new(),
            Some(Value::Object(track)) => track,
            Some(_) => return Err("expected track layout options".into()),
        };
        track.insert("source".into(), self.source);
        track.insert("layout".into(), Value::Object(self.layout));
        if ["start", "end", "sourceFps", "maxBytes", "overlay"]
            .iter()
            .any(|&key| self.output.contains_key(key))
        {
            return Err("set the export window, frame rate and budget on the scene".into());
        }
        track.insert("output".into(), Value::Object(self.output));
        let input: track::Input = serde_json::from_value(Value::Object(track))
            .map_err(|e| Error::Message(e.to_string()))?;
        let indices = self.fonts.unwrap_or_else(|| (0..fonts.len()).collect());
        input.prepare(fonts, indices, self.ruby_fonts)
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
    canvas: [u32; 2],
    paths: BTreeMap<String, Vec<crate::path::Contour>>,
    definitions: super::Definitions,
    reconcile_tracks: bool,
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

    fn add_track(&mut self, track: Scene, parent: &super::groups::Ancestry) -> Result<(), Error> {
        if [track.width, track.height] != self.canvas {
            return Err("track and scene canvas dimensions differ".into());
        }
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
        let mut entries = entries;
        let anchored = entries
            .iter()
            .any(|e| matches!(e, Input::Group(g) if g.anchor.is_some()));
        if anchored
            || self.reconcile_tracks
                && entries
                    .iter()
                    .filter(|e| matches!(e, Input::Track(_)))
                    .take(2)
                    .count()
                    == 2
        {
            entries = entries
                .into_iter()
                .map(|e| match e {
                    Input::Track(layer) => layer
                        .prepare(self.fonts)
                        .map(|p| Input::Prepared(Box::new(p))),
                    other => Ok(other),
                })
                .collect::<Result<_, _>>()?;
            let mut plans: Vec<_> = entries
                .iter_mut()
                .filter_map(|e| match e {
                    Input::Prepared(p) => Some(&mut p.plan),
                    _ => None,
                })
                .collect();
            if self.reconcile_tracks && plans.len() > 1 {
                handoffs::coordinate(&mut plans)?;
            }
        }
        let mut endpoints = track::morph::Endpoints::default();
        for entry in &entries {
            if let Input::LyricTransform(link) = entry {
                endpoints.request(link);
            }
        }
        let mut anchors = std::collections::HashMap::new();
        if anchored {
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
                Input::Track(layer) => {
                    let track = layer.prepare(self.fonts)?;
                    self.add_track(track.lower(true, self.fonts, &mut endpoints)?, parent)?
                }
                Input::Prepared(track) => {
                    self.add_track(track.lower(true, self.fonts, &mut endpoints)?, parent)?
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
                Input::LyricTransform(link) => {
                    for draw in endpoints.transition(&link)? {
                        self.push_draw(draw, parent)?;
                    }
                }
                Input::Transform(effect) => self.push_draw(effect.lower(&self.paths)?, parent)?,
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
    scene: Scene<Input>,
    fonts: &[&Font],
    shape_draws: &[u8],
) -> Result<Scene<Draw>, Error> {
    let Scene {
        width,
        height,
        start,
        end,
        source_fps,
        max_bytes,
        overlay,
        reconcile_tracks,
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
        canvas: [width, height],
        paths,
        reconcile_tracks,
        definitions,
        materials,
        motion_layers,
        layer_stacks,
        draws: Vec::with_capacity(entries.len()),
    };
    composition.expand(entries, shape_draws, &Default::default())?;
    Ok(Scene {
        width,
        height,
        start,
        end,
        source_fps,
        max_bytes,
        overlay,
        reconcile_tracks: false,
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
