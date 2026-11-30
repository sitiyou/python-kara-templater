//! Compile planned built-in karaoke rows directly to portable scene draws in Rust.
use super::{
    layers::{self, authored},
    shapes::{Appearance, Shape, Source},
    Draw, Error, Motion, MotionProgram, Plane, Scene, ShaderPaint, Sweep,
};
use crate::{
    affine::State as AffineState,
    bindings::{Anchor, FitWindow},
    clips::{edit, wipe_partition, Clip, WipePath},
    gradient::Gradient,
    highlights::paint::{self as hl_paint, Glow, Rim},
    hook_index::Reader,
    material,
    path::Contour,
    scanline::{
        paint::{Action, InkGeometry, Mode, Paint as ScanlinePaint},
        row::{Glyph as ScanlineGlyph, Input as ScanlineInput, Unit as ScanlineUnit},
        strips,
    },
    transitions::ornament::{phases, scales_border, Kind as OrnamentKind, Underpaint},
};
use serde::Deserialize;
use std::{
    borrow::Cow,
    collections::{BTreeMap, HashMap},
    rc::Rc,
};

pub(super) const MAGIC: &[u8] = b"KPR1";
const ASS_BLUR_TO_SIGMA: f64 = 0.8493218002880191; // 2.0 / sqrt(ln(256))

