//! Desktop system font auto-resolution for declarative scenes and tracks.
//! On WebAssembly targets this module is a zero-cost no-op; callers pass explicit font faces.
use super::{composition, Error, Font, Scene};
#[cfg(not(target_arch = "wasm32"))]
use super::shapes;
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
    backing: Vec<(Arc<[u8]>, u32)>,
    dedup: HashMap<(usize, u32), usize>,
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

    pub(crate) fn resolve_track_layer(
        &mut self,
        layer: &mut composition::TrackLayer,
    ) -> Result<(), Error> {
        let need_body = layer.fonts.is_none() && (layer.font.is_some() || self.caller_count == 0);
        let need_ruby = layer.ruby_fonts.is_empty() && layer.ruby_font.is_some();
        if !need_body && !need_ruby {
            return Ok(());
        }
        let (text, ass_family) = extract_source_text_and_family(&layer.source);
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
                .unwrap_or(&ass_family);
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
            layer.fonts = Some(self.resolve_stack(family, bold, italic, &text)?);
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
            layer.ruby_fonts = self.resolve_stack(spec.family(), ruby_bold, ruby_italic, &text)?;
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
        let family = text.font.as_deref().unwrap_or("sans-serif");
        let indices = self.resolve_stack(family, text.bold, text.italic, &text.value)?;
        let mut cloned = shapes::Shape::clone(shape);
        if let shapes::Source::Text(ref mut t) = cloned.source {
            t.fonts = Some(indices);
        }
        *shape = Rc::new(cloned);
        Ok(())
    }

    fn resolve_entries(&mut self, entries: &mut [composition::Input]) -> Result<(), Error> {
        for entry in entries {
            match entry {
                composition::Input::Track(layer) => self.resolve_track_layer(layer)?,
                composition::Input::Group(group) => self.resolve_entries(&mut group.draws)?,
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
        self.resolve_entries(&mut scene.draws)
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
fn extract_source_text_and_family(source: &Value) -> (String, String) {
    let mut text = String::new();
    let mut family = String::new();
    match source {
        Value::String(ass) => {
            extract_ass_info(ass, &mut text, &mut family);
        }
        Value::Object(map) => {
            if let Some(Value::String(ass)) = map.get("ass") {
                extract_ass_info(ass, &mut text, &mut family);
            }
            if let Some(Value::Array(lines)) = map.get("lines") {
                for line in lines {
                    if let Some(t) = line.get("text").and_then(Value::as_str) {
                        text.push_str(t);
                    }
                    if let Some(Value::Array(units)) = line.get("units") {
                        for unit in units {
                            if let Some(Value::Array(segs)) = unit.get("segments") {
                                for seg in segs {
                                    if let Some(r) = seg.get("reading").and_then(Value::as_str) {
                                        text.push_str(r);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        _ => {}
    }
    if family.is_empty() {
        family.push_str("sans-serif");
    }
    (text, family)
}

#[cfg(not(target_arch = "wasm32"))]
fn extract_ass_info(ass: &str, text: &mut String, family: &mut String) {
    let mut in_styles = false;
    let mut in_events = false;
    let mut fontname_col: Option<usize> = None;
    let mut text_col: Option<usize> = None;
    for raw in ass.lines() {
        let line = raw.trim();
        if line.starts_with('[') && line.ends_with(']') {
            in_styles = line.eq_ignore_ascii_case("[V4+ Styles]")
                || line.eq_ignore_ascii_case("[V4 Styles]");
            in_events = line.eq_ignore_ascii_case("[Events]");
            continue;
        }
        if in_styles {
            if let Some(rest) = line.strip_prefix("Format:") {
                fontname_col = rest
                    .split(',')
                    .position(|c| c.trim().eq_ignore_ascii_case("Fontname"));
            } else if family.is_empty() {
                if let Some(rest) = line.strip_prefix("Style:") {
                    let col = fontname_col.unwrap_or(1);
                    if let Some(f) = rest.split(',').nth(col) {
                        let trimmed = f.trim();
                        if !trimmed.is_empty() {
                            family.push_str(trimmed);
                        }
                    }
                }
            }
        } else if in_events {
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
    pub(crate) fn resolve_track_layer(
        &mut self,
        _layer: &mut composition::TrackLayer,
    ) -> Result<(), Error> {
        Ok(())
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
        pool.resolve_scene(&mut parsed.source).expect("resolve fonts");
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
