//! Desktop system font auto-resolution for declarative scenes and tracks.
//! On WebAssembly targets this module is a zero-cost no-op; callers pass explicit font faces.
#[cfg(not(target_arch = "wasm32"))]
use super::shapes;
use super::{composition, Error, Font, Scene};
#[cfg(not(target_arch = "wasm32"))]
use crate::font::system::FaceBytes;
#[cfg(not(target_arch = "wasm32"))]
use crate::row_layout::source::Source;
use serde::Deserialize;
#[cfg(not(target_arch = "wasm32"))]
use serde_json::Value;
#[cfg(not(target_arch = "wasm32"))]
use std::{collections::HashMap, rc::Rc, sync::Arc};

#[allow(dead_code)]
#[derive(Clone, Deserialize)]
#[serde(untagged)]
pub(crate) enum FontSpec {
    Family(String),
    Detailed {
        family: String,
        bold: Option<bool>,
        italic: Option<bool>,
    },
}

#[cfg(not(target_arch = "wasm32"))]
impl FontSpec {
    fn family(&self) -> &str {
        match self {
            Self::Family(f) => f.as_str(),
            Self::Detailed { family, .. } => family.as_str(),
        }
    }
    fn bold(&self) -> Option<bool> {
        match self {
            Self::Family(_) => None,
            Self::Detailed { bold, .. } => *bold,
        }
    }
    fn italic(&self) -> Option<bool> {
        match self {
            Self::Family(_) => None,
            Self::Detailed { italic, .. } => *italic,
        }
    }
}

#[cfg(not(target_arch = "wasm32"))]
pub(crate) struct ResolvedPool {
    caller_count: usize,
    backing: FaceBytes,
    dedup: HashMap<(usize, u32), usize>,
}

#[cfg(not(target_arch = "wasm32"))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase", tag = "kind")]
enum FontBinding<'a> {
    Shape {
        index: usize,
        fonts: &'a [usize],
    },
    Text {
        indices: Vec<usize>,
        fonts: &'a [usize],
    },
    Track {
        indices: Vec<usize>,
        fonts: Option<&'a [usize]>,
        ruby: &'a [usize],
    },
}

