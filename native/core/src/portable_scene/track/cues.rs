//! Draw count-ins, sharing the authored marker's flash and reservation clocks.
use super::{Draw, Shape, Source, TrackLine};
use crate::{
    cues::source::{Cue, Symbol},
    portable_scene::{layers::Layer, Motion},
};

#[allow(clippy::too_many_arguments)]
pub(super) fn append(
    line: &TrackLine,
    cue: &Cue,
    fonts: &[usize],
    before: u32,
    after: u32,
    outline: u32,
    shadow: [f64; 2],
    shadow_color: u32,
    draws: &mut Vec<Draw>,
) -> Result<(), &'static str> {
    let [x, y] = if cue.attached {
        [
            line.position[0] + cue.position[0],
            line.position[1] + cue.position[1],
        ]
    } else {
        cue.position
    };
    let motion = Layer::cue(
        &cue.releases,
        &cue.flashes,
        cue.countdown_start,
        [1., 1.],
        0.,
    );
    for part in &cue.parts {
        let [px, py, w, h] = part.rect;
        let color = if part.after {
            cue.after.unwrap_or(after)
        } else {
            cue.before.unwrap_or(before)
        };
        let mut layers = Vec::new();
        if cue.attached {
            layers.extend(Layer::transitions(
                line.transitions.line.iter(),
                [0.; 2],
                [1.; 2],
                0.,
            ));
        }
        layers.extend(motion.iter().cloned());
        if let Some(fade) = part.fade {
            layers.push(Layer::lamp_exit(part.lifetime[1], fade));
        }
        let (source, color, opacity, border, shadow_scale) = match &part.symbol {
            Symbol::Bar => (
                Source::Rectangle {
                    rectangle: [w, h],
                    rounded: cue.rounded,
                },
                color,
                1.,
                cue.border,
                cue.shadow_scale,
            ),
            Symbol::Icon(icon) => (
                Source::Icon {
                    icon: icon.clone(),
                    size: w,
                },
                color,
                1.,
                cue.border,
                cue.shadow_scale,
            ),
            Symbol::Label(text, size, indices) => {
                let stack = indices.as_ref().map_or_else(
                    || fonts.to_vec(),
                    |ids| ids.iter().map(|&i| fonts[i]).collect(),
                );
                let text = super::super::shapes::Text {
                    value: text.clone(),
                    size: *size,
                    fonts: Some(stack),
                    font: None,
                    alignment: 7,
                    scale_x: 100.,
                    scale_y: 100.,
                    bold: false,
                    italic: false,
                    palt: false,
                    spacing: 0.,
                };
                (Source::Text(text), color, 1., 0., 0.)
            }
            Symbol::Shine(disk, alpha) => {
                (Source::Disk { disk: *disk }, 0xffffff00, *alpha, 0., 0.)
            }
        };
        let draw = Draw {
            _nested: (),
            local_paint_keys: None,
            ancestry: Default::default(),
            layer_refs: None,
            layer_stack: None,
            material_refs: None,
            clip_ref: None,
            shape_ref: None,
            clock_start: None,
            band: None,
            sweep: None,
            paint: None,
            first: part.lifetime[0],
            stop: part.lifetime[1],
            transform: [1., 0., 0., 1., x + px, y + py],
            opacity,
            motion: (!layers.is_empty()).then_some(Motion::Layers { layers }),
            clip: part
                .clip
                .clone()
                .map(crate::clips::Clip::local_keys)
                .transpose()?
                .map(Into::into),
            gradient: None,
            materials: Vec::new(),
            planes: Vec::new(),
            shape: Some(
                Shape {
                    source,
                    paint: super::super::shapes::Appearance {
                        face_opacity: None,
                        filled: true,
                        solid_backing: false,
                        color,
                        border,
                        scale_border: false,
                        blur: 0.,
                        outline_color: cue.outline_color.unwrap_or(outline),
                        shadow: shadow.map(|v| v * shadow_scale),
                        shadow_color,
                        side: None,
                    }
                    .into(),
                }
                .into(),
            ),
        };
        draws.push(draw);
    }
    Ok(())
}