fn one() -> f64 {
    1.
}
fn unit() -> [f64; 2] {
    [1., 1.]
}
fn rgba(rgb24: u32, opacity: f64) -> u32 {
    (rgb24 << 8) | (((1. - opacity) * 255.).round_ties_even().clamp(0., 255.) as u32)
}
fn rgb_floats(rgb24: u32) -> [f64; 3] {
    [16, 8, 0].map(|s| f64::from((rgb24 >> s) & 255) / 255.)
}
fn shadow_byte(shadow_opacity: f64) -> u32 {
    ((1. - shadow_opacity) * 255.)
        .round_ties_even()
        .clamp(0., 255.) as u32
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct PlannedBundle {
    width: u32,
    height: u32,
    #[serde(default)]
    start: f64,
    end: f64,
    #[serde(default)]
    source_fps: f64,
    max_bytes: Option<usize>,
    #[serde(default)]
    overlay: bool,
    path_lengths: Vec<usize>,
    #[serde(default)]
    animations: Vec<layers::Animation>,
    glow_mix_program: Option<String>,
    scanline_program: Option<String>,
    rows: Vec<PlannedRow>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct FitContext {
    scales: [f64; 2],
    display_end: f64,
    release_end: f64,
    timing_end: f64,
    adaptive: bool,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct RowRule {
    /// -1 targets the root line; >= 0 targets glyphs[target].
    target: i32,
    motion_ref: usize,
    /// 0 = time, 1 = enter, 2 = exit
    anchor_kind: u8,
    at: f64,
    duration: f64,
    offset: f64,
    hold: bool,
    compose: bool,
    /// 0 = none, 1 = before_exit, 2 = display
    fit_end: u8,
    #[serde(default)]
    curve: Option<super::Curve>,
    #[serde(default)]
    progress_offset: f64,
    #[serde(default = "one")]
    progress_scale: f64,
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct GlyphBrush {
    fill: u32,
    outline: u32,
    border: f64,
    blur: f64,
    shadow: [f64; 2],
    #[serde(default = "one")]
    opacity: f64,
    #[serde(default = "one")]
    face_opacity: f64,
    #[serde(default = "one")]
    shadow_opacity: f64,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct PlannedGroup {
    position: [f64; 2],
    #[serde(default)]
    layer: i64,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct PlannedGlyph {
    group: Option<usize>,
    path: Option<usize>,
    #[serde(default)]
    is_whitespace: bool,
    #[serde(default)]
    reading: bool,
    unit: usize,
    host: usize,
    #[serde(default)]
    layer: i64,
    position: [f64; 2],
    #[serde(default = "unit")]
    scale: [f64; 2],
    #[serde(default)]
    skew: [f64; 2],
    #[serde(default)]
    rotation: f64,
    line_pen: [f64; 2],
    base_paint: GlyphBrush,
    after_paint: GlyphBrush,
    base_glow: Option<Glow>,
    after_glow: Option<Glow>,
    before_material: Option<Gradient>,
    after_material: Option<Gradient>,
    #[serde(default)]
    face_compatible: bool,
    body_axis: [f64; 2],
    draw_axis: [f64; 2],
    #[serde(default)]
    slope: f64,
    #[serde(default)]
    pivot_y: f64,
    #[serde(default)]
    tilt: f64,
    #[serde(default)]
    feather: f64,
    passes: Vec<[f64; 3]>,
    #[serde(default)]
    pass_reverse: bool,
    #[serde(default)]
    scanline_axis: [f64; 2],
    #[serde(default)]
    scanline_parts: Vec<[f64; 4]>,
    #[serde(default)]
    scanline_notes: Vec<[f64; 2]>,
    #[serde(default)]
    scanline_width: f64,
    #[serde(default)]
    scanline_softness: f64,
    #[serde(default)]
    ink_bounds: [f64; 4],
    #[serde(default)]
    cell_top: f64,
    #[serde(default)]
    delay: f64,
    #[serde(default)]
    pulses: Vec<[f64; 6]>,
    #[serde(default)]
    em_size: f64,
    #[serde(default)]
    center: [f64; 2],
    /// Local host pen borders for reading scanlines: [primary, sung_rim, waiting_rim]
    host_pens: Option<[f64; 3]>,
    #[serde(default)]
    has_highlight: bool,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct PlannedRow {
    root_index: u32,
    #[serde(default)]
    base_layer: i64,
    display: [f64; 2],
    unplaced_start: f64,
    time_origin: f64,
    position: [f64; 2],
    fit: FitContext,
    entry: (String, f64),
    exit: (String, f64),
    stagger: f64,
    #[serde(default)]
    exit_individual: bool,
    #[serde(default)]
    reverse_wipe: bool,
    #[serde(default)]
    transformed_band: bool,
    #[serde(default)]
    has_scanline: bool,
    #[serde(default)]
    scanline_color: u32,
    #[serde(default = "one")]
    scanline_strength: f64,
    #[serde(default)]
    scanline_shader: bool,
    #[serde(default = "super::yes")]
    blend_glow: bool,
    edge_duration: f64,
    #[serde(default)]
    shine: u32,
    front_color: Option<u32>,
    secondary_outline: Option<Rim>,
    after_secondary_outline: Option<Rim>,
    timing_resume: Option<f64>,
    groups: Vec<PlannedGroup>,
    #[serde(default)]
    units: Vec<ScanlineUnit>,
    glyphs: Vec<PlannedGlyph>,
    #[serde(default)]
    rules: Vec<RowRule>,
}

struct Piece {
    layer: i64,
    brush: GlyphBrush,
    filled: bool,
    scale_border: bool,
    solid_backing: bool,
    clip_records: Option<Vec<[f64; 5]>>,
    clip_bounds: Option<[f64; 4]>,
    slope: Option<[f64; 2]>,
    gradient: Option<Gradient>,
    sweep: Option<Sweep>,
    materials: Vec<Rc<material::Clip>>,
}

impl Piece {
    fn to_appearance(&self) -> Appearance {
        Appearance {
            side: None,
            face_opacity: (self.brush.face_opacity != 1.).then_some(self.brush.face_opacity),
            filled: self.filled,
            solid_backing: self.solid_backing,
            color: rgba(self.brush.fill, self.brush.face_opacity),
            border: self.brush.border,
            scale_border: self.scale_border,
            outline_color: rgba(self.brush.outline, self.brush.face_opacity),
            blur: self.brush.blur,
            shadow: self.brush.shadow,
            shadow_color: shadow_byte(self.brush.shadow_opacity),
        }
    }
}

struct LayerBuilder {
    programs: Vec<layers::Animation>,
    root_layer: Rc<layers::Layer>,
    group_layers: Vec<Rc<layers::Layer>>,
    has_root_motion: bool,
    root_pos: [f64; 2],
    group_positions: Vec<[f64; 2]>,
}

impl LayerBuilder {
    fn build_draw(
        &self,
        glyph: &PlannedGlyph,
        path: &Rc<Vec<Contour>>,
        display: [f64; 2],
        time_origin: f64,
        appearance: Appearance,
        opacity: f64,
        pose_fill: u32,
        pose_outline: u32,
        pose_border: f64,
        glyph_layer: Option<&Rc<layers::Layer>>,
        has_glyph_motion: bool,
        clip: Option<Rc<Clip>>,
        gradient: Option<Gradient>,
        sweep: Option<Sweep>,
        materials: Vec<Rc<material::Clip>>,
        paint: Option<ShaderPaint>,
        planes: Vec<Plane>,
    ) -> Draw {
        let animated = self.has_root_motion || has_glyph_motion;
        let (transform, draw_opacity, motion) = if animated {
            let mut stack = Vec::with_capacity(3);
            stack.push(self.root_layer.clone());
            if let Some(gi) = glyph.group {
                stack.push(self.group_layers[gi].clone());
            }
            if let Some(gl) = glyph_layer {
                stack.push(gl.clone());
            } else {
                stack.push(layers::Layer::static_pose(layers::Pose {
                    position: glyph.position,
                    scale: glyph.scale,
                    skew: glyph.skew,
                    rotation: glyph.rotation,
                    opacity,
                    border: pose_border,
                    fill: rgb_floats(pose_fill),
                    outline: rgb_floats(pose_outline),
                }));
            }
            (
                super::identity(),
                1.,
                Some(Motion::Layers { layers: stack }),
            )
        } else {
            let gp = glyph.group.map_or([0., 0.], |gi| self.group_positions[gi]);
            let pose = AffineState::from([
                self.root_pos[0] + gp[0] + glyph.position[0],
                self.root_pos[1] + gp[1] + glyph.position[1],
                glyph.scale[0],
                glyph.scale[1],
                glyph.skew[0],
                glyph.skew[1],
                glyph.rotation,
                opacity,
            ])
            .matrix();
            (pose.values(), opacity, None)
        };
        let shape = if planes.is_empty() {
            Some(Rc::new(Shape {
                paint: Rc::new(appearance),
                source: Source::Guide(path.clone()),
            }))
        } else {
            None
        };
        Draw {
            _nested: (),
            local_paint_keys: None,
            ancestry: Default::default(),
            layer_refs: None,
            layer_stack: None,
            clip_ref: None,
            shape_ref: None,
            material_refs: None,
            clock_start: Some(time_origin),
            band: None,
            sweep,
            paint,
            first: display[0],
            stop: display[1],
            transform,
            opacity: draw_opacity,
            motion,
            clip,
            gradient,
            materials,
            shape,
            planes,
        }
    }
}

fn fit_rules(
    row: &PlannedRow,
    programs: &mut Vec<layers::Animation>,
) -> Result<(Vec<authored::Clip>, Vec<Vec<authored::Clip>>), Error> {
    let fit = FitWindow {
        scales: row.fit.scales,
        display: row.fit.display_end,
        release: row.fit.release_end,
        timing: row.fit.timing_end,
        adaptive: row.fit.adaptive,
    };
    let clock = [row.display[0], row.display[1], row.time_origin];
    let mut root_clips = Vec::new();
    let mut glyph_clips: Vec<Vec<authored::Clip>> =
        (0..row.glyphs.len()).map(|_| Vec::new()).collect();
    for rule in &row.rules {
        let anchor = match rule.anchor_kind {
            0 => Anchor::Time(rule.at),
            1 => Anchor::Display("enter"),
            2 => Anchor::Display("exit"),
            _ => return Err("invalid planned rule anchor".into()),
        };
        let fit_end = match rule.fit_end {
            0 => None,
            1 => Some("before_exit"),
            2 => Some("display"),
            _ => return Err("invalid planned rule fit_end".into()),
        };
        let Some(fitted) = fit.fit(anchor, rule.duration, rule.offset, false, fit_end, rule.hold)
        else {
            continue;
        };
        let [start, duration] = fitted.position(clock);
        let mut motion_ref = rule.motion_ref;
        let mut progress_scale = rule.progress_scale;
        if fitted.prefix != 1. {
            let program = programs
                .get(motion_ref)
                .ok_or("invalid planned animation index")?;
            if program.is_zoom() {
                let updated = program.with_zoom_prefix(fitted.prefix);
                motion_ref = programs.len();
                programs.push(updated);
            } else if program.is_shader_motion() {
                progress_scale *= fitted.prefix;
            } else {
                return Err("unsupported planned animation prefix".into());
            }
        }
        let clip = authored::Clip::by_ref(
            motion_ref,
            start,
            duration,
            rule.compose,
            fitted.hold,
            rule.curve.clone(),
            progress_scale,
            rule.progress_offset,
        );
        if rule.target < 0 {
            root_clips.push(clip);
        } else {
            let idx = rule.target as usize;
            glyph_clips
                .get_mut(idx)
                .ok_or("planned rule target outside glyphs")?
                .push(clip);
        }
    }
    Ok((root_clips, glyph_clips))
}

fn can_merge_wipe(before: &Piece, after: &Piece) -> Option<u32> {
    let (Some(a), Some(b)) = (&before.clip_records, &after.clip_records) else {
        return None;
    };
    if before.layer != after.layer
        || before.filled != after.filled
        || before.scale_border != after.scale_border
        || before.solid_backing != after.solid_backing
        || before.slope != after.slope
        || before.brush.border != after.brush.border
        || before.brush.blur != after.brush.blur
        || before.brush.shadow != after.brush.shadow
        || before.brush.opacity != after.brush.opacity
        || before.brush.face_opacity != after.brush.face_opacity
        || before.brush.shadow_opacity != after.brush.shadow_opacity
        || before.materials.len() != after.materials.len()
        || !before
            .materials
            .iter()
            .zip(&after.materials)
            .all(|(x, y)| Rc::ptr_eq(x, y))
    {
        return None;
    }
    if let Some(s) = &after.sweep {
        if s.before_color != rgba(before.brush.fill, before.brush.face_opacity)
            || s.before_outline_color != rgba(before.brush.outline, before.brush.face_opacity)
            || s.before_gradient != before.gradient
        {
            return None;
        }
    }
    let edge = wipe_partition(a, b);
    (edge >= 0).then_some(edge as u32)
}

fn push_piece(
    builder: &LayerBuilder,
    glyph: &PlannedGlyph,
    path: &Rc<Vec<Contour>>,
    display: [f64; 2],
    time_origin: f64,
    piece: Piece,
    glyph_clips: &[authored::Clip],
    layer_cache: &mut HashMap<(u64, u64, u32, u32), Rc<layers::Layer>>,
    root_index: u32,
    out: &mut Vec<(Draw, (i64, u32))>,
) -> Result<(), Error> {
    let has_glyph_motion = !glyph_clips.is_empty();
    let animated = builder.has_root_motion || has_glyph_motion;
    let glyph_layer = if animated {
        let key = (
            piece.brush.opacity.to_bits(),
            piece.brush.border.to_bits(),
            piece.brush.fill,
            piece.brush.outline,
        );
        if let Some(cached) = layer_cache.get(&key) {
            Some(cached.clone())
        } else {
            let base = layers::Pose {
                position: glyph.position,
                scale: glyph.scale,
                skew: glyph.skew,
                rotation: glyph.rotation,
                opacity: piece.brush.opacity,
                border: piece.brush.border,
                fill: rgb_floats(piece.brush.fill),
                outline: rgb_floats(piece.brush.outline),
            };
            let built = if has_glyph_motion {
                let timeline = authored::Timeline {
                    origin: time_origin,
                    clips: glyph_clips
                        .iter()
                        .map(|c| {
                            authored::Clip::by_ref(
                                c.motion_ref.unwrap(),
                                c.at,
                                c.duration,
                                c.compose,
                                c.hold,
                                c.curve.clone(),
                                c.progress_scale,
                                c.progress_offset,
                            )
                        })
                        .collect(),
                };
                layers::Layer::from_timeline(base, timeline, &builder.programs)?
            } else {
                layers::Layer::static_pose(base)
            };
            layer_cache.insert(key, built.clone());
            Some(built)
        }
    } else {
        None
    };
    let clip = piece.clip_records.as_deref().map(|recs| {
        Rc::new(Clip::from_records_with_bounds(
            piece.clip_bounds.unwrap_or([0., 0., 1., 1.]),
            recs,
            piece.slope,
        ))
    });
    let appearance = piece.to_appearance();
    let draw = builder.build_draw(
        glyph,
        path,
        display,
        time_origin,
        appearance,
        piece.brush.opacity,
        piece.brush.fill,
        piece.brush.outline,
        piece.brush.border,
        glyph_layer.as_ref(),
        has_glyph_motion,
        clip,
        piece.gradient,
        piece.sweep,
        piece.materials,
        None,
        Vec::new(),
    );
    out.push((draw, (piece.layer, root_index)));
    Ok(())
}

fn push_pair(
    builder: &LayerBuilder,
    glyph: &PlannedGlyph,
    path: &Rc<Vec<Contour>>,
    display: [f64; 2],
    time_origin: f64,
    waiting: Piece,
    mut sung: Piece,
    allow_merge: bool,
    glyph_clips: &[authored::Clip],
    layer_cache: &mut HashMap<(u64, u64, u32, u32), Rc<layers::Layer>>,
    root_index: u32,
    out: &mut Vec<(Draw, (i64, u32))>,
) -> Result<(), Error> {
    if allow_merge
        && glyph_clips
            .iter()
            .all(|c| builder.programs[c.motion_ref.unwrap()].allows_wipe_merge())
    {
        if let Some(edge) = can_merge_wipe(&waiting, &sung) {
            let sweep = match sung.sweep.take() {
                Some(mut s) => {
                    s.edge = Some(edge);
                    s
                }
                None => Sweep {
                    edge: Some(edge),
                    width: 0.,
                    before_color: rgba(waiting.brush.fill, waiting.brush.face_opacity),
                    before_outline_color: rgba(waiting.brush.outline, waiting.brush.face_opacity),
                    before_gradient: waiting.gradient,
                    front_color: None,
                },
            };
            sung.sweep = Some(sweep);
            return push_piece(
                builder,
                glyph,
                path,
                display,
                time_origin,
                sung,
                glyph_clips,
                layer_cache,
                root_index,
                out,
            );
        }
    }
    push_piece(
        builder,
        glyph,
        path,
        display,
        time_origin,
        waiting,
        glyph_clips,
        layer_cache,
        root_index,
        out,
    )?;
    push_piece(
        builder,
        glyph,
        path,
        display,
        time_origin,
        sung,
        glyph_clips,
        layer_cache,
        root_index,
        out,
    )
}

fn make_stroke(path: &[Contour], pad: f64, color: u32) -> Result<Option<(Plane, Rc<[f32]>)>, Error> {
    if path.is_empty() {
        return Ok(None);
    }
    let geometry = crate::path::grid(path, pad + 1., false)?;
    let plane = Plane {
        x: geometry[0],
        y: geometry[1],
        width: geometry[2] as u32,
        height: geometry[3] as u32,
        offset: 0,
        length: 0,
        solid: true,
        color,
        kind: 1,
    };
    Ok(Some((
        plane,
        geometry[4..].iter().map(|&n| n as f32).collect(),
    )))
}

#[allow(clippy::too_many_arguments)]
fn lower_row(
    row: &PlannedRow,
    paths: &[Rc<Vec<Contour>>],
    base_programs: &[layers::Animation],
    scene_window: [f64; 2],
    glow_mix_program: Option<&str>,
    scanline_program: Option<&str>,
    used_glow_mix: &mut bool,
    used_scanline: &mut bool,
    out: &mut Vec<(Draw, (i64, u32))>,
) -> Result<(), Error> {
    if row.display[1] <= row.display[0]
        || row.display[1] <= scene_window[0]
        || row.display[0] >= scene_window[1]
    {
        return Ok(());
    }
    let mut programs = base_programs.to_vec();
    let (root_clips, glyph_clips) = fit_rules(row, &mut programs)?;
    let has_root_motion = !root_clips.is_empty();
    let root_pose = layers::Pose {
        position: row.position,
        ..layers::Pose::default()
    };
    let root_layer = if has_root_motion {
        layers::Layer::from_timeline(
            root_pose,
            authored::Timeline {
                origin: row.time_origin,
                clips: root_clips,
            },
            &programs,
        )?
    } else {
        layers::Layer::static_pose(root_pose)
    };
    let group_layers: Vec<_> = row
        .groups
        .iter()
        .map(|g| {
            layers::Layer::static_pose(layers::Pose {
                position: g.position,
                ..layers::Pose::default()
            })
        })
        .collect();
    let group_positions: Vec<_> = row.groups.iter().map(|g| g.position).collect();
    let builder = LayerBuilder {
        programs,
        root_layer,
        group_layers,
        has_root_motion,
        root_pos: row.position,
        group_positions,
    };

    // Ornament planning (scale_border, underpaint releases, glow/stretch passes).
    let entry = (row.entry.0.as_str(), row.entry.1);
    let exit = (row.exit.0.as_str(), row.exit.1);
    let scale_border = scales_border(entry, exit);
    let body_count = row.glyphs.iter().filter(|g| !g.reading).count();
    let release_times = Underpaint::new(
        exit,
        row.exit_individual,
        row.glyphs.iter().map(|g| (g.reading, g.host)),
    )?
    .map(|u| u.times(row.display[1], exit.1, row.stagger));
    let ornament_passes: Vec<_> = phases(entry, exit).collect();
    let has_ornament_passes = !ornament_passes.is_empty();

    // Scanline row planning (once per row, matching KaraokeEffects._scanline_row).
    let scanline_row = if row.has_scanline {
        let glyphs: Vec<ScanlineGlyph> = row
            .glyphs
            .iter()
            .map(|g| ScanlineGlyph {
                unit: g.unit,
                reading: g.reading,
                axis: g.scanline_axis,
                delay: g.delay,
                notes: g.scanline_notes.clone(),
                parts: g.scanline_parts.clone(),
            })
            .collect();
        Some(
            ScanlineInput {
                reverse: row.reverse_wipe,
                transformed: row.transformed_band,
                units: row
                    .units
                    .iter()
                    .map(|u| ScanlineUnit {
                        active: u.active,
                        reading_only: u.reading_only,
                        end: u.end,
                    })
                    .collect(),
                glyphs,
            }
            .plan()?,
        )
    } else {
        None
    };

    let trim_limit = row.display[1] - row.time_origin;
    let mut body_ordinal = 0usize;

    for (slot, glyph) in row.glyphs.iter().enumerate() {
        let current_body_index = if glyph.reading {
            None
        } else {
            let idx = body_ordinal;
            body_ordinal += 1;
            Some(idx)
        };
        let Some(path_idx) = glyph.path else {
            continue;
        };
        let path = &paths[path_idx];
        if path.is_empty() {
            continue;
        }
        let group_layer = glyph.group.map_or(0, |gi| row.groups[gi].layer);
        let base_layer = row.base_layer + group_layer + glyph.layer;
        let clips = &glyph_clips[slot];
        let mut layer_cache = HashMap::new();

        // Untimed / unhighlighted glyph (no highlight chosen or zero-width axis).
        if !glyph.has_highlight || glyph.passes.is_empty() {
            let brush = glyph.base_paint.clone();
            let piece = Piece {
                layer: base_layer,
                brush,
                filled: true,
                scale_border,
                solid_backing: false,
                clip_records: None,
                clip_bounds: None,
                slope: None,
                gradient: glyph.before_material.clone(),
                sweep: None,
                materials: Vec::new(),
            };
            push_piece(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                piece,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
            continue;
        }

        // 1. Highlight paint plan (matches LyricHighlights._paint_glyphs).
        let waiting_rim = row.secondary_outline;
        let sung_rim = row.after_secondary_outline.or(row.secondary_outline);
        let pass_start = glyph.passes[0][0];
        let pass_end = glyph.passes.last().unwrap()[1];
        let hl_plan = hl_paint::Request {
            layers: vec![
                hl_paint::Paint {
                    border: glyph.base_paint.border,
                    blur: glyph.base_paint.blur,
                    shadow_x: glyph.base_paint.shadow[0],
                    opacity: glyph.base_paint.opacity,
                    rim_width: waiting_rim.map_or(0., |r| r.width),
                    glow: glyph.base_glow,
                },
                hl_paint::Paint {
                    border: glyph.after_paint.border,
                    blur: glyph.after_paint.blur,
                    shadow_x: glyph.after_paint.shadow[0],
                    opacity: glyph.after_paint.opacity,
                    rim_width: sung_rim.map_or(0., |r| r.width),
                    glow: glyph.after_glow,
                },
            ],
            tilt: glyph.tilt,
            scale: glyph.scale[0],
            blend_glow: row.blend_glow && pass_start < pass_end,
            stack: Some(hl_paint::Stack::Wipe),
        }
        .plan()
        .map_err(Error::Message)?;

        let slope_proj = (glyph.slope != 0.).then_some([glyph.slope, glyph.pivot_y]);
        let flags = u32::from(glyph.pass_reverse);
        let mut wipe_input = vec![
            row.time_origin,
            glyph.delay,
            glyph.body_axis[0],
            glyph.body_axis[1],
            glyph.draw_axis[0],
            glyph.draw_axis[1],
            glyph.line_pen[0],
            glyph.scale[0],
            hl_plan.padding + glyph.feather,
            glyph.feather,
            row.edge_duration,
        ];
        for p in &glyph.passes {
            wipe_input.extend_from_slice(p);
        }
        let wipe = WipePath::new(&wipe_input, flags)?;
        let waiting_raw = wipe.records(true);
        let sung_raw = wipe.records(false);

        let mut waiting_face_keys = waiting_raw.clone();
        let mut sung_face_keys = sung_raw.clone();
        let mut waiting_rim_keys = waiting_raw.clone();
        let mut sung_rim_keys = sung_raw.clone();
        let waiting_glow_keys_raw = waiting_raw;
        let sung_glow_keys_raw = sung_raw;

        // Blended glow front (if blend_glow applies).
        let blended_glow = if let Some(blend) = hl_plan.blend {
            let base_g = glyph.base_glow.ok_or("missing base glow for blend")?;
            let after_g = glyph.after_glow.ok_or("missing after glow for blend")?;
            let sigma = base_g.blur * ASS_BLUR_TO_SIGMA / glyph.scale[0];
            let mut halo_input = wipe_input.clone();
            halo_input[8] = hl_plan.padding + 2. * sigma;
            halo_input[9] = 0.;
            let front = WipePath::paint_front(&halo_input, flags)?;
            let sign = if glyph.pass_reverse { -1. } else { 1. };
            let axis = [sign, sign * glyph.slope];
            let origin = sign * glyph.slope * glyph.pivot_y;
            let opacity = blend[0].max(blend[1]);
            let alphas = [blend[0] / opacity, blend[1] / opacity];
            let mut clip = material::Clip::glow_mix(
                front,
                axis,
                origin,
                sigma,
                [base_g.color << 8, after_g.color << 8],
                alphas,
            );
            let mat_start = row.unplaced_start - row.time_origin;
            clip.set_clock(glow_mix_program, mat_start, None);
            let active =
                (row.time_origin + mat_start).max(scene_window[0]) < row.display[1].min(scene_window[1]);
            let mats = if active {
                *used_glow_mix = true;
                vec![Rc::new(clip)]
            } else {
                Vec::new()
            };
            Some(Piece {
                layer: base_layer + i64::from(hl_plan.glow_layer),
                brush: GlyphBrush {
                    fill: base_g.color,
                    outline: base_g.color,
                    border: base_g.border,
                    blur: base_g.blur,
                    shadow: [0., 0.],
                    opacity,
                    face_opacity: glyph.base_paint.face_opacity,
                    shadow_opacity: glyph.base_paint.shadow_opacity,
                },
                filled: true,
                scale_border: false,
                solid_backing: true,
                clip_records: None,
                clip_bounds: None,
                slope: None,
                gradient: None,
                sweep: None,
                materials: mats,
            })
        } else {
            None
        };

        // 2. Scanline planning for this glyph (matches KaraokeEffects._ornaments).
        let mut face_tints: Vec<Rc<material::Clip>> = Vec::new();
        let mut rim_tints: Vec<Rc<material::Clip>> = Vec::new();
        let mut extra_pieces: Vec<Piece> = Vec::new();
        let mut face_caps: Vec<(bool, Vec<[f64; 5]>)> = Vec::new();
        let mut rim_caps: Vec<(bool, Vec<[f64; 5]>)> = Vec::new();

        if let Some(srow) = &scanline_row {
            if !glyph.is_whitespace && glyph.scanline_width > 0. {
                let hard_rim = |border: Option<f64>, opacity: f64| -> Option<[f64; 2]> {
                    border
                        .filter(|&b| b > glyph.base_paint.border && opacity > 0.)
                        .map(|b| [b, opacity])
                };
                let sp = ScanlinePaint {
                    mode: Mode::Color,
                    brightness: 0.6,
                    border: glyph.base_paint.border,
                    opacity: glyph.base_paint.opacity,
                    rims: [
                        hard_rim(hl_plan.layers[1].rim_border, glyph.after_paint.opacity),
                        hard_rim(hl_plan.layers[0].rim_border, glyph.base_paint.opacity),
                    ],
                    host: glyph.host_pens,
                    feather: glyph.feather * glyph.scale[0],
                    softness: glyph.scanline_softness,
                    keyed_pair: true,
                    face_compatible: glyph.face_compatible,
                    rim_compatible: true,
                    solid_face: true,
                    solid_rim: true,
                    adjustable: false,
                    shader: row.scanline_shader,
                };
                if sp.validate() {
                    let pen = sp.pen();
                    let geom = InkGeometry {
                        ink: glyph.ink_bounds,
                        cell_top: glyph.cell_top,
                        scale: glyph.scale,
                        center_y: glyph.line_pen[1] + glyph.pivot_y * glyph.scale[1],
                        tilt: glyph.slope.abs() * glyph.scale[0] / glyph.scale[1],
                    };
                    let ([left, right], rows) =
                        geom.bounds(glyph.scanline_width, pen.padding, row.transformed_band);
                    let pulse_flat: Vec<f64> = glyph.pulses.iter().flatten().copied().collect();
                    let (disjoint, band_paths) = srow.bands(
                        slot,
                        [left, right, row.time_origin, glyph.line_pen[0], glyph.scale[0]],
                        row.timing_resume,
                        glyph.scanline_width,
                        &pulse_flat,
                    )?;
                    if !band_paths.is_empty() {
                        let plans = sp.layers(pen, row.transformed_band, disjoint);
                        let mut shared_tints: HashMap<(usize, u64, u64), Rc<material::Clip>> =
                            HashMap::new();
                        for plan in plans {
                            let strip_rows = if plan.full_height {
                                [-65536., 65536.]
                            } else {
                                rows
                            };
                            match plan.action {
                                Action::Tint => {
                                    for (idx, bpath) in band_paths.iter().enumerate() {
                                        let first = bpath[0][0];
                                        let last = bpath.last().unwrap()[0];
                                        if last <= first {
                                            continue;
                                        }
                                        let active = (row.time_origin + first).max(scene_window[0])
                                            < (row.time_origin + last).min(scene_window[1]);
                                        if !active {
                                            continue;
                                        }
                                        let key = (
                                            idx,
                                            strip_rows[0].to_bits(),
                                            strip_rows[1].to_bits(),
                                        );
                                        let clip = shared_tints
                                            .entry(key)
                                            .or_insert_with(|| {
                                                let mut c = material::Clip::scanline(
                                                    bpath,
                                                    0.,
                                                    [glyph.slope, glyph.slope * glyph.pivot_y],
                                                    strip_rows,
                                                    [
                                                        glyph.scanline_width,
                                                        glyph.scanline_softness,
                                                        row.scanline_strength,
                                                    ],
                                                    row.scanline_color << 8,
                                                    false,
                                                );
                                                c.set_clock(
                                                    scanline_program,
                                                    first,
                                                    Some(last - first),
                                                );
                                                *used_scanline = true;
                                                Rc::new(c)
                                            })
                                            .clone();
                                        if plan.rim {
                                            rim_tints.push(clip);
                                        } else {
                                            face_tints.push(clip);
                                        }
                                    }
                                }
                                Action::Overlay => {
                                    for bpath in &band_paths {
                                        let first = bpath[0][0];
                                        let last = bpath.last().unwrap()[0];
                                        if last <= first
                                            || row.display[0] >= row.time_origin + last
                                            || row.display[1] <= row.time_origin + first
                                            || strip_rows[1] <= strip_rows[0]
                                        {
                                            continue;
                                        }
                                        let mut c = material::Clip::scanline(
                                            bpath,
                                            0.,
                                            [glyph.slope, glyph.slope * glyph.pivot_y],
                                            strip_rows,
                                            [
                                                glyph.scanline_width,
                                                glyph.scanline_softness,
                                                row.scanline_strength,
                                            ],
                                            row.scanline_color << 8,
                                            true,
                                        );
                                        let mat_start = (row.unplaced_start - row.time_origin).min(0.);
                                        c.set_clock(scanline_program, mat_start, None);
                                        let active =
                                            (row.time_origin + mat_start).max(scene_window[0])
                                                < row.display[1].min(scene_window[1]);
                                        let mats = if active {
                                            *used_scanline = true;
                                            vec![Rc::new(c)]
                                        } else {
                                            Vec::new()
                                        };
                                        let gate = vec![
                                            [first, 0., strip_rows[0], 0., strip_rows[1]],
                                            [first, -65536., strip_rows[0], 65536., strip_rows[1]],
                                            [last, -65536., strip_rows[0], 65536., strip_rows[1]],
                                            [last, 0., strip_rows[0], 0., strip_rows[1]],
                                        ];
                                        let (brush, filled, overlay_layer) = if plan.rim {
                                            let rim = sung_rim.unwrap();
                                            let b = GlyphBrush {
                                                fill: rim.color,
                                                outline: rim.color,
                                                border: hl_plan.layers[1].rim_border.unwrap(),
                                                blur: 0.,
                                                shadow: [0., 0.],
                                                opacity: glyph.after_paint.opacity,
                                                face_opacity: glyph.after_paint.face_opacity,
                                                shadow_opacity: glyph.after_paint.shadow_opacity,
                                            };
                                            (b, false, base_layer + 1)
                                        } else {
                                            let mut b = glyph.base_paint.clone();
                                            if let Some(rep) = pen.replacement {
                                                b.border = rep;
                                            }
                                            b.blur = 0.;
                                            b.shadow = [0., 0.];
                                            (b, true, base_layer + 2)
                                        };
                                        extra_pieces.push(Piece {
                                            layer: overlay_layer,
                                            brush,
                                            filled,
                                            scale_border,
                                            solid_backing: false,
                                            clip_records: Some(edit::trim_end(&gate, trim_limit)),
                                            clip_bounds: Some([-65536., strip_rows[0], 65536., strip_rows[1]]),
                                            slope: None,
                                            gradient: None,
                                            sweep: None,
                                            materials: mats,
                                        });
                                    }
                                }
                                Action::OutsideStrips | Action::CappedStrips | Action::Strips => {
                                    let capped = matches!(plan.action, Action::CappedStrips);
                                    if matches!(
                                        plan.action,
                                        Action::OutsideStrips | Action::CappedStrips
                                    ) {
                                        let (w_keys, s_keys, caps_out) = if plan.rim {
                                            (&mut waiting_rim_keys, &mut sung_rim_keys, &mut rim_caps)
                                        } else {
                                            (
                                                &mut waiting_face_keys,
                                                &mut sung_face_keys,
                                                &mut face_caps,
                                            )
                                        };
                                        let half = glyph.scanline_width / 2.;
                                        let (left_is_waiting, right_is_waiting) =
                                            (row.reverse_wipe, !row.reverse_wipe);
                                        for (is_left, is_waiting) in
                                            [(true, left_is_waiting), (false, right_is_waiting)]
                                        {
                                            let src = if is_waiting { &*w_keys } else { &*s_keys };
                                            let offset = if is_left { -half } else { half };
                                            let cut =
                                                edit::outside_paths(src, is_left, offset, &band_paths);
                                            if capped {
                                                let mid = edit::limit_rows(&cut, rows[0], rows[1]);
                                                let above =
                                                    edit::limit_rows(src, -65536., rows[0]);
                                                let below =
                                                    edit::limit_rows(src, rows[1], 65536.);
                                                if is_waiting {
                                                    *w_keys = mid;
                                                } else {
                                                    *s_keys = mid;
                                                }
                                                caps_out.push((is_waiting, above));
                                                caps_out.push((is_waiting, below));
                                            } else if is_waiting {
                                                *w_keys = cut;
                                            } else {
                                                *s_keys = cut;
                                            }
                                        }
                                    }
                                    // Emit hard solid scanline strip(s).
                                    let same_coverage = if plan.rim {
                                        hl_plan.layers[0].rim_border == hl_plan.layers[1].rim_border
                                            && glyph.base_paint.opacity == glyph.after_paint.opacity
                                    } else {
                                        glyph.base_paint.border == glyph.after_paint.border
                                            && glyph.base_paint.opacity == glyph.after_paint.opacity
                                    };
                                    let strip_flags = u32::from(plan.paired)
                                        | (u32::from(same_coverage) << 1)
                                        | (1u32 << 2) // same_paint = true for Mode::Color
                                        | (u32::from(row.reverse_wipe) << 3);
                                    for bpath in &band_paths {
                                        let Some(strips_list) = strips::plan_strips(
                                            bpath,
                                            glyph.scanline_width,
                                            glyph.scanline_softness,
                                            strip_rows,
                                            strip_flags,
                                        ) else {
                                            continue;
                                        };
                                        for sp_item in strips_list {
                                            let (brush, filled, strip_layer) = if plan.rim {
                                                let rim_b = if sp_item.sung_host {
                                                    hl_plan.layers[1].rim_border.unwrap()
                                                } else {
                                                    hl_plan.layers[0].rim_border.unwrap()
                                                };
                                                let op = if sp_item.sung_host {
                                                    glyph.after_paint.opacity
                                                } else {
                                                    glyph.base_paint.opacity
                                                };
                                                let b = GlyphBrush {
                                                    fill: row.scanline_color,
                                                    outline: row.scanline_color,
                                                    border: rim_b,
                                                    blur: 0.,
                                                    shadow: if sp_item.sung_host {
                                                        glyph.after_paint.shadow
                                                    } else {
                                                        glyph.base_paint.shadow
                                                    },
                                                    opacity: op * sp_item.weight,
                                                    face_opacity: glyph.after_paint.face_opacity,
                                                    shadow_opacity: glyph.after_paint.shadow_opacity,
                                                };
                                                (b, false, base_layer - 1)
                                            } else if plan.paired {
                                                let host_b = if sp_item.sung_host {
                                                    &glyph.after_paint
                                                } else {
                                                    &glyph.base_paint
                                                };
                                                let b = GlyphBrush {
                                                    fill: row.scanline_color,
                                                    outline: row.scanline_color,
                                                    border: pen.replacement.unwrap_or(host_b.border),
                                                    blur: host_b.blur,
                                                    shadow: if hl_plan.layers[usize::from(
                                                        sp_item.sung_host,
                                                    )]
                                                    .rim_border
                                                    .is_some()
                                                    {
                                                        [0., 0.]
                                                    } else {
                                                        host_b.shadow
                                                    },
                                                    opacity: host_b.opacity * sp_item.weight,
                                                    face_opacity: host_b.face_opacity,
                                                    shadow_opacity: host_b.shadow_opacity,
                                                };
                                                (b, true, base_layer)
                                            } else {
                                                let mut b = glyph.base_paint.clone();
                                                if let Some(rep) = pen.replacement {
                                                    b.border = rep;
                                                }
                                                b.fill = row.scanline_color;
                                                b.outline = row.scanline_color;
                                                b.blur = 0.;
                                                b.shadow = [0., 0.];
                                                b.opacity *= sp_item.weight;
                                                (b, true, base_layer + 2)
                                            };
                                            extra_pieces.push(Piece {
                                                layer: strip_layer,
                                                brush,
                                                filled,
                                                scale_border,
                                                solid_backing: false,
                                                clip_records: Some(edit::trim_end(
                                                    &sp_item.records,
                                                    trim_limit,
                                                )),
                                                clip_bounds: None,
                                                slope: slope_proj,
                                                gradient: None,
                                                sweep: None,
                                                materials: Vec::new(),
                                            });
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // 3. Trim masks at placement.display.end - time_origin (matches with_display)
        //    and apply underpaint release (matches _display_ornaments).
        waiting_face_keys = edit::trim_end(&waiting_face_keys, trim_limit);
        sung_face_keys = edit::trim_end(&sung_face_keys, trim_limit);
        waiting_rim_keys = edit::trim_end(&waiting_rim_keys, trim_limit);
        sung_rim_keys = edit::trim_end(&sung_rim_keys, trim_limit);
        let mut waiting_glow_keys = edit::trim_end(&waiting_glow_keys_raw, trim_limit);
        let sung_glow_keys = edit::trim_end(&sung_glow_keys_raw, trim_limit);

        let release_at = release_times
            .as_ref()
            .filter(|_| !glyph.is_whitespace)
            .map(|times| times[slot] - row.time_origin);
        if let Some(t) = release_at {
            waiting_face_keys = edit::release(&waiting_face_keys, t);
            waiting_rim_keys = edit::release(&waiting_rim_keys, t);
            if blended_glow.is_none() {
                waiting_glow_keys = edit::release(&waiting_glow_keys, t);
            }
        }

        // 4. Emit glow layer(s).
        if let Some(mut glow_piece) = blended_glow {
            glow_piece.scale_border = scale_border && !glyph.is_whitespace;
            push_piece(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                glow_piece,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
        } else {
            let glow_layer = base_layer + i64::from(hl_plan.glow_layer);
            let mk_glow = |idx: usize, keys: Vec<[f64; 5]>| -> Option<Piece> {
                let op = hl_plan.layers[idx].glow_opacity?;
                let g = if idx == 0 {
                    glyph.base_glow?
                } else {
                    glyph.after_glow?
                };
                let src_brush = if idx == 0 {
                    &glyph.base_paint
                } else {
                    &glyph.after_paint
                };
                let sweep = (idx == 1 && glyph.feather > 0.).then(|| {
                    let bg = glyph.base_glow.unwrap_or(g);
                    Sweep {
                        edge: None,
                        width: glyph.feather,
                        before_color: rgba(bg.color, src_brush.face_opacity),
                        before_outline_color: rgba(bg.color, src_brush.face_opacity),
                        before_gradient: None,
                        front_color: None,
                    }
                });
                Some(Piece {
                    layer: glow_layer,
                    brush: GlyphBrush {
                        fill: g.color,
                        outline: g.color,
                        border: g.border,
                        blur: g.blur,
                        shadow: [0., 0.],
                        opacity: op,
                        face_opacity: src_brush.face_opacity,
                        shadow_opacity: src_brush.shadow_opacity,
                    },
                    filled: true,
                    scale_border: scale_border && !glyph.is_whitespace,
                    solid_backing: false,
                    clip_records: Some(keys),
                    clip_bounds: None,
                    slope: slope_proj,
                    gradient: None,
                    sweep,
                    materials: Vec::new(),
                })
            };
            match (
                mk_glow(0, waiting_glow_keys),
                mk_glow(1, sung_glow_keys),
            ) {
                (Some(w), Some(s)) => push_pair(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    w,
                    s,
                    !(has_ornament_passes && hl_plan.glow_layer == -1 && !glyph.reading),
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?,
                (Some(p), None) | (None, Some(p)) => push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    p,
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?,
                (None, None) => {}
            }
        }

        // 5. Emit secondary outline (rim) layer(s) + echoes/stretch halos at base_layer - 1.
        let mk_rim = |idx: usize, keys: Vec<[f64; 5]>, tints: &[Rc<material::Clip>]| -> Option<Piece> {
            let rim_b = hl_plan.layers[idx].rim_border?;
            let rim = if idx == 0 { waiting_rim? } else { sung_rim? };
            let src_brush = if idx == 0 {
                &glyph.base_paint
            } else {
                &glyph.after_paint
            };
            let sweep = (idx == 1 && glyph.feather > 0.)
                .then(|| waiting_rim.filter(|r| r.width > 0.))
                .flatten()
                .map(|wr| Sweep {
                    edge: None,
                    width: glyph.feather,
                    before_color: rgba(wr.color, src_brush.face_opacity),
                    before_outline_color: rgba(wr.color, src_brush.face_opacity),
                    before_gradient: None,
                    front_color: None,
                });
            Some(Piece {
                layer: base_layer - 1,
                brush: GlyphBrush {
                    fill: rim.color,
                    outline: rim.color,
                    border: rim_b,
                    blur: 0.,
                    shadow: src_brush.shadow,
                    opacity: src_brush.opacity,
                    face_opacity: src_brush.face_opacity,
                    shadow_opacity: src_brush.shadow_opacity,
                },
                filled: false,
                scale_border: scale_border && !glyph.is_whitespace,
                solid_backing: false,
                clip_records: Some(keys),
                clip_bounds: None,
                slope: slope_proj,
                gradient: None,
                sweep,
                materials: tints.to_vec(),
            })
        };
        let has_echo_between = has_ornament_passes && !glyph.reading && !glyph.is_whitespace;
        let w_rim_piece = mk_rim(0, waiting_rim_keys, &rim_tints);
        let s_rim_piece = mk_rim(1, sung_rim_keys, &rim_tints);

        // Emit waiting rim, then any echoes/halos (inserted after waiting face in DFS order), then sung rim!
        if has_echo_between || !rim_caps.is_empty() {
            if let Some(w) = w_rim_piece {
                push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    w,
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?;
            }
            for (is_waiting, cap_keys) in rim_caps.iter().filter(|(w, _)| *w) {
                if let Some(c) = mk_rim(usize::from(!*is_waiting), edit::trim_end(cap_keys, trim_limit), &[]) {
                    push_piece(
                        &builder,
                        glyph,
                        path,
                        row.display,
                        row.time_origin,
                        c,
                        clips,
                        &mut layer_cache,
                        row.root_index,
                        out,
                    )?;
                }
            }
            if has_echo_between {
                let idx = current_body_index.unwrap();
                emit_ornament_copies(
                    &builder,
                    glyph,
                    path,
                    row,
                    &ornament_passes,
                    idx,
                    body_count,
                    base_layer - 1,
                    scene_window,
                    out,
                )?;
            }
            if let Some(s) = s_rim_piece {
                push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    s,
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?;
            }
            for (is_waiting, cap_keys) in rim_caps.iter().filter(|(w, _)| !*w) {
                if let Some(c) = mk_rim(usize::from(!*is_waiting), edit::trim_end(cap_keys, trim_limit), &[]) {
                    push_piece(
                        &builder,
                        glyph,
                        path,
                        row.display,
                        row.time_origin,
                        c,
                        clips,
                        &mut layer_cache,
                        row.root_index,
                        out,
                    )?;
                }
            }
        } else {
            match (w_rim_piece, s_rim_piece) {
                (Some(w), Some(s)) => push_pair(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    w,
                    s,
                    true,
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?,
                (Some(p), None) | (None, Some(p)) => push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    p,
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?,
                (None, None) => {}
            }
        }

        // 6. Emit face layer(s).
        let mk_face = |idx: usize, keys: Vec<[f64; 5]>, tints: &[Rc<material::Clip>]| -> Piece {
            let mut b = if idx == 0 {
                glyph.base_paint.clone()
            } else {
                glyph.after_paint.clone()
            };
            if hl_plan.layers[idx].rim_border.is_some() {
                b.shadow = [0., 0.];
            }
            let sweep = (idx == 1 && glyph.feather > 0.).then(|| Sweep {
                edge: None,
                width: glyph.feather,
                before_color: rgba(glyph.base_paint.fill, glyph.base_paint.face_opacity),
                before_outline_color: rgba(glyph.base_paint.outline, glyph.base_paint.face_opacity),
                before_gradient: glyph.before_material.clone(),
                front_color: row.front_color,
            });
            Piece {
                layer: base_layer,
                brush: b,
                filled: true,
                scale_border: scale_border && !glyph.is_whitespace,
                solid_backing: false,
                clip_records: Some(keys),
                clip_bounds: None,
                slope: slope_proj,
                gradient: if idx == 0 {
                    glyph.before_material.clone()
                } else {
                    glyph.after_material.clone()
                },
                sweep,
                materials: tints.to_vec(),
            }
        };
        let w_face = mk_face(0, waiting_face_keys, &face_tints);
        let s_face = mk_face(1, sung_face_keys, &face_tints);
        if face_caps.is_empty() {
            push_pair(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                w_face,
                s_face,
                true,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
        } else {
            push_piece(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                w_face,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
            for (_, cap_keys) in face_caps.iter().filter(|(w, _)| *w) {
                push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    mk_face(0, edit::trim_end(cap_keys, trim_limit), &[]),
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?;
            }
            push_piece(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                s_face,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
            for (_, cap_keys) in face_caps.iter().filter(|(w, _)| !*w) {
                push_piece(
                    &builder,
                    glyph,
                    path,
                    row.display,
                    row.time_origin,
                    mk_face(1, edit::trim_end(cap_keys, trim_limit), &[]),
                    clips,
                    &mut layer_cache,
                    row.root_index,
                    out,
                )?;
            }
        }

        // 7. Emit any extra scanline overlay / strip pieces for this glyph.
        for extra in extra_pieces {
            push_piece(
                &builder,
                glyph,
                path,
                row.display,
                row.time_origin,
                extra,
                clips,
                &mut layer_cache,
                row.root_index,
                out,
            )?;
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn emit_ornament_copies(
    builder: &LayerBuilder,
    glyph: &PlannedGlyph,
    path: &Rc<Vec<Contour>>,
    row: &PlannedRow,
    ornament_passes: &[crate::transitions::ornament::Phase],
    body_index: usize,
    body_count: usize,
    layer: i64,
    scene_window: [f64; 2],
    out: &mut Vec<(Draw, (i64, u32))>,
) -> Result<(), Error> {
    let mut stroke_cache: Option<Option<(Plane, Rc<[f32]>)>> = None;
    for phase in ornament_passes {
        let [birth, travel] =
            phase
                .kind
                .clock(row.display, phase.entering, phase.total, row.stagger, body_index, body_count);
        let life = [
            birth.max(row.display[0]),
            (birth + travel).min(row.display[1]),
        ];
        if life[1] <= life[0] || life[1] <= scene_window[0] || life[0] >= scene_window[1] {
            continue;
        }
        let max_width = phase.copies.iter().map(|v| v[0]).fold(0., f64::max);
        for &[weight, opacity] in &phase.copies {
            let (effect_name, param, is_stretch) = match phase.kind {
                OrnamentKind::Glow => ("glow_echo", glyph.em_size * 0.12 * weight, false),
                OrnamentKind::Stretch => ("stretch_halo", glyph.em_size * weight / 2., true),
            };
            let eff_opacity = if is_stretch {
                glyph.base_paint.opacity * opacity
            } else {
                opacity
            };
            let outline_rgb = if is_stretch {
                row.shine
            } else {
                glyph.base_paint.outline
            };
            let motion_json = serde_json::json!({
                "type": "glyph",
                "effect": effect_name,
                "parameters": [glyph.center[0], glyph.center[1], f64::from(phase.entering), param],
                "channels": if is_stretch {
                    vec!["position", "scale", "opacity", "border"]
                } else {
                    vec!["position", "scale", "opacity"]
                },
            });
            let program: layers::Animation =
                serde_json::from_value(motion_json).map_err(|e| Error::Message(e.to_string()))?;
            let base = layers::Pose {
                position: glyph.position,
                scale: glyph.scale,
                skew: glyph.skew,
                rotation: glyph.rotation,
                opacity: eff_opacity,
                border: 0.,
                fill: rgb_floats(row.shine),
                outline: rgb_floats(outline_rgb),
            };
            let timeline = authored::Timeline {
                origin: birth,
                clips: vec![authored::Clip::by_ref(
                    0, 0., travel, false, true, None, 1., 0.,
                )],
            };
            let gl = layers::Layer::from_timeline(base, timeline, &[program])?;
            let (paint, planes) = if is_stretch {
                let color = rgba(row.shine, glyph.base_paint.face_opacity);
                let stroke = match &stroke_cache {
                    Some(cached) => cached.as_ref(),
                    None => {
                        stroke_cache = Some(make_stroke(path, 0.75 * glyph.em_size * max_width, color)?);
                        stroke_cache.as_ref().unwrap().as_ref()
                    }
                };
                let Some((plane, grid)) = stroke else {
                    break;
                };
                (
                    Some(ShaderPaint {
                        program: MotionProgram {
                            source: include_str!(
                                "../../../../kara_templater/lyrics/contour_stroke.glsl"
                            )
                            .into(),
                            functions: String::new(),
                        },
                        parameters: grid.clone(),
                        border: 0.,
                    }),
                    vec![*plane],
                )
            } else {
                (None, Vec::new())
            };
            let appearance = Appearance {
                side: None,
                face_opacity: (glyph.base_paint.face_opacity != 1.)
                    .then_some(glyph.base_paint.face_opacity),
                filled: !is_stretch,
                solid_backing: false,
                color: rgba(row.shine, glyph.base_paint.face_opacity),
                border: 0.,
                scale_border: is_stretch,
                outline_color: rgba(outline_rgb, glyph.base_paint.face_opacity),
                blur: 0.,
                shadow: [0., 0.],
                shadow_color: shadow_byte(glyph.base_paint.shadow_opacity),
            };
            let draw = builder.build_draw(
                glyph,
                path,
                life,
                birth,
                appearance,
                eff_opacity,
                row.shine,
                outline_rgb,
                0.,
                Some(&gl),
                true,
                None,
                None,
                None,
                Vec::new(),
                paint,
                planes,
            );
            out.push((draw, (layer, row.root_index)));
        }
    }
    Ok(())
}

pub(super) fn read(bytes: &[u8]) -> Result<(Scene, Cow<'static, [u8]>, Vec<(i64, u32)>), Error> {
    let payload = bytes
        .strip_prefix(MAGIC)
        .ok_or("invalid planned row fragment header")?;
    let mut input = Reader(payload);
    let header_len = input.u32()? as usize;
    let bundle: PlannedBundle = serde_json::from_slice(input.take(header_len)?)
        .map_err(|e| Error::Message(e.to_string()))?;
    let mut paths = Vec::with_capacity(bundle.path_lengths.len());
    for size in bundle.path_lengths {
        let contours = if size == 0 {
            Vec::new()
        } else {
            crate::path::read_path(input.take(size)?)?
        };
        paths.push(Rc::new(contours));
    }
    if !input.0.is_empty() {
        return Err("trailing planned row bytes".into());
    }
    let mut tagged = Vec::new();
    let mut used_glow_mix = false;
    let mut used_scanline = false;
    let scene_window = [bundle.start, bundle.end];
    for row in &bundle.rows {
        lower_row(
            row,
            &paths,
            &bundle.animations,
            scene_window,
            bundle.glow_mix_program.as_deref(),
            bundle.scanline_program.as_deref(),
            &mut used_glow_mix,
            &mut used_scanline,
            &mut tagged,
        )?;
    }
    // Stable sort preserves intra-row author DFS order for identical (layer, root_index).
    tagged.sort_by_key(|(_, key)| *key);
    let mut draws = Vec::with_capacity(tagged.len());
    let mut keys = Vec::with_capacity(tagged.len());
    for (draw, key) in tagged {
        draws.push(draw);
        keys.push(key);
    }
    let mut materials = BTreeMap::new();
    if used_glow_mix {
        let name = bundle
            .glow_mix_program
            .unwrap_or_else(|| material::GLOW_MIX.to_owned());
        materials.insert(name, material::Definition::glow_mix());
    }
    if used_scanline {
        let name = bundle
            .scanline_program
            .unwrap_or_else(|| material::SCANLINE.to_owned());
        materials.insert(name, material::Definition::scanline());
    }
    let scene = Scene {
        width: bundle.width,
        height: bundle.height,
        start: bundle.start,
        end: bundle.end,
        source_fps: bundle.source_fps,
        max_bytes: bundle.max_bytes,
        overlay: bundle.overlay,
        reconcile_tracks: false,
        definitions: Default::default(),
        materials,
        motions: Default::default(),
        motion_layers: Vec::new(),
        packed_paths: Vec::new(),
        packed_clip_keys: Vec::new(),
        packed_shape_draw_bytes: 0,
        packed_paint_key_bytes: 0,
        packed_motion_layer_bytes: 0,
        packed_vector_shape_bytes: 0,
        paint_keys: Vec::new(),
        paths: Default::default(),
        draws,
    };
    Ok((scene, Cow::Borrowed(&[]), keys))
}