#[cfg(not(target_arch = "wasm32"))]
fn text_fonts(shape: &shapes::Shape) -> Option<&[usize]> {
    match &shape.source {
        shapes::Source::Text(text) => text.fonts.as_deref(),
        _ => None,
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn draw_bindings<'a>(
    entries: &'a [composition::Input],
    indices: &mut Vec<usize>,
    bindings: &mut Vec<FontBinding<'a>>,
) {
    for (index, entry) in entries.iter().enumerate() {
        indices.push(index);
        match entry {
            composition::Input::Track(track)
                if track.fonts.is_some() || !track.ruby_fonts.is_empty() =>
            {
                bindings.push(FontBinding::Track {
                    indices: indices.clone(),
                    fonts: track.fonts.as_deref(),
                    ruby: &track.ruby_fonts,
                });
            }
            composition::Input::Group(group) => {
                draw_bindings(&group.draws, indices, bindings);
            }
            composition::Input::Draw(layer) => {
                if let Some(fonts) = layer.shape.as_deref().and_then(text_fonts) {
                    bindings.push(FontBinding::Text {
                        indices: indices.clone(),
                        fonts,
                    });
                }
            }
            _ => {}
        }
        indices.pop();
    }
}

#[cfg(not(target_arch = "wasm32"))]
impl ResolvedPool {
    pub(crate) fn new(caller_count: usize) -> Self {
        Self {
            caller_count,
            backing: Vec::new(),
            dedup: HashMap::new(),
        }
    }

    pub(crate) fn resolve_stack(
        &mut self,
        family: &str,
        bold: bool,
        italic: bool,
        text: &str,
    ) -> Result<Vec<usize>, Error> {
        let faces = crate::font::system::resolve_face_bytes(family, bold, italic, text)
            .map_err(Error::from)?;
        let mut indices = Vec::with_capacity(faces.len());
        for (bytes, face_index) in faces {
            let key = (Arc::as_ptr(&bytes) as *const u8 as usize, face_index);
            let idx = *self.dedup.entry(key).or_insert_with(|| {
                let id = self.caller_count + self.backing.len();
                self.backing.push((bytes, face_index));
                id
            });
            if !indices.contains(&idx) {
                indices.push(idx);
            }
        }
        Ok(indices)
    }

    fn resolve_track_layer(
        &mut self,
        layer: &mut composition::TrackLayer,
        sources: &[Source],
    ) -> Result<(), Error> {
        let need_body = layer.fonts.is_none() && (layer.font.is_some() || self.caller_count == 0);
        let need_ruby = layer.ruby_fonts.is_empty() && layer.ruby_font.is_some();
        if !need_body && !need_ruby {
            return Ok(());
        }
        let text = extract_source_text(layer.lyrics(sources)?);
        let layout_bold = layer
            .layout
            .get("bold")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let layout_italic = layer
            .layout
            .get("italic")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        if need_body {
            let family = layer
                .font
                .as_ref()
                .map(FontSpec::family)
                .filter(|f| !f.is_empty())
                .unwrap_or("sans-serif");
            let bold = layer
                .font
                .as_ref()
                .and_then(FontSpec::bold)
                .unwrap_or(layout_bold);
            let italic = layer
                .font
                .as_ref()
                .and_then(FontSpec::italic)
                .unwrap_or(layout_italic);
            let mut body_text = text.clone();
            if let Some(replacements) = layer.output.get("replacements").and_then(Value::as_array) {
                for replacement in replacements {
                    if let Some(value) = replacement.get("text").and_then(Value::as_str) {
                        body_text.push_str(value);
                    }
                }
            }
            if let Some(track) = layer.layout.get("track") {
                let cues = track.get("cues").and_then(Value::as_object);
                let chapter = track.get("chapterCue").and_then(|cue| cue.get("preset"));
                for cue in cues.into_iter().flat_map(|map| map.values()).chain(chapter) {
                    if cue["type"] == "text" && cue["fonts"].is_null() {
                        if let Some(labels) = cue.get("labels").and_then(Value::as_array) {
                            for label in labels.iter().filter_map(Value::as_str) {
                                body_text.push_str(label);
                            }
                        } else {
                            body_text.push_str("0123456789");
                        }
                    }
                }
            }
            layer.fonts = Some(self.resolve_stack(family, bold, italic, &body_text)?);
        }
        if need_ruby {
            let spec = layer.ruby_font.as_ref().unwrap();
            let ruby_style = layer.layout.get("rubyStyle").and_then(Value::as_object);
            let ruby_bold = spec.bold().unwrap_or_else(|| {
                ruby_style
                    .and_then(|m| m.get("bold"))
                    .and_then(Value::as_bool)
                    .unwrap_or(layout_bold)
            });
            let ruby_italic = spec.italic().unwrap_or_else(|| {
                ruby_style
                    .and_then(|m| m.get("italic"))
                    .and_then(Value::as_bool)
                    .unwrap_or(layout_italic)
            });
            let family = spec.family();
            let family = if family.is_empty() {
                "sans-serif"
            } else {
                family
            };
            layer.ruby_fonts = self.resolve_stack(family, ruby_bold, ruby_italic, &text)?;
        }
        Ok(())
    }

    fn resolve_shape(&mut self, shape: &mut Rc<shapes::Shape>) -> Result<(), Error> {
        let shapes::Source::Text(text) = &shape.source else {
            return Ok(());
        };
        if text.fonts.is_some() || (text.font.is_none() && self.caller_count > 0) {
            return Ok(());
        }
        let family = text
            .font
            .as_deref()
            .filter(|f| !f.is_empty())
            .unwrap_or("sans-serif");
        let indices = self.resolve_stack(family, text.bold, text.italic, &text.value)?;
        let mut cloned = shapes::Shape::clone(shape);
        if let shapes::Source::Text(ref mut t) = cloned.source {
            t.fonts = Some(indices);
        }
        *shape = Rc::new(cloned);
        Ok(())
    }

    fn resolve_entries(
        &mut self,
        entries: &mut [composition::Input],
        sources: &[Source],
    ) -> Result<(), Error> {
        for entry in entries {
            match entry {
                composition::Input::Track(layer) => self.resolve_track_layer(layer, sources)?,
                composition::Input::Group(group) => {
                    self.resolve_entries(&mut group.draws, sources)?
                }
                composition::Input::Draw(draw) => {
                    if let Some(shape) = draw.shape.as_mut() {
                        self.resolve_shape(shape)?;
                    }
                }
                _ => {}
            }
        }
        Ok(())
    }

    pub(crate) fn resolve_scene(
        &mut self,
        scene: &mut Scene<composition::Input>,
    ) -> Result<(), Error> {
        for shape in &mut scene.definitions.shapes {
            self.resolve_shape(shape)?;
        }
        self.resolve_entries(&mut scene.draws, &scene.lyric_sources)
    }

    pub(crate) fn parse_fonts(&self) -> Result<Vec<Font<'_>>, Error> {
        self.backing
            .iter()
            .map(|(bytes, index)| {
                Font::new(bytes, *index).ok_or_else(|| Error::from("failed to parse resolved font"))
            })
            .collect()
    }
}

#[cfg(not(target_arch = "wasm32"))]
#[repr(C)]
pub struct PortableFace {
    data: *const u8,
    length: usize,
    index: u32,
}

#[cfg(not(target_arch = "wasm32"))]
pub struct PortableFonts {
    _backing: FaceBytes,
    views: Vec<PortableFace>,
}

#[cfg(not(target_arch = "wasm32"))]
impl PortableFonts {
    pub(super) fn views(&self) -> &[PortableFace] {
        &self.views
    }
}

