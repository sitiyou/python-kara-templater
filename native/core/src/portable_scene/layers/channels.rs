//! Bit order used by the playback shader and packed layer records.
use serde::{Deserialize, Deserializer, Serializer};

pub(super) const POSITION: u32 = 1;
pub(super) const SCALE: u32 = 2;
pub(super) const SKEW: u32 = 4;
pub(super) const ROTATION: u32 = 8;
pub(super) const OPACITY: u32 = 16;
pub(super) const BORDER: u32 = 32;
pub(super) const FILL: u32 = 64;
pub(super) const OUTLINE: u32 = 128;
pub(super) const GEOMETRY: u32 = POSITION | SCALE | SKEW | ROTATION | OPACITY;
const NAMES: [&str; 8] = [
    "position", "scale", "skew", "rotation", "opacity", "border", "fill", "outline",
];

pub(super) fn read<'de, D: Deserializer<'de>>(input: D) -> Result<u32, D::Error> {
    struct Names;
    impl<'de> serde::de::Visitor<'de> for Names {
        type Value = u32;
        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str("a list of motion channel names")
        }
        fn visit_seq<A: serde::de::SeqAccess<'de>>(self, mut seq: A) -> Result<u32, A::Error> {
            #[derive(Deserialize)]
            #[serde(rename_all = "lowercase")]
            enum Channel {
                Position,
                Scale,
                Skew,
                Rotation,
                Opacity,
                Border,
                Fill,
                Outline,
            }
            let mut mask = 0;
            while let Some(name) = seq.next_element::<Channel>()? {
                mask |= 1 << name as u32;
            }
            Ok(mask)
        }
    }
    input.deserialize_seq(Names)
}

pub(super) fn write<S: Serializer>(mask: &u32, out: S) -> Result<S::Ok, S::Error> {
    out.collect_seq(
        NAMES
            .iter()
            .enumerate()
            .filter(|(i, _)| mask & (1 << i) != 0)
            .map(|(_, name)| name),
    )
}
