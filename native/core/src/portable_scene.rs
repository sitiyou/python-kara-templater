//! Compile declarative local coverage planes and continuous motions to a standalone Hook.
mod band;
mod composition;
mod fonts;
mod groups;
pub(crate) mod layers;
mod particle;
pub(crate) mod phase;
mod prepared;
mod raster_cache;
mod shape_draws;
mod shapes;
mod vector_shapes;
mod variable_blur;
mod path_morph;
mod stipple;
mod stipple_vignette;
use shapes::{Coverage, Shape};
mod track;
mod writing;
use super::{
    atlas::Atlas,
    draws, hook_index, motion_shader, records::Table, shader,
};
use super::{font::Font, material, path::ParticleShape};
use serde::{de, Deserialize, Deserializer};
use std::{
    borrow::Cow,
    collections::{BTreeMap, HashMap},
    fmt::Write as _,
    rc::Rc,
    slice,
    sync::{Mutex, OnceLock},
};

type Result<T> = std::result::Result<T, &'static str>;

fn one() -> f64 {
    1.
}
fn white() -> u32 {
    0xffffff00
}
fn identity() -> [f64; 6] {
    [1., 0., 0., 1., 0., 0.]
}

fn scene_schema_version<'de, D: Deserializer<'de>>(input: D) -> std::result::Result<(), D::Error> {
    let version = u32::deserialize(input)?;
    if version == 1 {
        Ok(())
    } else {
        Err(de::Error::custom(format_args!(
            "unsupported scene schemaVersion {version}; expected 1"
        )))
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Scene<T = Draw> {
    #[serde(rename = "schemaVersion", deserialize_with = "scene_schema_version")]
    _schema_version: (),
    width: u32,
    height: u32,
    #[serde(default)]
    start: f64,
    #[serde(default)]
    end: Option<f64>,
    #[serde(default)]
    source_fps: f64,
    max_bytes: Option<usize>,
    #[serde(default)]
    overlay: bool,
    #[serde(default)]
    lyric_sources: Vec<crate::row_layout::source::Source>,
    #[serde(default)]
    definitions: Definitions,
    #[serde(default)]
    materials: BTreeMap<String, material::Definition>,
    #[serde(default)]
    paths: BTreeMap<String, Vec<crate::path::Contour>>,
    #[serde(default)]
    packed_paths: Vec<(String, usize)>,
    #[serde(default)]
    packed_clip_keys: Vec<(usize, usize)>,
    #[serde(default)]
    packed_shape_draw_bytes: usize,
    #[serde(default)]
    paint_keys: Vec<[f64; 2]>,
    #[serde(default)]
    packed_paint_key_bytes: usize,
    #[serde(default)]
    packed_motion_layer_bytes: usize,
    #[serde(default)]
    packed_vector_shape_bytes: usize,
    #[serde(default)]
    motion_layers: Vec<layers::Definition>,
    #[serde(default)]
    motions: BTreeMap<String, MotionProgram>,
    draws: Vec<T>,
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Definitions {
    #[serde(default)]
    animations: Vec<layers::Animation>,
    #[serde(default)]
    layer_stacks: Vec<Vec<usize>>,
    #[serde(default)]
    band_palettes: Vec<Rc<[band::Strip]>>,
    #[serde(default)]
    shapes: Vec<Rc<Shape>>,
    #[serde(default)]
    clips: Vec<Rc<crate::clips::Clip>>,
    #[serde(default)]
    material_clips: Vec<Rc<material::Clip>>,
}

#[derive(Clone, Deserialize)]
struct Draw {
    // Group and track entries have a single key, regardless of JSON field order.
    #[serde(
        default,
        rename = "group",
        alias = "track",
        alias = "particle",
        alias = "starBurst",
        alias = "pathTransform",
        alias = "stippleVignette",
        alias = "lyricTransform",
        deserialize_with = "composition::reject_mixed"
    )]
    _nested: (),
    #[serde(skip)]
    animated_border: bool,
    #[serde(skip)]
    lyric_cell: Option<(usize, usize, bool)>,
    #[serde(skip)]
    wipe_waiting: bool,
    #[serde(skip)]
    fragment_clip: Option<super::clips::FragmentClip>,
    #[serde(skip)]
    ancestry: groups::Ancestry,
    #[serde(rename = "layerRefs")]
    layer_refs: Option<Vec<usize>>,
    #[serde(rename = "layerStack")]
    layer_stack: Option<Vec<usize>>,
    #[serde(rename = "clipRef")]
    clip_ref: Option<usize>,
    #[serde(rename = "shapeRef")]
    shape_ref: Option<usize>,
    #[serde(rename = "materialRefs")]
    material_refs: Option<Vec<usize>>,
    #[serde(rename = "clockStart")]
    clock_start: Option<f64>,
    band: Option<band::Band>,
    sweep: Option<Sweep>,
    paint: Option<ShaderPaint>,
    first: f64,
    stop: f64,
    #[serde(default = "identity")]
    transform: [f64; 6],
    #[serde(default = "one")]
    opacity: f64,
    motion: Option<Motion>,
    clip: Option<Rc<super::clips::Clip>>,
    gradient: Option<super::gradient::Gradient>,
    #[serde(default)]
    materials: Vec<Rc<material::Clip>>,
    #[serde(rename = "text", alias = "path")]
    shape: Option<Rc<Shape>>,
    #[serde(default)]
    planes: Vec<Plane>,
}

#[derive(Clone, PartialEq, Deserialize)]
struct GlslProgram {
    source: String,
    #[serde(default)]
    functions: Cow<'static, str>,
}

#[derive(Clone, Deserialize)]
struct ShaderPaint {
    #[serde(flatten)]
    program: GlslProgram,
    #[serde(default)]
    parameters: std::rc::Rc<[f32]>,
    #[serde(skip)]
    mask: Option<ParticleShape>,
    #[serde(default)]
    border: f32,
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Sweep {
    edge: Option<u32>,
    width: f64,
    before_color: u32,
    before_outline_color: u32,
    before_gradient: Option<super::gradient::Gradient>,
    front_color: Option<u32>,
    #[serde(skip, default = "one")]
    before_opacity: f64,
    #[serde(skip, default = "one")]
    after_opacity: f64,
}
impl Sweep {
    fn write(&self, kind: u32, out: &mut Vec<u8>) -> bool {
        out.extend(1u32.to_le_bytes());
        out.extend(
            (if kind == 0 {
                self.before_color
            } else {
                self.before_outline_color
            })
            .to_le_bytes(),
        );
        out.extend(self.width.to_le_bytes());
        out.extend((self.before_opacity as f32).to_le_bytes());
        out.extend((self.after_opacity as f32).to_le_bytes());
        out.extend(u32::from(self.front_color.is_some()).to_le_bytes());
        if let Some(color) = self.front_color {
            out.extend(color.to_le_bytes());
        }
        if let Some(g) = &self.before_gradient {
            g.write(kind, out)
        } else {
            out.extend([0; 8]);
            false
        }
    }
}
fn yes() -> bool {
    true
}
fn percent() -> f64 {
    100.
}
fn bottom_center() -> u32 {
    2
}

#[derive(Deserialize, Clone, Copy)]
struct Plane {
    x: f64,
    y: f64,
    width: u32,
    height: u32,
    #[serde(default)]
    offset: usize,
    #[serde(default)]
    length: usize,
    #[serde(default)]
    solid: bool,
    #[serde(default = "white")]
    color: u32,
    #[serde(default)]
    kind: u32,
}

use crate::timeline::Rate;

#[derive(Clone, Deserialize, serde::Serialize)]
#[serde(untagged)]
enum Curve {
    Named(Rate),
    Knots(Vec<[f64; 2]>),
}
impl Default for Curve {
    fn default() -> Self {
        Self::Named(Rate::Linear)
    }
}

impl Curve {
    fn write(&self, out: &mut Vec<u8>) -> Result<()> {
        match self {
            Curve::Named(rate) => {
                out.extend(rate.shader_code().to_le_bytes());
            }
            Curve::Knots(knots) => {
                if knots.first() != Some(&[0., 0.])
                    || knots.last() != Some(&[1., 1.])
                    || knots
                        .windows(2)
                        .any(|k| k[0][0] >= k[1][0] || k[0][1] > k[1][1])
                {
                    return Err("invalid piecewise motion curve");
                }
                out.extend(7u32.to_le_bytes());
                out.extend((knots.len() as u32).to_le_bytes());
                for &v in knots.iter().flatten() {
                    out.extend((v as f32).to_le_bytes());
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Deserialize)]
#[serde(
    tag = "type",
    rename_all = "camelCase",
    rename_all_fields = "camelCase"
)]
enum Motion {
    #[serde(rename = "layers")]
    DeclaredLayers { layers: Vec<layers::Definition> },
    #[serde(skip)]
    Layers { layers: Vec<Rc<layers::Layer>> },
    Tween {
        start: Option<f64>,
        duration: Option<f64>,
        transform: Option<[f64; 6]>,
        opacity: Option<f64>,
        #[serde(default)]
        curve: Curve,
        #[serde(default)]
        peak: f64,
        #[serde(default)]
        fast_reveal: bool,
    },
    Glyph {
        start: Option<f64>,
        duration: Option<f64>,
        effect: String,
        #[serde(default)]
        parameters: Vec<f64>,
    },
}

fn clock(
    out: &mut Vec<u8>,
    kind: u32,
    start: Option<f64>,
    duration: Option<f64>,
    draw: &Draw,
) -> Result<()> {
    let duration = duration.unwrap_or(draw.stop - draw.first);
    if duration <= 0. {
        return Err("motion duration must be positive");
    }
    out.extend(kind.to_le_bytes());
    out.extend(start.unwrap_or(draw.first).to_le_bytes());
    out.extend(duration.to_le_bytes());
    Ok(())
}

fn default_motion_entry() -> String {
    "offset".into()
}

#[derive(PartialEq, Deserialize)]
#[serde(untagged)]
enum MotionProgram {
    Glsl {
        source: String,
        #[serde(default)]
        functions: String,
    },
    Wgsl {
        wgsl: String,
        #[serde(default = "default_motion_entry")]
        entry: String,
        #[serde(default)]
        arity: usize,
    },
}

fn compile_wgsl_motion(wgsl: &str, entry: &str, arity: usize) -> std::result::Result<(String, String), String> {
    let mut chars = entry.bytes();
    if !chars
        .next()
        .is_some_and(|b| b == b'_' || b.is_ascii_alphabetic())
        || !chars.all(|b| b == b'_' || b.is_ascii_alphanumeric())
    {
        return Err("motion entry point requires an ASCII identifier".into());
    }
    let key = (wgsl.to_owned(), entry.to_owned(), arity);
    #[allow(clippy::type_complexity)]
    static CACHE: OnceLock<Mutex<HashMap<(String, String, usize), (String, String)>>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    if let Some(hit) = cache.lock().unwrap().get(&key) {
        return Ok(hit.clone());
    }
    let ir = kara_wgsl::translate(wgsl, "--offset-ir", entry)?;
    let expected_header = format!("args {}", arity + 1);
    if ir.lines().next() != Some(expected_header.as_str()) {
        return Err(format!(
            "{entry} needs progress followed by {arity} scalar parameter(s)"
        ));
    }
    let (mut sig, mut args, mut dummy, mut call_args) =
        (String::new(), String::new(), String::new(), String::new());
    for i in 0..arity {
        write!(&mut sig, ", a{i}: f32").unwrap();
        write!(&mut args, ", a{i}").unwrap();
        dummy.push_str(", 0.0");
        write!(&mut call_args, ",item(data+{i})").unwrap();
    }
    let module = format!(
        "{wgsl}\nfn kara_compile_offset(p: f32{sig}) -> vec2<f32> {{\n    return {entry}(p{args});\n}}\n@fragment fn kara_compile_fragment() -> @location(0) vec4<f32> {{\n    return vec4<f32>(kara_compile_offset(0.0{dummy}), 0.0, 1.0);\n}}\n"
    );
    use sha2::{Digest, Sha256};
    let hash = Sha256::digest(module.as_bytes());
    let mut ns = String::from("kara_effect_");
    for byte in &hash[..12] {
        write!(&mut ns, "{byte:02x}").unwrap();
    }
    let functions = kara_wgsl::translate(&module, &ns, "kara_compile_offset")?;
    let body = format!("pos += {ns}_kara_compile_offset(p{call_args});");
    let mut guard = cache.lock().unwrap();
    if guard.len() >= 128 {
        guard.clear();
    }
    guard.insert(key, (functions.clone(), body.clone()));
    Ok((functions, body))
}

fn eval_wgsl_motion_bounds(
    ir: &str,
    parameters: &[f64],
) -> std::result::Result<[[f64; 2]; 2], String> {
    let mut lines = ir.lines();
    let expected = format!("args {}", parameters.len() + 1);
    if lines.next() != Some(expected.as_str()) {
        return Err("WGSL motion argument count mismatch".into());
    }
    let ops: Vec<&str> = lines.collect();
    let eval = |p: f32| -> std::result::Result<[f64; 2], String> {
        let mut regs: Vec<f32> = Vec::with_capacity(ops.len());
        let mut inputs: Vec<f32> = Vec::with_capacity(parameters.len() + 1);
        inputs.push(p);
        inputs.extend(parameters.iter().map(|&v| v as f32));
        for line in &ops {
            let mut parts = line.split_whitespace();
            let op = parts.next().ok_or("empty offset IR instruction")?;
            let idx = |s: Option<&str>| -> std::result::Result<usize, String> {
                s.ok_or("missing offset IR operand")?
                    .parse::<usize>()
                    .map_err(|_| "invalid offset IR operand".into())
            };
            if op == "return" {
                let x = regs[idx(parts.next())?];
                let y = regs[idx(parts.next())?];
                if !x.is_finite() || !y.is_finite() {
                    return Err("WGSL motion produced non-finite offset".into());
                }
                return Ok([f64::from(x), f64::from(y)]);
            }
            let val = match op {
                "literal" => parts
                    .next()
                    .ok_or("missing literal")?
                    .parse::<f32>()
                    .map_err(|_| "invalid literal")?,
                "arg" => inputs[idx(parts.next())?],
                "neg" => -regs[idx(parts.next())?],
                "sin" => regs[idx(parts.next())?].sin(),
                "cos" => regs[idx(parts.next())?].cos(),
                "floor" => regs[idx(parts.next())?].floor(),
                "ceil" => regs[idx(parts.next())?].ceil(),
                "abs" => regs[idx(parts.next())?].abs(),
                "sqrt" => regs[idx(parts.next())?].sqrt(),
                "add" => regs[idx(parts.next())?] + regs[idx(parts.next())?],
                "sub" => regs[idx(parts.next())?] - regs[idx(parts.next())?],
                "mul" => regs[idx(parts.next())?] * regs[idx(parts.next())?],
                "div" => regs[idx(parts.next())?] / regs[idx(parts.next())?],
                "min" => regs[idx(parts.next())?].min(regs[idx(parts.next())?]),
                "max" => regs[idx(parts.next())?].max(regs[idx(parts.next())?]),
                "pow" => regs[idx(parts.next())?].powf(regs[idx(parts.next())?]),
                "clamp" => {
                    let a = regs[idx(parts.next())?];
                    let lo = regs[idx(parts.next())?];
                    let hi = regs[idx(parts.next())?];
                    a.clamp(lo, hi)
                }
                _ => return Err(format!("unsupported offset IR op: {op}")),
            };
            regs.push(val);
        }
        Err("missing return in WGSL motion IR".into())
    };
    let mut bounds = [[f64::INFINITY, f64::NEG_INFINITY], [f64::INFINITY, f64::NEG_INFINITY]];
    const SAMPLES: usize = 32;
    for i in 0..=SAMPLES {
        let [x, y] = eval(i as f32 / SAMPLES as f32)?;
        bounds[0][0] = bounds[0][0].min(x);
        bounds[0][1] = bounds[0][1].max(x);
        bounds[1][0] = bounds[1][0].min(y);
        bounds[1][1] = bounds[1][1].max(y);
    }
    Ok(bounds)
}

struct OffsetBounds {
    ir: String,
    by_parameters: HashMap<Vec<u32>, [[f64; 2]; 2]>,
}

struct Programs<'a> {
    modules: &'a BTreeMap<String, MotionProgram>,
    functions: Vec<Cow<'static, str>>,
    cases: Vec<String>,
    ids: HashMap<(String, u32), u32>,
    offsets: HashMap<String, OffsetBounds>,
}

fn glyph_args(effect: &str) -> Result<usize> {
    crate::affine::glyph::arity(effect).ok_or("unknown glyph motion")
}

impl Programs<'_> {
    fn add_functions(&mut self, functions: Cow<'static, str>) {
        if !functions.is_empty() && !self.functions.iter().any(|linked| {
            std::ptr::eq::<str>(linked.as_ref(), functions.as_ref()) || *linked == functions
        }) {
            self.functions.push(functions);
        }
    }

    fn id(&mut self, name: &str, options: u32) -> std::result::Result<u32, Error> {
        let key = (name.to_owned(), options);
        if let Some(&id) = self.ids.get(&key) {
            return Ok(id);
        }
        let id = self.cases.len() as u32;
        let body = if let Some(module) = self.modules.get(name) {
            if options != 0 {
                return Err("invalid custom motion program".into());
            }
            match module {
                MotionProgram::Glsl { source, functions } => {
                    if source.trim().is_empty()
                        || source.contains("//!")
                        || functions.contains("//!")
                    {
                        return Err("invalid custom motion program".into());
                    }
                    self.add_functions(functions.clone().into());
                    source.clone()
                }
                MotionProgram::Wgsl { wgsl, entry, arity } => {
                    let (functions, body) =
                        compile_wgsl_motion(wgsl, entry, *arity).map_err(Error::Message)?;
                    self.add_functions(functions.into());
                    body
                }
            }
        } else {
            motion_shader::program(name, options).ok_or("unknown motion or program options")?
        };
        self.cases.push(format!("case {id}: {{ {body} }} break;"));
        self.ids.insert(key, id);
        Ok(id)
    }
}

fn glyph_envelope(
    effect: &str,
    parameters: &[f64],
    base: [f64; 8],
    outer: [f64; 6],
    inner: [f64; 6],
    programs: &mut Programs<'_>,
) -> std::result::Result<Vec<u8>, Error> {
    if let Some(module) = programs.modules.get(effect) {
        return match module {
            MotionProgram::Glsl { .. } => Ok(Vec::new()),
            MotionProgram::Wgsl { wgsl, entry, arity } => {
                if parameters.len() != *arity {
                    return Err("invalid glyph motion parameters".into());
                }
                let offsets = match programs.offsets.entry(effect.to_owned()) {
                    std::collections::hash_map::Entry::Occupied(entry) => entry.into_mut(),
                    std::collections::hash_map::Entry::Vacant(slot) => slot.insert(OffsetBounds {
                        ir: kara_wgsl::translate(wgsl, "--offset-ir", entry).map_err(Error::Message)?,
                        by_parameters: HashMap::new(),
                    }),
                };
                let key: Vec<_> = parameters.iter().map(|&v| (v as f32).to_bits()).collect();
                let bounds = match offsets.by_parameters.entry(key) {
                    std::collections::hash_map::Entry::Occupied(entry) => *entry.get(),
                    std::collections::hash_map::Entry::Vacant(slot) => *slot.insert(
                        eval_wgsl_motion_bounds(&offsets.ir, parameters).map_err(Error::Message)?,
                    ),
                };
                Ok(crate::coverage::particle(
                    outer,
                    crate::affine::State::from(base).matrix().values(),
                    inner,
                    bounds,
                    1., // An offset translates the full-size glyph mask.
                ))
            }
        };
    }
    if parameters.len() != glyph_args(effect)? {
        return Err("invalid glyph motion parameters".into());
    }
    if let Some((bounds, peak)) = crate::particles::bounds(effect, parameters) {
        return Ok(crate::coverage::particle(
            outer,
            crate::affine::State::from(base).matrix().values(),
            inner,
            bounds,
            peak,
        ));
    }
    let p = parameters;
    if matches!(effect, "scatter_out" | "converge_out" | "utopia_out") {
        use crate::{affine::{Pose, State}, coverage::KeyframeBounds};
        let basis = State::from(base).matrix();
        let scale = basis.a.hypot(basis.b).hypot(basis.c.hypot(basis.d));
        let pivot = [p[0], p[1]];
        let [cx, cy] = if effect == "utopia_out" && p[4] <= 0. {
            [p[5], p[6]]
        } else {
            pivot
        };
        // The shader keeps the pivot stationary apart from the exit offset.
        // A child rotation around a different center adds a bounded pivot excursion.
        let excursion = scale * (cx - pivot[0]).hypot(cy - pivot[1]);
        let (x, y) = basis.point(pivot[0], pivot[1]);
        let (dx, dy) = match effect {
            "utopia_out" => (-2. * p[3], p[3]),
            "scatter_out" => (p[3], p[4]),
            _ => (p[3], 0.),
        };
        let centers = [
            x + dx.min(0.) - excursion,
            y + dy.min(0.) - excursion,
            x + dx.max(0.) + excursion,
            y + dy.max(0.) + excursion,
        ];
        let offset = Pose::from([1., 0., 0., 1., -cx, -cy]);
        let mut parent = 1u32.to_le_bytes().repeat(2);
        for value in outer.into_iter().chain([0.]) {
            parent.extend(value.to_le_bytes());
        }
        return Ok(crate::coverage::keyframes(&parent, &[
            KeyframeBounds::Fixed(offset.compose(Pose::from(inner))),
            KeyframeBounds::Moving { centers, scale },
        ]));
    }
    let (op, args) = match effect {
        "ScalePulse" if p[2] > 0. && (0. ..1.).contains(&p[3]) && p[3] != 0. => {
            (3, vec![p[0], p[1], p[2]])
        }
        "utopia_in" => (4, vec![p[0], p[1], 1.3]),
        "stretch" | "stretch_halo" => (0, vec![p[0], p[1], 3.2, 0.]),
        "glow" => (0, vec![p[0], p[1], 1.6, 0.]),
        "glow_echo" => (
            0,
            vec![
                p[0],
                p[1],
                1.6,
                0.,
                p[3] * if p[2] != 0. { 1.6 } else { 1.9 * 1.6 },
            ],
        ),
        "spin_flip" => (1, p.to_vec()),
        "char_drip" => (5, p.to_vec()),
        "tilt_pop" => (2, vec![p[2], p[3], p[0], p[1]]),
        _ => return Ok(Vec::new()),
    };
    let mut state = base.to_vec();
    state.extend(identity());
    state.extend(outer);
    state.extend(inner);
    state.extend(args);
    Ok(super::affine::envelope_bytes(op | 256, &state).ok_or("invalid glyph motion envelope")?)
}
impl Motion {
    fn envelope(
        &self,
        draw: &Draw,
        time: f64,
        programs: &mut Programs<'_>,
    ) -> std::result::Result<Vec<u8>, Error> {
        match self {
            Self::Glyph {
                effect, parameters, ..
            } => glyph_envelope(
                effect,
                parameters,
                [0., 0., 1., 1., 0., 0., 0., draw.opacity],
                draw.transform,
                identity(),
                programs,
            ),
            Self::Layers { layers } => layers::envelope(layers, draw, time, programs),
            _ => Ok(Vec::new()),
        }
    }
    fn encode(&self, draw: &Draw, time: f64, programs: &mut Programs) -> std::result::Result<Vec<u8>, Error> {
        let mut out = Vec::new();
        match self {
            Self::DeclaredLayers { .. } => return Err("unresolved motion layer definitions".into()),
            Self::Layers { layers } => return layers::encode(layers, draw, time, programs),
            Self::Tween {
                start,
                duration,
                transform,
                opacity,
                curve,
                peak,
                fast_reveal,
            } => {
                clock(&mut out, 1, *start, *duration, draw)?;
                let opacity = opacity.unwrap_or(draw.opacity);
                if !(0. ..1.).contains(peak) || !(0. ..=1.).contains(&opacity) {
                    return Err("invalid tween peak or opacity".into());
                }
                out.extend(peak.to_le_bytes());
                out.extend(u32::from(*fast_reveal).to_le_bytes());
                for v in transform.unwrap_or(draw.transform) {
                    out.extend(v.to_le_bytes());
                }
                out.extend(opacity.to_le_bytes());
                curve.write(&mut out)?;
            }
            Self::Glyph {
                start,
                duration,
                effect,
                parameters,
            } => {
                clock(&mut out, 2, *start, *duration, draw)?;
                let expected = match programs.modules.get(effect) {
                    Some(MotionProgram::Wgsl { arity, .. }) => *arity,
                    Some(MotionProgram::Glsl { .. }) => parameters.len(),
                    None => glyph_args(effect)?,
                };
                if parameters.len() != expected || !parameters.iter().all(|v| v.is_finite()) {
                    return Err("invalid glyph motion parameters".into());
                }
                let kind = programs.id(effect, 0)?;
                out.extend(kind.to_le_bytes());
                out.extend(0u32.to_le_bytes());
                out.extend((expected as u32).to_le_bytes());
                for &v in parameters {
                    out.extend((v as f32).to_le_bytes());
                }
                let base = [0., 0., 1., 1., 0., 0., 0., draw.opacity, 1.];
                for v in base
                    .into_iter()
                    .chain(draw.transform)
                    .chain(identity())
                    .chain([1., 0., 0.])
                {
                    out.extend((v as f32).to_le_bytes());
                }
            }
        }
        Ok(out)
    }
}

#[derive(Debug)]
pub(super) enum Error {
    ByteLimit,
    Message(String),
    Io(std::io::Error),
}
impl From<shader::PackageError> for Error {
    fn from(error: shader::PackageError) -> Self {
        match error {
            shader::PackageError::ByteLimit => Self::ByteLimit,
            shader::PackageError::Texture(message) => Self::from(message),
            shader::PackageError::Io(error) => Self::Io(error),
            shader::PackageError::Write => Self::from("failed to encode Hook"),
        }
    }
}

impl From<&str> for Error {
    fn from(message: &str) -> Self {
        Self::Message(message.into())
    }
}

/// Within one compilation all mask offsets refer to the same append-only pixel buffer.
#[derive(Default)]
struct SceneAtlas {
    texture: Atlas,
    blur: variable_blur::Cache,
    locations: HashMap<(usize, usize, u32, u32), [u32; 2]>,
}

impl Plane {
    fn uv(
        &self,
        pixels: &[u8],
        atlas: &mut SceneAtlas,
        draw: usize,
    ) -> std::result::Result<[u32; 2], Error> {
        let context = |message: &dyn std::fmt::Display| {
            Error::Message(format!(
                "{message} at draw #{draw}, coverage layer {} ({}×{} px)",
                self.kind, self.width, self.height
            ))
        };
        if self.solid {
            if self.width == 0 || self.height == 0 || self.length != 0 {
                return Err(context(&"invalid solid coverage dimensions"));
            }
            return Ok([u32::MAX; 2]);
        }
        let location = atlas
            .locations
            .entry((self.offset, self.length, self.width, self.height));
        let slot = match location {
            std::collections::hash_map::Entry::Occupied(e) => return Ok(*e.get()),
            std::collections::hash_map::Entry::Vacant(e) => e,
        };
        let bytes = pixels
            .get(
                self.offset
                    ..self
                        .offset
                        .checked_add(self.length)
                        .ok_or_else(|| context(&"invalid coverage mask length"))?,
            )
            .ok_or_else(|| context(&"invalid coverage mask offset"))?;
        let address = atlas
            .texture
            .add(self.width as usize, self.height as usize, bytes)
            .map_err(|error| context(&error))?;
        Ok(*slot.insert(address))
    }
}
enum Output {
    Hook(Option<std::fs::File>),
    Resources,
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct ExportOptions {
    start: Option<f64>,
    end: Option<f64>,
    source_fps: Option<f64>,
    max_bytes: Option<usize>,
    overlay: Option<bool>,
}

#[derive(Clone, Copy)]
struct DrawFeatures {
    sweeps: bool,
    inherited: bool,
    bands: bool,
    clipped: bool,
    fixed_strokes: bool,
    variants: bool,
    gradients: bool,
    painted: bool,
    extra_paint: bool,
    fragment_clips: bool,
}
impl DrawFeatures {
    fn detect(input: &[Draw]) -> Self {
        let sweeps = input.iter().any(|d| d.sweep.is_some());
        let inherited = input.iter().any(|d| !d.ancestry.clips.is_empty());
        let bands = input.iter().any(|d| d.band.is_some());
        let clipped = bands || input.iter().any(|draw| draw.clip.is_some());
        let fixed_strokes = input.iter().any(Draw::fixed_stroke);
        let variants = input.iter().any(Draw::alternate_masks);
        let gradients = input.iter().any(|draw| draw.gradient.is_some());
        let painted = input.iter().any(|draw| !draw.materials.is_empty());
        let extra_paint = input
            .iter()
            .any(|d| d.paint.is_some() || d.shape.as_ref().is_some_and(|s| s.side.is_some() || s.variable_blur.is_some()));
        Self {
            sweeps,
            inherited,
            bands,
            clipped,
            fixed_strokes,
            variants,
            gradients,
            painted,
            extra_paint,
            fragment_clips: input.iter().any(|d| d.fragment_clip.is_some()),
        }
    }
}

struct DrawIndex {
    lifetimes: crate::scene::intervals::Index,
    features: DrawFeatures,
}

fn compile(
    scene: &Scene,
    pixels: &[u8],
    fonts: &[&Font],
    output: Output,
    options: &ExportOptions,
    index: Option<&DrawIndex>,
) -> std::result::Result<Vec<u8>, Error> {
    let (width, height) = (scene.width, scene.height);
    let start = options.start.unwrap_or(scene.start);
    let end = options.end.or(scene.end).unwrap_or_else(|| {
        let latest = scene
            .draws
            .iter()
            .map(|d| d.stop)
            .fold(start, f64::max);
        if latest > start {
            latest
        } else {
            start + 1.0
        }
    });
    let source_fps = options.source_fps.unwrap_or(scene.source_fps);
    let max_bytes = options.max_bytes.or(scene.max_bytes);
    let overlay = options.overlay.unwrap_or(scene.overlay);
    let input = &scene.draws;
    if width == 0
        || height == 0
        || start < 0.
        || (start as f32) >= end as f32
        || end > 1e7
        || source_fps < 0.
    {
        return Err("invalid canvas or clock".into());
    }
    let cols = width.div_ceil(64);
    let mut materials = material::Library::new(&scene.materials);
    let DrawFeatures {
        sweeps,
        inherited,
        bands,
        clipped,
        fixed_strokes,
        variants,
        gradients,
        painted,
        extra_paint,
        fragment_clips,
    } = index.map_or_else(|| DrawFeatures::detect(input), |p| p.features);
    let mut strokes = Vec::new();
    if scene
        .motions
        .keys()
        .any(|name| motion_shader::program(name, 0).is_some())
    {
        return Err("custom motion name is reserved".into());
    }
    let mut programs = Programs {
        modules: &scene.motions,
        functions: Vec::new(),
        cases: Vec::new(),
        ids: HashMap::new(),
        offsets: HashMap::new(),
    };
    let mut table = Table::new(7);
    let flags = (if painted { 12 } else { 0 })
        | (if clipped { 16 } else { 0 })
        | (if gradients { 32 } else { 0 })
        | (u32::from(fixed_strokes) << 6)
        | (u32::from(variants) << 7)
        | (u32::from(inherited) << 9)
        | (u32::from(sweeps) << 8)
        | (u32::from(extra_paint) << 10)
        | (u32::from(fragment_clips) << 11);
    let mut grid = [0; 12];
    for (chunk, n) in grid
        .chunks_exact_mut(4)
        .zip([cols, height.div_ceil(64), 64])
    {
        chunk.copy_from_slice(&n.to_le_bytes());
    }
    let tile_index = hook_index::TileIndex::new(width, height, start, end)?;
    let mut builder = draws::SpanBuilder::new(flags, grid, tile_index);
    let mut paint_cases = BTreeMap::<(bool, &str), usize>::new();
    let mut features = (u32::from(inherited) << 3)
        | (u32::from(bands) << 6)
        | (u32::from(fragment_clips) << 8)
        | (u32::from(sweeps) << 9);
    let mut atlas = SceneAtlas::default();
    let mut pixels = Cow::Borrowed(pixels);
    let orders = index.and_then(|p| p.lifetimes.window(start, end));
    let all = if orders.is_none() { input.len() } else { 0 };
    let selected = (0..all).chain(orders.iter().flatten().copied());
    #[cfg(not(target_arch = "wasm32"))]
    let mut masks = if orders.as_ref().map_or(all, Vec::len) >= 128 {
        shapes::prefetch(scene, selected.clone().map(|i| &input[i]), fonts, start, end)
    } else {
        shapes::MaskCache::default()
    };
    #[cfg(target_arch = "wasm32")]
    let mut masks = shapes::MaskCache::default();
    let mut prefix = Vec::new();
    let mut descriptor = Vec::new();
    for order in selected {
        let draw = &input[order];
        if draw.first >= draw.stop {
            return Err("invalid draw interval".into());
        }
        if draw.first >= end || draw.stop <= start {
            continue;
        }
        if let Some(g) = &draw.gradient {
            g.validate()?;
        }
        let [ancestor_start, ancestor_stop] = draw.ancestry.visible.unwrap_or([start, end]);
        let origin = draw.clock_start.unwrap_or(draw.first);
        if origin < 0. || origin > draw.stop {
            return Err("invalid draw clock origin".into());
        }
        if let Some(sweep) = &draw.sweep {
            if sweep.width < 0. || draw.clip.is_none() {
                return Err("sweep requires a clip and nonnegative width".into());
            }
            if let Some(g) = &sweep.before_gradient {
                g.validate()?;
            }
        }
        let first = draw.first.max(start).max(ancestor_start);
        let stop = draw.stop.min(end).min(ancestor_stop);
        if first >= stop {
            continue;
        }
        let envelope = draw.band.as_ref().map(|b| b.clip()).transpose()?;
        if envelope.is_some()
            && (draw.clip.is_some()
                || draw.sweep.is_some()
                || draw.paint.is_some()
                || draw.gradient.is_some()
                || draw.shape.as_ref().is_some_and(|s| s.side.is_some()))
        {
            return Err("color bands require independent strip paint and clip".into());
        }
        let rect = draw.clip.as_deref().or(envelope.as_ref());
        let wipe_edge = draw.sweep.as_ref().and_then(|s| s.edge);
        let mut windows = if let Some(clip) = rect {
            clip.validate()?;
            if wipe_edge.is_some() {
                vec![[first, stop]]
            } else {
                clip.windows(origin, first, stop)
            }
        } else {
            vec![[first, stop]]
        };
        if windows.is_empty() {
            continue;
        }
        prefix.clear();
        prefix.extend((order as u32).to_le_bytes());
        if clipped {
            if let Some(band) = &draw.band {
                band.encode(origin, &mut prefix);
            } else if let Some(clip) = &draw.clip {
                if let Some(edge) = wipe_edge {
                    clip.encode_wipe(&mut prefix, origin, edge)?;
                } else {
                    clip.encode(&mut prefix, origin);
                }
            } else {
                prefix.extend(0u32.to_le_bytes());
            }
        }
        if inherited {
            prefix.extend((draw.ancestry.clips.len() as u32).to_le_bytes());
            for clip in &draw.ancestry.clips {
                prefix.extend_from_slice(clip);
            }
        }
        descriptor.clear();
        let face_opacity = draw.shape.as_ref().map_or(1., |s| s.face_alpha());
        if !(0. ..=1.).contains(&face_opacity) {
            return Err("invalid face opacity".into());
        }
        let face_opacity = if draw.translucent_fill() { 0. } else { face_opacity };
        let mode = if draw.alternate_masks() {
            if ((1. - draw.opacity * face_opacity) * 255.).round_ties_even() == 0. {
                1i32
            } else {
                -1
            }
        } else {
            0
        };
        if variants {
            descriptor.extend(mode.to_le_bytes());
        }
        let count_offset = descriptor.len();
        descriptor.extend(0u32.to_le_bytes());
        let mut count = 0u32;
        let rows = rect
            .filter(|_| wipe_edge.is_none())
            .and_then(|clip| clip.rows());
        if draw.shape.is_some() && !draw.planes.is_empty() {
            return Err("a draw accepts one shape or coverage planes".into());
        }
        let coverage = draw
            .shape
            .as_ref()
            .map(|shape| {
                shape.planes(
                    fonts,
                    &scene.paths,
                    &mut pixels,
                    &mut masks,
                    draw.fixed_stroke(),
                    draw.coverage_opacity(),
                )
            })
            .transpose()
            .map_err(Error::Message)?
            .unwrap_or_default();
        let alternate = if mode != 0 {
            draw.shape
                .as_ref()
                .unwrap()
                .planes(
                    fonts,
                    &scene.paths,
                    &mut pixels,
                    &mut masks,
                    draw.fixed_stroke(),
                    if mode > 0 { 0.5 } else { 1. },
                )
                .map_err(Error::Message)?
        } else {
            Coverage::default()
        };
        if let Some(clip) = draw.clip.as_ref().filter(|_| {
            draw.lyric_cell.is_some() && wipe_edge.is_none() && coverage.grid.is_none()
                && !draw.shape.as_ref().is_some_and(|s| s.variable_blur.is_some())
        }) {
            let bounds = coverage.planes.iter()
                .chain(&alternate.planes)
                .filter(|p| p.kind < 4)
                .map(|p| [p.x, p.y, p.x + f64::from(p.width), p.y + f64::from(p.height)])
                .reduce(|a, b| [a[0].min(b[0]), a[1].min(b[1]), a[2].max(b[2]), a[3].max(b[3])]);
            if let Some(bounds) = bounds {
                windows = clip.ink_windows(origin, first, stop, bounds);
                if windows.is_empty() {
                    continue;
                }
            }
        }
        let face = coverage.planes.iter().find(|p| p.kind == 5);
        let mut stroke_id = None;
        let blur = draw.shape.as_ref().and_then(|s| s.variable_blur.as_deref());
        if let Some(blur) = blur {
            blur.validate()?;
            // Lyric contour and peel shaders consume coverage. Standalone
            // custom shaders can replace it and cannot be composed this way.
            if draw.paint.as_ref().is_some_and(|p| draw.lyric_cell.is_none() || p.mask.is_some())
                || draw.band.is_some()
                || draw.shape.as_ref().is_some_and(|s| s.side.is_some())
            {
                return Err("variable blur cannot combine with extrusion, bands or custom coverage".into());
            }
            programs.add_functions(Cow::Borrowed(variable_blur::FUNCTIONS));
        }
        if let Some(p) = &draw.paint {
            if p.program.source.trim().is_empty()
                || p.program.source.contains("//!")
                || p.program.functions.contains("//!")
                || !p.border.is_finite()
                || p.border < 0.
                || !p.parameters.iter().all(|v| v.is_finite())
            {
                return Err("invalid shader paint".into());
            }
            programs.add_functions(p.program.functions.clone());
        }
        let combined = blur.is_some() && draw.paint.is_some();
        let paint_id = (blur.is_some() || draw.paint.is_some()).then(|| {
            let body = draw.paint.as_ref().map_or("", |p| p.program.source.as_str());
            let next = paint_cases.len();
            *paint_cases.entry((blur.is_some(), body)).or_insert(next)
        });
        let primary = draw
            .planes
            .iter()
            .chain(&coverage.planes)
            .map(|p| (0u32, p));
        for (variant, p) in primary
            .chain(alternate.planes.iter().map(|p| (1, p)))
            .filter(|(_, p)| !matches!(p.kind, 4 | 5))
        {
            let fixed = coverage.grid.is_some() && matches!(p.kind, 1 | 2);
            let expanded = blur.map(|b| b.prepare(p, &pixels, &mut atlas, order)).transpose()?;
            let p = expanded.as_ref().map_or(p, |(bounds, _)| bounds);
            let (mut y, mut bottom) = (p.y, p.y + f64::from(p.height));
            if let Some([top, stop]) = rows.filter(|_| !fixed) {
                y = y.max(top);
                bottom = bottom.min(stop);
                if y >= bottom {
                    continue;
                }
            }
            count += 1;
            if variants {
                descriptor.extend(variant.to_le_bytes());
            }
            let uv = p.uv(&pixels, &mut atlas, order)?;
            for v in [p.x, p.y, f64::from(p.width), f64::from(p.height)] {
                descriptor.extend(v.to_le_bytes());
            }
            if clipped {
                for v in [y, bottom - y] {
                    descriptor.extend(v.to_le_bytes());
                }
            }
            for v in [uv[0], uv[1], p.color, p.kind] {
                descriptor.extend(v.to_le_bytes());
            }
            if fixed_strokes {
                let index = if fixed {
                    if let Some(id) = stroke_id {
                        id
                    } else {
                        let f = face.ok_or("missing fixed stroke face")?;
                        let uv = f.uv(&pixels, &mut atlas, order)?;
                        let t = draw.shape.as_ref().unwrap();
                        let id = strokes.len() as u32;
                        strokes.push(draws::FixedStroke {
                            mode: (u32::from(draw.animated_border) << 2) | if t.solid_backing {
                                2
                            } else {
                                u32::from(t.filled)
                            },
                            grid: coverage.grid.clone().unwrap(),
                            face: [
                                f.x,
                                f.y,
                                f64::from(f.width),
                                f64::from(f.height),
                                f64::from(uv[0]),
                                f64::from(uv[1]),
                            ],
                            shadow: t.shadow.map(f64::round_ties_even),
                            radius: t.border,
                            sigma: t.blur * 2. / 256f64.ln().sqrt(),
                        });
                        stroke_id = Some(id);
                        features |= 4;
                        id
                    }
                } else {
                    u32::MAX
                };
                descriptor.extend(index.to_le_bytes());
            }
            if let Some(band) = &draw.band {
                if band.paint(p.kind, face_opacity, &mut descriptor) {
                    features |= 2;
                }
            }
            if gradients {
                if let Some(g) = &draw.gradient {
                    if g.write(p.kind, &mut descriptor) {
                        features |= 2;
                    }
                } else {
                    descriptor.extend([0; 8]);
                }
            }
            if extra_paint {
                let back = draw
                    .shape
                    .as_ref()
                    .and_then(|s| s.side.as_ref()?.back_color)
                    .filter(|_| p.kind == 3);
                descriptor.extend(
                    (u32::from(back.is_some())
                        | (u32::from(paint_id.is_some()) << 1)
                        | (u32::from(combined) << 2))
                        .to_le_bytes(),
                );
                if let Some(ink) = back {
                    let variant = if variant == 0 { &coverage } else { &alternate };
                    let depth = variant
                        .planes
                        .iter()
                        .find(|p| p.kind == 4)
                        .ok_or("missing extrusion depth")?;
                    let uv = depth.uv(&pixels, &mut atlas, order)?;
                    for n in [uv[0], uv[1], ink] {
                        descriptor.extend(n.to_le_bytes());
                    }
                }
            }
            if sweeps {
                if let Some(s) = draw.sweep.as_ref().filter(|s| {
                    p.kind <= 1 || (p.kind == 2 && s.after_opacity != 1.)
                }) {
                    if s.write(p.kind, &mut descriptor) {
                        features |= 2;
                    }
                } else {
                    descriptor.extend(0u32.to_le_bytes());
                }
            }
            if let Some(id) = paint_id {
                descriptor.extend((id as u32).to_le_bytes());
            }
            if let Some((_, params)) = &expanded {
                descriptor.extend((params.len() as u32).to_le_bytes());
                for v in params {
                    descriptor.extend(v.to_le_bytes());
                }
                descriptor.extend((variable_blur::MASK_OFFSETS.len() as u32).to_le_bytes());
                for offset in variable_blur::MASK_OFFSETS {
                    descriptor.extend(offset.to_le_bytes());
                }
            }
            if let Some(paint) = &draw.paint {
                let parameter_count = paint.parameters.len() + 3 * usize::from(paint.mask.is_some());
                descriptor.extend((parameter_count as u32).to_le_bytes());
                for &v in paint.parameters.iter() {
                    descriptor.extend(v.to_le_bytes());
                }
                if let Some(mask) = &paint.mask {
                    let size = ParticleShape::SIZE;
                    let address = atlas.texture.particle(size, &mask.0).map_err(|error| {
                        Error::Message(format!("{error} at draw #{order}, particle shape"))
                    })?;
                    for value in [address[0], address[1], size as u32] {
                        descriptor.extend((value as f32).to_le_bytes());
                    }
                    descriptor.extend(1u32.to_le_bytes());
                    descriptor.extend((paint.parameters.len() as u32).to_le_bytes());
                } else {
                    descriptor.extend(0u32.to_le_bytes());
                }
            }
            if paint_id.is_some() {
                descriptor.extend((origin as f32).to_le_bytes());
                descriptor.extend(draw.paint.as_ref().map_or(0., |p| p.border).to_le_bytes());
            }
            if painted {
                let wipe_side = if draw.wipe_waiting {
                    material::WipeSide::Waiting
                } else if draw.sweep.is_some() && p.kind <= 1 {
                    material::WipeSide::Feathered
                } else {
                    material::WipeSide::Full
                };
                descriptor.extend(
                    materials
                        .calls(
                            &draw.materials,
                            (p.kind, wipe_side),
                            [origin, draw.stop],
                            [start, end],
                            &scene.paint_keys,
                        )
                        .map_err(Error::Message)?,
                );
            }
        }
        descriptor[count_offset..count_offset + 4].copy_from_slice(&count.to_le_bytes());
        let windows = if let Some(Motion::Layers { layers }) = &draw.motion {
            layers::windows(layers, &windows)?
        } else {
            windows
        };
        let note_layers = match &draw.motion {
            Some(Motion::Layers { layers }) if layers::contains_note(layers) => Some(layers),
            _ => None,
        };
        let fold_layers = match &draw.motion {
            Some(Motion::Layers { layers }) if draw.paint.is_none() => Some(layers),
            _ => None,
        };
        let mut header = None;
        let mut planes: Option<draws::PlaneSet> = None;
        for [lo, hi] in windows {
            let folded = fold_layers
                .map(|l| layers::fold::span(l, draw, lo))
                .transpose()?
                .flatten();
            if folded
                .as_ref()
                .is_some_and(|s| s.alpha == 0. && s.motion.is_none())
            {
                continue;
            }
            let tween = note_layers.and_then(|layers| layers::note_tween(layers, draw, lo));
            let span_motion = match &folded {
                Some(span) => span.motion.as_ref(),
                None => tween.as_ref().map(|(_, m)| m).or(draw.motion.as_ref()),
            };
            let motion = if let Some(m) = span_motion {
                features |= 16;
                if let Motion::Layers { layers } = m {
                    features |= 32;
                    features |= u32::from(layers.last().is_some_and(|l| l.writes_colors()));
                }
                m.encode(draw, lo, &mut programs)?
            } else {
                Vec::new()
            };
            let envelope = span_motion
                .map(|m| m.envelope(draw, lo, &mut programs))
                .transpose()?
                .unwrap_or_default();
            let header = match &header {
                Some(value) => value,
                None => {
                    header.insert(builder.header(
                        &mut table,
                        &mut hook_index::Reader(&prefix),
                        draw.fragment_clip,
                    )?)
                }
            };
            let (matrix, opacity) = if let Some(span) = folded {
                (span.matrix, span.alpha)
            } else {
                (
                    tween.map_or(draw.transform, |(basis, _)| basis),
                    draw.opacity,
                )
            };
            let span = draws::Span {
                window: [lo, hi],
                matrix,
                opacity,
                face: face_opacity,
                motion: &motion,
                envelope: &envelope,
            };
            builder.push(
                &mut table,
                header,
                span,
                &mut hook_index::Reader(&descriptor),
                &mut planes,
                &strokes,
            )?;
        }
    }
    features |= u32::from(builder.has_batches) << 7;
    let tiles = builder.into_index();
    drop((atlas.locations, atlas.blur, masks, pixels, strokes));
    let paint_shader = materials.link(&mut table);
    let mask = atlas.texture.finish(&mut table).map_err(|e| Error::Message(e.to_string()))?;
    features |= u32::from(mask.overflow_words != 0) << 11;
    let base = table.end();
    let hook_index::SceneIndex {
        root,
        words,
        advisory,
        shared_commands,
    } = tiles.finish(base)?;
    features |= u32::from(shared_commands) << 10;
    let records = std::mem::take(&mut table.values);
    drop(table);
    let mut data = Vec::with_capacity((base + words.len()) * 4);
    for v in [
        1.,
        start,
        end,
        width as f64,
        height as f64,
        cols as f64,
        root as f64,
    ] {
        data.extend((v as f32).to_le_bytes());
    }
    for bits in records.into_iter().chain(words) {
        data.extend(bits.to_le_bytes());
    }
    let cases = programs.cases.join("\n");
    let functions = programs.functions.join("\n");
    let paints = paint_cases
        .iter()
        .map(|(&(blur, body), id)| {
            let focus = if blur { variable_blur::CASE } else { "" };
            let next = if blur && !body.is_empty() { "data=refAt(paint+5);" } else { "" };
            format!("case {id}: {{ {focus}{next}{body} }} break;")
        })
        .collect::<Vec<_>>()
        .join("\n");
    let source = shader::assemble(
        features,
        [&functions, &paint_shader, &cases, &paints],
        source_fps,
        materials.feathered,
    );
    let Output::Hook(file) = output else {
        let reply = shader::resources::encode_reply(
            &mask,
            &data,
            &source,
            [start, end],
            materials.input_metadata(),
        )?;
        return Ok(advisory_reply(reply, &advisory));
    };
    let mut shader = materials.parameters();
    shader.push_str(&source);
    if overlay {
        let first = root as usize * 4;
        let n = cols as usize * height.div_ceil(64) as usize * 4;
        shader = crate::shader_overlay::assemble(&shader, &data[first..first + n], width, height)
            .map_err(Error::Message)?;
    }
    let reply = shader::package_reply(
        &mask,
        &data,
        shader.as_bytes(),
        max_bytes.unwrap_or(usize::MAX),
        file,
    )?;
    Ok(advisory_reply(reply, &advisory))
}

/// # Safety
/// input is a JSON byte count, UTF-8 scene description and concatenated mask bytes.
/// faces spans count live handles for the duration of this call.
/// Release the status-prefixed result with kara_free_bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_export_draws(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
) -> *mut u8 {
    unsafe { export(ptr, len, size, faces, count, Output::Hook(None)) }
}

/// # Safety
/// Uses the same buffers, font handles and release contract as kara_export_draws.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_scene_resources(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
) -> *mut u8 {
    unsafe { export(ptr, len, size, faces, count, Output::Resources) }
}