#[cfg(not(target_arch = "wasm32"))]
pub(super) fn portable_fonts(
    input: &[u8],
    caller_count: usize,
) -> Result<(Vec<u8>, PortableFonts), Error> {
    let json_error = |error: serde_json::Error| Error::Message(error.to_string());
    let mut scene: Scene<composition::Input> = serde_json::from_slice(input).map_err(json_error)?;
    let mut pool = ResolvedPool::new(caller_count);
    pool.resolve_scene(&mut scene)?;
    let mut bindings = scene
        .definitions
        .shapes
        .iter()
        .enumerate()
        .filter_map(|(index, shape)| {
            Some(FontBinding::Shape {
                index,
                fonts: text_fonts(shape)?,
            })
        })
        .collect();
    draw_bindings(&scene.draws, &mut Vec::new(), &mut bindings);
    let mut reply = vec![0];
    serde_json::to_writer(&mut reply, &bindings).map_err(json_error)?;
    let views = pool
        .backing
        .iter()
        .map(|(bytes, index)| PortableFace {
            data: bytes.as_ptr(),
            length: bytes.len(),
            index: *index,
        })
        .collect();
    Ok((
        reply,
        PortableFonts {
            _backing: pool.backing,
            views,
        },
    ))
}

#[cfg(not(target_arch = "wasm32"))]
fn extract_source_text(source: &Source) -> String {
    let mut text = String::new();
    let lines = match source {
        Source::Ass(ass) => {
            extract_ass_text(ass, &mut text);
            return text;
        }
        Source::Structured(song) => &song.lines,
        Source::Mixed { ass, lines, .. } => {
            extract_ass_text(ass, &mut text);
            lines
        }
    };
    for line in lines {
        line.append_font_text(&mut text);
    }
    text
}

#[cfg(not(target_arch = "wasm32"))]
fn extract_ass_text(ass: &str, text: &mut String) {
    let mut in_events = false;
    let mut text_col: Option<usize> = None;
    for raw in ass.lines() {
        let line = raw.trim();
        if line.starts_with('[') && line.ends_with(']') {
            in_events = line.eq_ignore_ascii_case("[Events]");
            continue;
        }
        if in_events {
            if let Some(rest) = line.strip_prefix("Format:") {
                text_col = rest
                    .split(',')
                    .position(|c| c.trim().eq_ignore_ascii_case("Text"));
            } else if let Some(rest) = line
                .strip_prefix("Dialogue:")
                .or_else(|| line.strip_prefix("Comment:"))
            {
                let col = text_col.unwrap_or(9);
                if let Some(t) = rest.splitn(col + 1, ',').nth(col) {
                    text.push_str(t);
                }
            }
        }
    }
}

#[cfg(target_arch = "wasm32")]
pub(crate) struct ResolvedPool;

#[cfg(target_arch = "wasm32")]
impl ResolvedPool {
    pub(crate) fn new(_caller_count: usize) -> Self {
        Self
    }
    pub(crate) fn resolve_scene(
        &mut self,
        _scene: &mut Scene<composition::Input>,
    ) -> Result<(), Error> {
        Ok(())
    }
    pub(crate) fn parse_fonts(&self) -> Result<Vec<Font<'_>>, Error> {
        Ok(Vec::new())
    }
}

#[cfg(all(test, not(target_arch = "wasm32")))]
mod tests {
    use super::*;

    #[test]
    fn desktop_scene_resolves_named_font_without_explicit_faces() {
        let json = serde_json::json!({
            "schemaVersion": 1,
            "width": 1280,
            "height": 720,
            "start": 0.0,
            "end": 1.0,
            "draws": [{
                "first": 0.0,
                "stop": 1.0,
                "transform": [1.0, 0.0, 0.0, 1.0, 640.0, 360.0],
                "text": {
                    "font": "sans-serif",
                    "value": "Hello",
                    "size": 48.0
                }
            }]
        })
        .to_string();
        let mut payload = (json.len() as u32).to_le_bytes().to_vec();
        payload.extend_from_slice(json.as_bytes());
        let mut parsed = super::super::parse_scene(&payload).expect("parse scene");
        let mut pool = ResolvedPool::new(0);
        pool.resolve_scene(&mut parsed.source)
            .expect("resolve fonts");
        let owned = pool.parse_fonts().expect("parse resolved fonts");
        assert!(!owned.is_empty());
        let all_fonts: Vec<&Font> = owned.iter().collect();
        let expanded = composition::expand(parsed.source, &all_fonts, parsed.shape_draws)
            .expect("expand scene");
        let hook = super::super::compile(
            &expanded,
            parsed.pixels,
            &all_fonts,
            super::super::Output::Hook(None),
            &Default::default(),
            None,
        )
        .expect("compile hook");
        assert_eq!(hook[0], 0);
        assert!(hook.len() > 200);
    }
}
