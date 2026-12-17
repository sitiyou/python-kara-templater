//! Rasterize text and named vector contours with the same pen, shadow and mask cache.
use super::{bottom_center, layers, percent, white, yes, Draw, Font, Motion, Plane, Result};
use crate::path::Contour;
use serde::{Deserialize, Serialize};
use std::{
    borrow::Cow,
    collections::{BTreeMap, HashMap},
    rc::Rc,
};

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Text {
    pub fonts: Option<Vec<usize>>,
    #[allow(dead_code)]
    #[serde(default)]
    pub font: Option<String>,
    pub value: String,
    pub size: f64,
    #[serde(default = "bottom_center")]
    pub alignment: u32,
    #[serde(default = "percent")]
    pub scale_x: f64,
    #[serde(default = "percent")]
    pub scale_y: f64,
    #[serde(default)]
    pub spacing: f64,
    #[serde(default)]
    pub italic: bool,
    #[serde(default)]
    pub bold: bool,
    #[serde(default)]
    pub palt: bool,
}

#[derive(Clone, Deserialize)]
#[serde(untagged)]
pub(super) enum Source {
    #[serde(skip)]
    Guide(Rc<Vec<Contour>>),
    #[serde(skip)]
    CuePath { name: String, size: f64 },
    Vector {
        shape: Rc<str>,
    },
    Rectangle {
        rectangle: [f64; 2],
        #[serde(default)]
        rounded: bool,
    },
    Disk {
        disk: [f64; 3],
    },
    Sprite {
        sprite: String,
        size: f64,
    },
    Icon {
        icon: String,
        size: f64,
    },
    Text(Text),
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Side {
    pub offset: [f64; 2],
    pub color: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub back_color: Option<u32>,
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Shape {
    #[serde(flatten)]
    pub paint: Rc<Appearance>,
    #[serde(flatten)]
    pub source: Source,
}

impl std::ops::Deref for Shape {
    type Target = Appearance;
    fn deref(&self) -> &Appearance {
        &self.paint
    }
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Appearance {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub variable_blur: Option<Rc<super::variable_blur::VariableBlur>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub side: Option<Side>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub face_opacity: Option<f64>,
    #[serde(default = "yes")]
    pub filled: bool,
    #[serde(default)]
    pub solid_backing: bool,
    #[serde(default = "white")]
    pub color: u32,
    #[serde(default)]
    pub border: f64,
    #[serde(default)]
    pub scale_border: bool,
    #[serde(default)]
    pub outline_color: u32,
    #[serde(default)]
    pub blur: f64,
    #[serde(default)]
    pub shadow: [f64; 2],
    #[serde(default)]
    pub shadow_color: u32,
}

#[derive(Hash, PartialEq, Eq)]
enum GeometryKey<'a> {
    Vector(&'a str),
    Guide(*const Vec<Contour>),
    Rectangle([u64; 2], bool),
    Disk([u64; 3]),
    Icon(&'a str, u64),
    CuePath(&'a str, u64),
    Sprite(&'a str, u64),
    Text {
        fonts: Option<&'a [usize]>,
        value: &'a str,
        options: [u64; 4],
        alignment: u32,
        flags: u32,
    },
}
type TextOutlines<'a> =
    HashMap<GeometryKey<'a>, std::result::Result<Vec<Contour>, String>>;

#[derive(Default)]
pub(super) struct MaskCache<'a> {
    coverage: HashMap<MaskKey<'a>, Coverage>,
    outlines: TextOutlines<'a>,
}

#[derive(Hash, PartialEq, Eq)]
struct MaskKey<'a> {
    geometry: GeometryKey<'a>,
    border: u64,
    blur: u64,
    flags: u32,
    sweep: [u64; 2],
}
#[derive(Default, Clone)]
pub(super) struct Coverage {
    pub planes: Vec<Plane>,
    pub grid: Option<std::sync::Arc<[u32]>>,
}
impl Draw {
    pub(super) fn translucent_fill(&self) -> bool {
        self.gradient.as_ref().is_some_and(|g| g.translucent_fill())
            || self.sweep.as_ref().is_some_and(|s| {
                s.after_opacity != 1.
                    || s.before_opacity * crate::records::color_opacity(s.before_color) < 1.
                    || s.before_gradient.as_ref().is_some_and(|g| g.translucent_fill())
            })
    }
    pub(super) fn coverage_opacity(&self) -> f64 {
        // A variable-alpha fill needs a cutout so the pen cannot show through it.
        if self.translucent_fill() { 0. } else { self.opacity }
    }
    pub(super) fn alternate_masks(&self) -> bool {
        let animated_opacity = match &self.motion {
            None => false,
            Some(Motion::Tween { opacity, .. }) => opacity.is_some_and(|a| a != self.opacity),
            Some(Motion::Layers { layers }) => layers::changes_opacity(layers),
            Some(_) => true,
        };
        (animated_opacity || self.band.is_some()) && !self.translucent_fill()
            && self.shape.as_ref().is_some_and(|t| {
                !t.solid_backing
                    && t.filled
                    && t.border > 0.
                    && ((1. - t.face_alpha()) * 255.).round_ties_even() == 0.
            })
    }
    pub(super) fn prepare_border(&mut self) -> Result<()> {
        let Some(Motion::Layers { layers }) = &self.motion else { return Ok(()) };
        let Some(layer) = layers.last() else { return Ok(()) };
        let Some(width) = layer.tween_border()? else { return Ok(()) };
        let shape = self.shape.as_mut().ok_or("border keyframes require a shape")?;
        if shape.side.is_some() || shape.variable_blur.is_some() || shape.scale_border || self.paint.is_some() {
            return Err("border keyframes need a screen-space outline without extrusion, variable blur or custom coverage");
        }
        let paint = Rc::make_mut(&mut Rc::make_mut(shape).paint);
        paint.border = width;
        self.animated_border = true;
        Ok(())
    }

    pub(super) fn fixed_stroke(&self) -> bool {
        let Some(text) = &self.shape else {
            return false;
        };
        if text.variable_blur.is_some() || text.side.is_some() || text.scale_border || text.border == 0. {
            return false;
        }
        let [a, b, c, d, _, _] = self.transform;
        let changes_metric = match &self.motion {
            None => false,
            Some(Motion::Tween { transform, .. }) => {
                transform.is_some_and(|target| target[..4] != self.transform[..4])
            }
            Some(Motion::Layers { layers }) => layers::changes_pen_metric(layers),
            Some(_) => true,
        };
        self.animated_border || changes_metric
            || (a * a + b * b - 1.)
                .abs()
                .max((c * c + d * d - 1.).abs())
                .max((a * c + b * d).abs())
                >= 1e-9
    }
}

impl Text {
    fn key(&self) -> GeometryKey<'_> {
        GeometryKey::Text {
            fonts: self.fonts.as_deref(),
            value: &self.value,
            options: [self.size, self.scale_x, self.scale_y, self.spacing].map(f64::to_bits),
            alignment: self.alignment,
            flags: self.flags(),
        }
    }
    fn flags(&self) -> u32 {
        u32::from(self.palt) | u32::from(self.italic) << 3 | u32::from(self.bold) << 6
    }
    pub(super) fn contours(&self, fonts: &[&Font]) -> std::result::Result<Vec<Contour>, String> {
        let selected;
        let fonts = if let Some(ids) = &self.fonts {
            selected = ids
                .iter()
                .map(|&i| fonts.get(i).copied().ok_or("invalid text font index"))
                .collect::<Result<Vec<_>>>()?;
            &selected
        } else {
            fonts
        };
        let opts = [self.size, self.scale_x, self.scale_y, self.spacing, 0., 0.];
        crate::font::text_path(fonts, &self.value, opts, self.flags(), self.alignment)
    }
}
impl Shape {
    pub fn face_alpha(&self) -> f64 {
        self.face_opacity
            .unwrap_or_else(|| crate::records::color_opacity(self.color))
    }
    fn mask_paint(&self, fixed: bool, opacity: f64) -> crate::path::Paint {
        let shadow = self.shadow != [0.; 2] && self.shadow_color & 255 != 255;
        let flags = u32::from(self.filled)
            | (u32::from(((1. - opacity * self.face_alpha()) * 255.).round_ties_even() != 0.) << 1)
            | (u32::from(shadow) << 2)
            | (u32::from(self.solid_backing) << 3)
            | (u32::from(fixed) << 4)
            | (u32::from(self.side.is_some()) << 5)
            | (u32::from(self.side.as_ref().is_some_and(|s| s.back_color.is_some())) << 6);
        let sweep = self.side.as_ref().map_or([0.; 2], |s| s.offset);

        crate::path::Paint {
            border: self.border,
            blur: self.blur,
            flags,
            sweep,
        }
    }
    pub(super) fn planes<'a>(
        &'a self,
        fonts: &[&Font],
        paths: &BTreeMap<String, Vec<Contour>>,
        pixels: &mut Cow<'_, [u8]>,
        cache: &mut MaskCache<'a>,
        fixed: bool,
        opacity: f64,
    ) -> std::result::Result<Coverage, String> {
        let geometry = match &self.source {
            Source::Text(t) => t.key(),
            Source::Vector { shape } => GeometryKey::Vector(shape),
            Source::Guide(path) => GeometryKey::Guide(Rc::as_ptr(path)),
            Source::Disk { disk } => GeometryKey::Disk(disk.map(f64::to_bits)),
            Source::Sprite { sprite, size } => GeometryKey::Sprite(sprite, size.to_bits()),
            Source::Icon { icon, size } => GeometryKey::Icon(icon, size.to_bits()),
            Source::CuePath { name, size } => GeometryKey::CuePath(name, size.to_bits()),
            Source::Rectangle { rectangle, rounded } => {
                GeometryKey::Rectangle(rectangle.map(f64::to_bits), *rounded)
            }
        };
        let paint = self.mask_paint(fixed, opacity);
        let key = MaskKey {
            geometry,
            border: self.border.to_bits(),
            blur: self.blur.to_bits(),
            flags: paint.flags,
            sweep: paint.sweep.map(f64::to_bits),
        };
        let planes = match cache.coverage.entry(key) {
            std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
            std::collections::hash_map::Entry::Vacant(e) => {
                let shaped;
                let path = match &self.source {
                    Source::Guide(path) => path.as_ref(),
                    Source::Text(t) => match cache.outlines.get(&t.key()) {
                        Some(Ok(path)) => path,
                        Some(Err(error)) => return Err(error.clone()),
                        None => {
                            shaped = t.contours(fonts)?;
                            &shaped
                        }
                    },
                    Source::Rectangle { rectangle, rounded } => {
                        shaped = vec![Contour::rectangle(*rectangle, *rounded)?];
                        &shaped
                    }
                    Source::Disk { disk } => {
                        shaped = vec![crate::path::icon::disk(*disk)?];
                        &shaped
                    }
                    Source::Sprite { sprite, size } => {
                        shaped = crate::path::icon::sprite(sprite, *size)?;
                        &shaped
                    }
                    Source::CuePath { name, size } => {
                        let unit = paths.get(name).ok_or_else(|| format!("unknown cue path: {name}"))?;
                        shaped = crate::path::icon::scale_unit(unit.iter().cloned(), *size);
                        &shaped
                    }
                    Source::Icon { icon, size } => {
                        shaped = crate::path::icon::make(icon, *size)?;
                        &shaped
                    }
                    Source::Vector { shape } => paths
                        .get(shape.as_ref())
                        .ok_or_else(|| format!("unknown vector path: {shape}"))?,
                };
                let raster = super::raster_cache::rasterize(path, &paint)?;
                let planes = raster
                    .masks
                    .iter()
                    .map(|m| {
                        let offset = pixels.len();
                        let length = m.pixels.len();
                        pixels.to_mut().extend_from_slice(&m.pixels);
                        Plane {
                            x: m.x as f64,
                            y: m.y as f64,
                            width: m.width,
                            height: m.height,
                            offset,
                            length,
                            solid: false,
                            color: 0,
                            kind: m.kind,
                        }
                    })
                    .collect();
                e.insert(Coverage {
                    planes,
                    grid: raster.grid.clone(),
                })
            }
        };
        Ok(Coverage {
            grid: planes.grid.clone(),
            planes: planes
                .planes
                .iter()
                .map(|p| {
                    let mut plane = *p;
                    plane.color = match p.kind {
                        1 => self.outline_color,
                        2 => {
                            plane.x += self.shadow[0].round_ties_even();
                            plane.y += self.shadow[1].round_ties_even();
                            self.shadow_color
                        }
                        3 => self.side.as_ref().map_or(self.color, |s| s.color),
                        _ => self.color,
                    };
                    plane
                })
                .collect(),
        })
    }
}

// A prepared scene owns its text outlines. Hosts may close font handles as
// soon as preparation finishes, including faces used only by embedded tracks.
pub(super) fn resolve_text(draws: &mut [Draw], fonts: &[&Font]) -> std::result::Result<(), String> {
    let mut replacements = HashMap::new();
    let mut paths = HashMap::new();
    for shape in draws.iter().filter_map(|draw| draw.shape.as_ref()) {
        let Source::Text(text) = &shape.source else {
            continue;
        };
        if let std::collections::hash_map::Entry::Vacant(slot) =
            replacements.entry(Rc::as_ptr(shape))
        {
            let path = match paths.entry(text.key()) {
                std::collections::hash_map::Entry::Occupied(entry) => Rc::clone(entry.get()),
                std::collections::hash_map::Entry::Vacant(entry) => {
                    Rc::clone(entry.insert(Rc::new(text.contours(fonts)?)))
                }
            };
            let mut resolved = Shape::clone(shape);
            resolved.source = Source::Guide(path);
            slot.insert(Rc::new(resolved));
        }
    }
    for draw in draws {
        if let Some(resolved) = draw
            .shape
            .as_ref()
            .and_then(|s| replacements.get(&Rc::as_ptr(s)))
        {
            draw.shape = Some(Rc::clone(resolved));
        }
    }
    Ok(())
}

// Independent font outlines use the same mask painter on each desktop worker.
// Ordering and atlas allocation remain with the original draw loop.
#[cfg(not(target_arch = "wasm32"))]
pub(super) fn prefetch<'a>(
    scene: &'a super::Scene,
    draws: impl Iterator<Item = &'a Draw> + Clone,
    fonts: &[&Font],
    start: f64,
    end: f64,
) -> MaskCache<'a> {
    let shapes = draws
        .filter_map(|draw| {
            let [a, b] = draw.ancestry.visible.unwrap_or([start, end]);
            if draw.first.max(start).max(a) >= draw.stop.min(end).min(b) {
                return None;
            }
            let shape = draw.shape.as_deref()?;
            Some((draw, shape))
        });
    let mut outlines = TextOutlines::new();
    for (_, shape) in shapes.clone() {
        if let Source::Text(text) = &shape.source {
            // Keep failures for the draw that uses this outline. Completely
            // clipped draws may never need it.
            outlines
                .entry(text.key())
                .or_insert_with(|| text.contours(fonts));
        }
    }
    let candidates = shapes
        .filter_map(|(draw, shape)| {
            let path = match &shape.source {
                Source::Guide(path) => path.as_slice(),
                Source::Vector { shape } => scene.paths.get(shape.as_ref())?.as_slice(),
                Source::Text(text) => outlines.get(&text.key())?.as_ref().ok()?.as_slice(),
                _ => return None,
            };
            let fixed = draw.fixed_stroke();
            let main = shape.mask_paint(fixed, draw.coverage_opacity());
            let other = draw.alternate_masks().then(|| {
                let alpha = if main.flags & 2 == 0 { 0.5 } else { 1. };
                shape.mask_paint(fixed, alpha)
            });
            Some(
                std::iter::once(main)
                    .chain(other)
                    .map(move |paint| (path, paint)),
            )
        })
        .flatten();
    super::raster_cache::prefetch(candidates);
    MaskCache {
        outlines,
        ..Default::default()
    }
}