/// # Safety
/// Uses kara_export_draws input buffers and an open, writable host file handle.
/// The caller owns the file and publishes it only after the success response.
#[cfg(not(target_arch = "wasm32"))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_export_draws_file(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
    handle: usize,
) -> *mut u8 {
    match unsafe { shader::duplicate_file(handle) } {
        Ok(file) => unsafe { export(ptr, len, size, faces, count, Output::Hook(Some(file))) },
        Err(error) => response(Err(Error::Io(error)), unsafe { &mut *size }),
    }
}

fn finalize_window(scene: &mut Scene) {
    if scene.end.is_none() {
        let latest = scene
            .draws
            .iter()
            .map(|d| d.stop)
            .fold(scene.start, f64::max);
        scene.end = Some(if latest > scene.start {
            latest
        } else {
            scene.start + 1.0
        });
    }
}

struct ParsedScene<'a> {
    source: Scene<composition::Input>,
    shape_draws: &'a [u8],
    pixels: &'a [u8],
}

/// # Safety
/// input spans len UTF-8 scene bytes. size and handle point to writable storage.
/// Release the status-prefixed font bindings with kara_free_bytes and the font
/// handle returned on success with kara_free_portable_fonts.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_portable_fonts(
    input: *const u8,
    len: usize,
    caller_count: usize,
    size: *mut usize,
    handle: *mut *mut fonts::PortableFonts,
) -> *mut u8 {
    unsafe { *handle = std::ptr::null_mut() };
    let input = unsafe { slice::from_raw_parts(input, len) };
    let result = fonts::portable_fonts(input, caller_count).map(|(bindings, faces)| {
        unsafe { *handle = Box::into_raw(Box::new(faces)) };
        bindings
    });
    response(result, unsafe { &mut *size })
}

