//! Draw count-ins, sharing the authored marker's flash and reservation clocks.
use super::{gradient::Settings, paint::Brush, Draw, Role, Shape, Source, TrackLine};
use crate::{
    clips::WipePath,
    cues::source::{Cue, Symbol},
    portable_scene::{layers::Layer, Motion},
};

fn shape_draw(shape: Shape, [first, stop]: [f64; 2], [x, y]: [f64; 2], opacity: f64) -> Draw {
    Draw {
        _nested: (),
        animated_border: false,
        lyric_cell: None,
        wipe_waiting: false,
        fragment_clip: None,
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
        first,
        stop,
        transform: [1., 0., 0., 1., x, y],
        opacity,
        motion: None,
        clip: None,
        gradient: None,
        materials: Vec::new(),
        planes: Vec::new(),
        shape: Some(shape.into()),
    }
}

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
    let transition = if cue.attached && !cue.chapter_lead_in {
        Layer::transitions(line.transitions.line.iter(), [0.; 2], [1.; 2], 0.)
    } else {
        None
    };
    let motion = Layer::cue(
        &cue.releases,
        &cue.flashes,
        cue.countdown_start,
        [1., 1.],
        0.,
    );
    let layers: Vec<_> = transition.into_iter().chain(motion).collect();
    if let Some(plan) = &cue.step_wipes {
        let [dx, dy] = plan.offset;
        let [first, stop] = cue.lifetime;
        let mut before = role.base;
        let mut after = role.after.unwrap_or(before);
        if face {
            before.color = cue.before.unwrap_or(before.color);
            after.color = cue.after.unwrap_or(after.color);
            if let Some(outline) = cue.outline_color {
                before.outline_color = outline;
                after.outline_color = outline;
            }
        }
        for (index, time) in plan.boundaries.windows(2).enumerate() {
            let draw_at = |brush: Brush| {
                let mut draw = shape_draw(
                    Shape {
                        source: Source::Guide(plan.shape.clone()),
                        paint: brush.appearance(line.transitions.scale_border).into(),
                    },
                    [first, stop],
                    [x + dx + index as f64 * plan.advance, y + dy],
                    brush.opacity,
                );
                draw.motion = (!layers.is_empty()).then(|| Motion::Layers {
                    layers: layers.clone(),
                });
                draw
            };
            let mut input = [
                first,
                0.,
                0.,
                plan.advance,
                0.,
                plan.advance,
                0.,
                1.,
                role.margin,
                0.,
                0.02,
                time[0],
                time[1],
                plan.advance,
            ];
            if role.blend
                && before.blur > 0.
                && before.blur == after.blur
                && before.border == after.border
                && (before.color != after.color || before.opacity != after.opacity)
            {
                let sigma = before.blur * 2. / 256f64.ln().sqrt();
                input[8] += 2. * sigma;
                let front = WipePath::paint_front(&input, 0)?;
                if let Some(draw) =
                    super::wipe::glow_mix(draw_at, before, after, front, [1., 0.], 0., sigma)
                {
                    draws.push(draw);
                }
                continue;
            }
            input[8] += plan.feather;
            input[9] = plan.feather;
            let wipe = WipePath::new(&input, 0)?;
            for (waiting, brush) in [(true, before), (false, after)] {
                let feathered = !waiting && plan.feather > 0.;
                if brush.opacity == 0. && (!feathered || before.opacity == 0.) {
                    continue;
                }
                let mut draw = draw_at(brush);
                draw.clip = Some(wipe.clip(waiting, None).into());
                if feathered {
                    super::wipe::feather(&mut draw, plan.feather, before, None, None)?;
                }
                draws.push(draw);
            }
        }
        return Ok(());
    }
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
        let mut layers = layers.clone();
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
        let shape = Shape {
            source,
            paint: brush.appearance(line.transitions.scale_border).into(),
        };
        let mut draw = shape_draw(shape, part.lifetime, [x + px, y + py], brush.opacity);
        draw.motion = (!layers.is_empty()).then_some(Motion::Layers { layers });
        draw.clip = part
            .clip
            .clone()
            .map(crate::clips::Clip::local_keys)
            .transpose()?
            .map(Into::into);
        draw.gradient = gradient;
        draws.push(draw);
    }
    Ok(())
}
