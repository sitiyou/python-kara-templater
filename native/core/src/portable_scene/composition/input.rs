//! Decode ordinary draws directly from JSON without building a second object tree.
use super::{Draw, TrackLayer};
use crate::portable_scene::groups::Group;
use serde::{
    de::{
        self, value::MapAccessDeserializer, DeserializeSeed, IgnoredAny, IntoDeserializer,
        MapAccess, Visitor,
    },
    Deserialize, Deserializer,
};
use std::fmt;

pub(in crate::portable_scene) enum Input {
    Draw(Box<Draw>),
    LyricMorph(crate::portable_scene::track::morph::Link),
    PathMorph(Box<crate::portable_scene::path_morph::PathMorph>),
    StippleVignette(Box<crate::portable_scene::stipple_vignette::StippleVignette>),
    Particle(Box<crate::portable_scene::particle::Emission>),
    StarBurst(Box<crate::portable_scene::particle::StarBurst>),
    Group(Box<Group>),
    Track(Box<TrackLayer>),
    Prepared(Box<super::track::Prepared>),
}

pub(in crate::portable_scene) fn reject_mixed<'de, D: Deserializer<'de>>(
    _: D,
) -> Result<(), D::Error> {
    Err(de::Error::custom(
        "a group, track, morph or particle entry cannot also contain draw properties",
    ))
}

// Once the first key identifies a normal draw, let the derived Draw deserializer
// consume it together with all remaining fields directly from the source.
struct DrawFields<A> {
    first: Option<String>,
    source: A,
}
impl<'de, A: MapAccess<'de>> MapAccess<'de> for DrawFields<A> {
    type Error = A::Error;
    fn next_key_seed<K: DeserializeSeed<'de>>(
        &mut self,
        seed: K,
    ) -> Result<Option<K::Value>, Self::Error> {
        if let Some(key) = self.first.take() {
            seed.deserialize(key.into_deserializer()).map(Some)
        } else {
            self.source.next_key_seed(seed)
        }
    }
    fn next_value_seed<V: DeserializeSeed<'de>>(
        &mut self,
        seed: V,
    ) -> Result<V::Value, Self::Error> {
        self.source.next_value_seed(seed)
    }
}

struct SceneEntry;
impl<'de> Visitor<'de> for SceneEntry {
    type Value = Input;
    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("a scene draw, group or track")
    }
    fn visit_map<A: MapAccess<'de>>(self, mut source: A) -> Result<Input, A::Error> {
        let key = source
            .next_key::<String>()?
            .ok_or_else(|| de::Error::custom("empty scene draw"))?;
        let entry = match key.as_str() {
            "starBurst" => Input::StarBurst(source.next_value()?),
            "lyricTransform" => Input::LyricMorph(source.next_value()?),
            "pathTransform" => Input::PathMorph(source.next_value()?),
            "stippleVignette" => Input::StippleVignette(source.next_value()?),
            "particle" => Input::Particle(source.next_value()?),
            "group" => Input::Group(source.next_value()?),
            "track" => Input::Track(source.next_value()?),
            _ => {
                let fields = DrawFields {
                    first: Some(key),
                    source,
                };
                return Box::<Draw>::deserialize(MapAccessDeserializer::new(fields))
                    .map(Input::Draw);
            }
        };
        if source.next_key::<IgnoredAny>()?.is_some() {
            return Err(de::Error::custom(
                "a group, track, morph or particle entry cannot also contain draw properties",
            ));
        }
        Ok(entry)
    }
}

impl<'de> Deserialize<'de> for Input {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        d.deserialize_map(SceneEntry)
    }
}