/// # Safety
/// handle is live, and count points to writable storage. The returned views and
/// their data stay valid until the caller frees the font handle.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_portable_font_views(
    handle: &fonts::PortableFonts,
    count: *mut usize,
) -> *const fonts::PortableFace {
    let views = handle.views();
    unsafe { *count = views.len() };
    views.as_ptr()
}

/// # Safety
/// handle is owned by the caller and no views into it are in use.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_free_portable_fonts(handle: *mut fonts::PortableFonts) {
    drop(unsafe { Box::from_raw(handle) });
}

fn parse_scene(bytes: &[u8]) -> std::result::Result<ParsedScene<'_>, Error> {
    let mut input = hook_index::Reader(bytes);
    let length = input.u32()? as usize;
    let mut source: Scene<composition::Input> =
        serde_json::from_slice(input.take(length)?).map_err(|e| Error::Message(e.to_string()))?;
    for (name, size) in std::mem::take(&mut source.packed_paths) {
        let path = if size == 0 {
            Vec::new()
        } else {
            crate::path::read_path(input.take(size)?)?
        };
        if source.paths.insert(name, path).is_some() {
            return Err("duplicate named path".into());
        }
    }
    for (index, size) in std::mem::take(&mut source.packed_clip_keys) {
        let clip = source
            .definitions
            .clips
            .get_mut(index)
            .and_then(Rc::get_mut)
            .ok_or("invalid packed clip index")?;
        clip.load_keys(input.take(size)?)?;
    }
    let shape_draws = input.take(source.packed_shape_draw_bytes)?;
    if source.packed_paint_key_bytes != 0 {
        if !source.paint_keys.is_empty() || !source.packed_paint_key_bytes.is_multiple_of(16) {
            return Err("expected one table of float64 paint key pairs".into());
        }
        let mut data = hook_index::Reader(input.take(source.packed_paint_key_bytes)?);
        source.paint_keys.reserve(data.0.len() / 16);
        while !data.0.is_empty() {
            source.paint_keys.push([data.time()?, data.time()?]);
        }
    }
    if source.packed_motion_layer_bytes != 0 {
        source.motion_layers = layers::unpack(
            source.motion_layers,
            input.take(source.packed_motion_layer_bytes)?,
        )?;
    }
    if source.packed_vector_shape_bytes != 0 {
        vector_shapes::append(
            input.take(source.packed_vector_shape_bytes)?,
            &mut source.definitions.shapes,
        )?;
    }
    Ok(ParsedScene {
        source,
        shape_draws,
        pixels: input.0,
    })
}

