//! Named lyric paints used by measured glyphs, native tracks and portable scenes.
use super::{Argument, Clip, Target, GLOW_MIX, SCANLINE};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(untagged)]
pub(super) enum Color {
    Rgb(u32),
    Input(Box<super::NamedInput>),
}

impl Color {
    fn argument(self) -> Result<Argument, String> {
        match self {
            Self::Input(input) => Ok(Argument::Named(input)),
            Self::Rgb(rgb) if rgb <= 0xffffff => Ok(rgb_argument(rgb)),
            _ => Err("lyric paint color must be a 24-bit RGB integer".into()),
        }
    }
}
fn rgb_argument(rgb: u32) -> Argument {
    Argument::Vector(
        [16, 8, 0]
            .map(|s| ((rgb >> s) & 255u32) as f32 / 255.)
            .to_vec(),
    )
}
fn vector(values: [f64; 2]) -> Argument {
    Argument::Vector(values.map(|v| v as f32).to_vec())
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", rename_all_fields = "camelCase")]
pub(super) enum Paint {
    GlowMix {
        front: Argument,
        axis: [f64; 2],
        origin: f64,
        sigma: f64,
        colors: [u32; 2],
        alphas: [f64; 2],
    },
    Scanline {
        front: Argument,
        inverse_scale: Argument,
        axis: [f64; 2],
        origin: f64,
        color: Color,
        width: Argument,
        softness: Argument,
        rows: [f64; 2],
        strength: Argument,
        overlay: f32,
    },
    WipeTint {
        front: Argument,
        axis: [f64; 2],
        waiting: u32,
        feather: f32,
    },
}
impl Paint {
    pub(super) fn clip(self) -> Result<Clip, String> {
        let (program, target, arguments) = match self {
            Self::GlowMix {
                front,
                axis,
                origin,
                sigma,
                colors: [a, b],
                alphas,
            } => (
                GLOW_MIX,
                Target::All,
                vec![
                    front,
                    vector(axis),
                    Argument::Scalar(origin as f32),
                    Argument::Scalar(sigma as f32),
                    Color::Rgb(a).argument()?,
                    Color::Rgb(b).argument()?,
                    vector(alphas),
                ],
            ),
            Self::Scanline {
                front,
                inverse_scale,
                axis,
                origin,
                color,
                width,
                softness,
                rows,
                strength,
                overlay,
            } => (
                SCANLINE,
                Target::All,
                vec![
                    front,
                    inverse_scale,
                    vector(axis),
                    Argument::Scalar(origin as f32),
                    color.argument()?,
                    width,
                    softness,
                    vector(rows),
                    strength,
                    Argument::Scalar(overlay),
                ],
            ),
            Self::WipeTint {
                front,
                axis,
                waiting,
                feather,
            } => (
                "wipe_tint",
                Target::Fill,
                vec![
                    front,
                    vector(axis),
                    Color::Rgb(waiting).argument()?,
                    Argument::Scalar(feather),
                ],
            ),
        };
        Ok(Clip {
            program: program.into(),
            arguments,
            target,
            lyric_clock: None,
            start: 0.,
            duration: None,
            wipe_mix: None,
        })
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Input {
    program: Option<String>,
    arguments: Option<Vec<Argument>>,
    lyric_paint: Option<Paint>,
    start: Option<f64>,
    duration: Option<f64>,
    target: Option<Target>,
    wipe_mix: Option<f32>,
}
impl TryFrom<Input> for Clip {
    type Error = String;
    fn try_from(input: Input) -> Result<Self, String> {
        let mut clip = if let Some(paint) = input.lyric_paint {
            if input.arguments.is_some() {
                return Err("lyricPaint supplies its own arguments".into());
            }
            let mut clip = paint.clip()?;
            if let Some(name) = input.program {
                clip.program = name;
            }
            clip
        } else {
            Clip {
                program: input.program.ok_or("material clip requires a program")?,
                arguments: input.arguments.unwrap_or_default(),
                target: Target::Fill,
                lyric_clock: None,
                start: 0.,
                duration: None,
                wipe_mix: None,
            }
        };
        clip.start = input.start.unwrap_or_default();
        clip.duration = input.duration;
        if let Some(target) = input.target {
            clip.target = target;
        }
        if input.wipe_mix.is_some_and(|v| !(0. ..=1.).contains(&v)) {
            return Err("material wipeMix must be between 0 and 1".into());
        }
        clip.wipe_mix = input.wipe_mix;
        Ok(clip)
    }
}
