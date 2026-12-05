//! Draw count-ins, sharing the authored marker's flash and reservation clocks.
use super::{gradient::Settings, Draw, Role, Shape, Source, TrackLine};
use crate::{
    cues::source::{Cue, Symbol},
    portable_scene::{layers::Layer, Motion},
};

pub(super) fn append(
    line: &TrackLine,
    cue: &Cue,
    role: &Role,
    face: bool,
    gradients: [Option<&Settings>; 2],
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
        let sung = part.after && role.after.is_some();
        let mut brush = if sung { role.after.unwrap() } else { role.base };
        if brush.opacity == 0. || (!face && matches!(part.symbol, Symbol::Shine(..))) {
            continue;
        }
        let color = if part.after { cue.after } else { cue.before };
        let scale = cue.shadow_scale;
        let border = if part.after {
            cue.after_border.unwrap_or(cue.border)
        } else {
            cue.border
        };
        brush.border = if face {
            border
        } else if !brush.filled {
            border + (brush.border - role.style.border) * scale
        } else {
            brush.border * scale
        };
        brush.blur *= scale;
        brush.shadow = brush.shadow.map(|v| v * scale);
        let mut gradient = None;
        if face {
            brush.color = color.unwrap_or(brush.color);
            brush.outline_color = cue.outline_color.unwrap_or(brush.outline_color);
            gradient = gradients[usize::from(sung)].and_then(|g| {
                g.cue(
                    cue.size,
                    [px, py],
                    color.is_some(),
                    cue.outline_color.is_some(),
                )
            });
        }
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
        let source = match &part.symbol {
            Symbol::Bar => Source::Rectangle {
                rectangle: [w, h],
                rounded: cue.rounded,
            },
            Symbol::Icon(icon) => Source::Icon {
                icon: icon.clone(),
                size: w,
            },
            Symbol::Path(name) => Source::CuePath {
                name: name.clone(),
                size: w,
            },
            Symbol::Label(text, size, indices) => {
                let stack = indices.as_ref().map_or_else(
                    || role.fonts.clone(),
                    |ids| ids.iter().map(|&i| role.fonts[i]).collect(),
                );
                let text = super::super::shapes::Text {
                    value: text.clone(),
                    size: *size,
                    fonts: Some(stack),
                    font: None,
                    alignment: 7,
                    scale_x: 100.,
                    scale_y: 100.,
                    bold: role.style.bold,
                    italic: role.style.italic,
                    palt: false,
                    spacing: 0.,
                };
                Source::Text(text)
            }
            Symbol::Shine(disk, alpha) => {
                brush.color = 0xffffff00;
                brush.opacity = *alpha;
                brush.border = 0.;
                brush.blur = 0.;
                brush.shadow = [0.; 2];
                gradient = None;
                Source::Disk { disk: *disk }
            }
        };
        let draw = Draw {
            _nested: (),
            lyric_cell: None,
            fragment_clip: None,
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
            opacity: brush.opacity,
            motion: (!layers.is_empty()).then_some(Motion::Layers { layers }),
            clip: part
                .clip
                .clone()
                .map(crate::clips::Clip::local_keys)
                .transpose()?
                .map(Into::into),
            gradient,
            materials: Vec::new(),
            planes: Vec::new(),
            shape: Some(
                Shape {
                    source,
                    paint: brush.appearance(line.transitions.scale_border).into(),
                }
                .into(),
            ),
        };
        draws.push(draw);
    }
    Ok(())
}