fn with_scene_fonts<T>(
    bytes: &[u8],
    caller_fonts: &[&Font],
    build: impl FnOnce(ParsedScene<'_>, &[&Font]) -> std::result::Result<T, Error>,
) -> std::result::Result<T, Error> {
    let mut parsed = parse_scene(bytes)?;
    let mut pool = fonts::ResolvedPool::new(caller_fonts.len());
    pool.resolve_scene(&mut parsed.source)?;
    let resolved = pool.parse_fonts()?;
    let mut fonts = Vec::with_capacity(caller_fonts.len() + resolved.len());
    fonts.extend_from_slice(caller_fonts);
    fonts.extend(resolved.iter());
    build(parsed, &fonts)
}

unsafe fn export(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
    output: Output,
) -> *mut u8 {
    let caller_fonts = if count == 0 {
        &[][..]
    } else {
        unsafe { slice::from_raw_parts(faces, count) }
    };
    let input = unsafe { slice::from_raw_parts(ptr, len) };
    let result = with_scene_fonts(input, caller_fonts, |parsed, fonts| {
        let mut scene = composition::expand(parsed.source, fonts, parsed.shape_draws)?;
        finalize_window(&mut scene);
        compile(
            &scene,
            parsed.pixels,
            fonts,
            output,
            &ExportOptions::default(),
            None,
        )
    });
    response(result, unsafe { &mut *size })
}

// Status 2 has the same payload as status 0, followed by UTF-8 advisory text and its u32 length.
fn advisory_reply(mut reply: Vec<u8>, advisory: &str) -> Vec<u8> {
    if !advisory.is_empty() {
        reply[0] = 2;
        reply.extend_from_slice(advisory.as_bytes());
        reply.extend_from_slice(&(advisory.len() as u32).to_le_bytes());
    }
    reply
}

fn response(result: std::result::Result<Vec<u8>, Error>, size: &mut usize) -> *mut u8 {
    let data = match result {
        Ok(reply) => reply,
        Err(Error::Message(s)) => [b"\x01".as_slice(), s.as_bytes()].concat(),
        Err(Error::ByteLimit) => b"\x03Hook byte budget exceeded".to_vec(),
        Err(Error::Io(error)) => [
            b"\x04".as_slice(),
            &error.raw_os_error().unwrap_or(-1).to_le_bytes(),
        ]
        .concat(),
    };
    *size = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
