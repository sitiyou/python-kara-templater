//! Create validated WGSL paint functions and link their dispatch cases in the scene shader.
mod lyric;
use super::hook_index::Reader;
use std::{
    collections::HashMap,
    fmt::Write,
    rc::Rc,
    slice, str,
    sync::{Mutex, OnceLock},
};
const CONTEXT: &str = r#"struct KaraPaintContext {
    local: vec2<f32>,
    screen: vec2<f32>,
    coverage: f32,
    time: f32,
    progress: f32,
    component: i32,
}
"#;
const APPLY_SIGNATURE: &str =
    "bool applyMaterials(int list,vec2 local,vec2 screen,float coverage,float time,int component,";
const APPLY: &str = r#"
                    inout vec3 ink,inout float alpha) {
    bool applied=false;
    vec4 material=vec4(ink,alpha);
    int count=refAt(list), end=list+1+count;
    for(int i=list+1;i<end;i++) {
        int effect=refAt(i);
        if(time<item(effect+1) || time>=item(effect+2)) continue;
        applied=true;
        float t=time-item(effect+3);
        float progress=clamp(t/item(effect+4),0.,1.);
        int data=refAt(effect+5);
        switch(refAt(effect)) {
MATERIAL_CASES
        }
    }
    ink=material.rgb;
    alpha=material.a;
    return applied;
}
"#;
const TRACK: &str = r#"float paintTrack(int track,float time) {
    int k=preceding(track,time);
    float a=item(k+1);
    if(k+2>=track+1+2*refAt(track) || time<=item(k)) return a;
    return mix(a,item(k+3),clamp((time-item(k))/(item(k+2)-item(k)),0.,1.));
}
"#;

pub(super) fn compile(
    source: &str,
    ns: &str,
    entry: &str,
    types: &[&str],
) -> Result<String, String> {
    let mut chars = entry.bytes();
    if !chars
        .next()
        .is_some_and(|b| b == b'_' || b.is_ascii_alphabetic())
        || !chars.all(|b| b == b'_' || b.is_ascii_alphanumeric())
    {
        return Err("material entry point requires an ASCII identifier".into());
    }
    if !types
        .iter()
        .all(|t| matches!(*t, "f32" | "vec2<f32>" | "vec3<f32>"))
    {
        return Err("invalid material parameter type".into());
    }
    let key = (
        source.to_owned(),
        ns.to_owned(),
        entry.to_owned(),
        types.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>(),
    );
    type CacheKey = (String, String, String, Vec<String>);
    static COMPILED: OnceLock<Mutex<HashMap<CacheKey, String>>> = OnceLock::new();
    let cache = COMPILED.get_or_init(|| Mutex::new(HashMap::new()));
    if let Some(hit) = cache.lock().unwrap().get(&key) {
        return Ok(hit.clone());
    }
    let (mut signature, mut args, mut dummy) = (String::new(), String::new(), String::new());
    for (i, ty) in types.iter().enumerate() {
        write!(&mut signature, ", p{i}: {ty}").unwrap();
        write!(&mut args, ", p{i}").unwrap();
        write!(&mut dummy, ", {ty}(0.0)").unwrap();
    }
    let module=format!("{CONTEXT}\n{source}\nfn kara_compile_paint(material: vec4<f32>, context: KaraPaintContext{signature}) -> vec4<f32> {{\n    return {entry}(material, context{args});\n}}\n@fragment fn kara_compile_fragment() -> @location(0) vec4<f32> {{\n    return kara_compile_paint(vec4<f32>(0.), KaraPaintContext(vec2<f32>(0.),vec2<f32>(0.),0.,0.,0.,0){dummy});\n}}\n");
    let translated = kara_wgsl::translate(&module, ns, "kara_compile_paint")?;
    let mut guard = cache.lock().unwrap();
    if guard.len() >= 128 {
        guard.clear();
    }
    guard.insert(key, translated.clone());
    Ok(translated)
}

pub(super) fn dispatch(functions: &[&str], cases: &[&str], tracks: bool, feathered: bool) -> String {
    if cases.is_empty() {
        return String::new();
    }
    let cases = cases
        .iter()
        .enumerate()
        .map(|(i, s)| format!("            case {i}: {s} break;"))
        .collect::<Vec<_>>()
        .join("\n");
    let weight = if feathered { "float wipeWeight," } else { "" };
    let dispatch = format!("{APPLY_SIGNATURE}{weight}{}", APPLY.replace("MATERIAL_CASES", &cases));
    functions
        .iter()
        .copied()
        .chain([if tracks { TRACK } else { "" }, &dispatch])
        .collect::<Vec<_>>()
        .join("\n")
}

/// Store track keys, the bound argument array, and the invocation in the same
/// arena. Workers carry relocations for tracks and local argument addresses.
pub(super) fn invocation(
    table: &mut super::records::Table,
    r: &mut Reader,
    local: u8,
) -> Result<u32, &'static str> {
    let program = r.u32()?;
    let mut fields = vec![
        (program as f32).to_bits(),
        r.u32()?,
        r.u32()?,
        r.u32()?,
        r.u32()?,
    ];
    let mut data = Vec::new();
    let mut tags = Vec::new();
    for _ in 0..r.u32()? {
        let track = r.u32()?;
        let n = r.u32()? as usize;
        match track {
            0 => {
                for _ in 0..n {
                    data.push(r.u32()?);
                    tags.push(0);
                }
            }
            1 => {
                let mut knots = vec![(n as f32).to_bits()];
                for _ in 0..n {
                    knots.extend([r.u32()?, r.u32()?]);
                }
                data.push((table.add(&knots, &[], false)? as f32).to_bits());
                tags.push(local);
            }
            _ => return Err("unknown material argument"),
        }
    }
    let arg = if data.is_empty() {
        -1.
    } else {
        table.add(&data, &tags, false)? as f32
    };
    fields.push(arg.to_bits());
    table.add(
        &fields,
        &[0, 0, 0, 0, 0, if data.is_empty() { 0 } else { local }],
        true,
    )
}


use serde::Deserialize;
use std::collections::BTreeMap;

fn default_entry() -> String {
    "shade".into()
}

#[derive(PartialEq, Deserialize)]
pub(super) struct Definition {
    wgsl: String,
    #[serde(default = "default_entry")]
    entry: String,
}

#[derive(Clone, Deserialize)]
#[serde(untagged)]
enum Argument {
    Scalar(f32),
    Vector(Vec<f32>),
    Track {
        keys: Vec<[f64; 2]>,
    },
    TrackRange {
        #[serde(rename = "trackRange")]
        range: [usize; 2],
    },
    Named(Box<NamedInput>),
}

#[derive(Deserialize, PartialEq, Clone)]
#[serde(untagged)]
enum InputValue {
    Scalar(f64),
    Vector(Vec<f64>),
}

#[derive(Deserialize, PartialEq, Clone)]
struct NamedInput {
    input: String,
    uniform: Option<String>,
    value: InputValue,
    control: Option<serde_json::Value>,
}
impl NamedInput {
    fn components(&self) -> Result<&[f64], String> {
        if self.input.is_empty()
            || self.input.as_bytes()[0].is_ascii_digit()
            || !self
                .input
                .bytes()
                .all(|b| b == b'_' || b.is_ascii_alphanumeric())
        {
            return Err("paint input requires an ASCII identifier".into());
        }
        if self.uniform.as_ref().is_some_and(|s| {
            !s.starts_with("kara_input_")
                || !s.bytes().all(|b| b == b'_' || b.is_ascii_alphanumeric())
        }) {
            return Err("invalid paint input uniform".into());
        }
        let values = match &self.value {
            InputValue::Scalar(v) => slice::from_ref(v),
            InputValue::Vector(v) if matches!(v.len(), 2 | 3) => v,
            _ => return Err("paint input requires a scalar, vector or color".into()),
        };
        if values.iter().any(|&v| !(v as f32).is_finite()) {
            return Err("paint input must fit a finite f32".into());
        }
        Ok(values)
    }
    fn symbol(&self, i: usize) -> String {
        self.uniform.as_ref().map_or_else(
            || format!("kara_input_{}_{i}", self.input),
            |s| format!("{s}_{i}"),
        )
    }
}

#[derive(Clone, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Target {
    #[default]
    Fill,
    Outline,
    Shadow,
    All,
}

#[derive(Clone, Deserialize)]
#[serde(try_from = "lyric::Input")]
pub(super) struct Clip {
    lyric_clock: Option<[f64; 2]>,
    program: String,
    arguments: Vec<Argument>,
    start: f64,
    duration: Option<f64>,
    target: Target,
    wipe_mix: Option<f32>,
}

pub(super) const SCANLINE: &str = "scanline";
pub(super) const GLOW_MIX: &str = "glow_mix";

pub(crate) fn sweep_shader() -> Result<String, String> {
    let mut program = compile(
        include_str!("../shaders/sweep_blend.wgsl"),
        "kara_effect_sweep",
        "shade",
        &["vec3<f32>", "f32", "vec3<f32>", "f32"],
    )?;
    program = program.replace("kara_effect_sweep_", "kara_sweep_");
    program.push_str(r#"
vec3 paintSweep(vec3 ink,vec3 waiting,float phase,int core) {
    kara_sweep_KaraPaintContext ctx=kara_sweep_KaraPaintContext(vec2(0.),vec2(0.),0.,0.,0.,0);
    return kara_sweep_kara_compile_paint(vec4(ink,1.),ctx,waiting,phase,core>=0 ? rgbAt(core) : ink,float(core>=0)).rgb;
}
"#);
    Ok(program)
}
impl Definition {
    pub fn scanline() -> Self {
        Self {
            wgsl: include_str!("../shaders/scanline.wgsl").into(),
            entry: default_entry(),
        }
    }
    pub fn glow_mix() -> Self {
        Self {
            wgsl: include_str!("../shaders/glow_mix.wgsl").into(),
            entry: default_entry(),
        }
    }
}
impl Clip {
    pub fn on_lyric(&self, clock: [f64; 2]) -> Rc<Self> {
        Rc::new(Self {
            lyric_clock: Some(clock),
            ..self.clone()
        })
    }
    pub fn is_fill(&self) -> bool {
        matches!(self.target, Target::Fill)
    }
    pub fn is_fragment_mask(&self) -> bool {
        matches!(self.target, Target::All)
            && self.start == 0.
            && self.duration.is_none()
            && self.wipe_mix.is_none()
    }
    pub fn program(&self) -> &str {
        &self.program
    }

    pub fn scanline(
        keys: &[[f64; 3]],
        time_origin: f64,
        axis: [f64; 2],
        rows: [f64; 2],
        style: [f64; 3],
        color: u32,
        overlay: bool,
    ) -> Self {
        let [width, softness, strength] = style;
        let first = keys[0][0];
        let [front, inverse_scale] = crate::scanline::paint_tracks(keys, time_origin);
        let mut clip = lyric::Paint::Scanline {
            front: Argument::Track { keys: front },
            inverse_scale: Argument::Track {
                keys: inverse_scale,
            },
            axis: [1., axis[0]],
            origin: axis[1],
            color: lyric::Color::Rgb(color >> 8),
            width: Argument::Scalar(width as f32),
            softness: Argument::Scalar(softness as f32),
            rows,
            strength: Argument::Scalar(strength as f32),
            overlay: u8::from(overlay) as f32,
        }
        .clip()
        .expect("RGB from the source track is 24-bit");
        clip.start = first - time_origin;
        clip.duration = Some(keys.last().unwrap()[0] - first);
        clip
    }
    pub fn glow_mix(
        front: Vec<[f64; 2]>,
        axis: [f64; 2],
        origin: f64,
        sigma: f64,
        colors: [u32; 2],
        alphas: [f64; 2],
    ) -> Self {
        lyric::Paint::GlowMix {
            front: Argument::Track { keys: front },
            axis,
            origin,
            sigma,
            colors: colors.map(|c| c >> 8),
            alphas,
        }
        .clip()
        .expect("RGB from the source track is 24-bit")
    }
}

// One clip may be attached to multiple planes or draws with different local clocks.
struct BoundCall {
    _clip: Rc<Clip>,
    bytes: Vec<u8>,
}

pub(super) struct Library<'a> {
    modules: &'a BTreeMap<String, Definition>,
    inputs: BTreeMap<String, NamedInput>,
    functions: BTreeMap<String, (Vec<&'static str>, String)>,
    cases: BTreeMap<String, usize>,
    signatures: HashMap<String, HashMap<Signature, usize>>,
    bound: HashMap<(*const Clip, u64, u64, Mix), BoundCall>,
    tracks: bool,
    pub feathered: bool,
}

// Values and clocks vary between glyphs. The GLSL reads depend only on these slots.
#[derive(Hash, PartialEq, Eq)]
enum Slot {
    Track,
    Values(usize),
    Input(String, usize),
}

#[derive(Hash, PartialEq, Eq)]
struct Signature {
    slots: Vec<Slot>,
    mix: Mix,
}

#[derive(Clone, Copy, Hash, PartialEq, Eq)]
enum Mix {
    Full,
    Fixed(u32),
    Feathered(u32),
}

#[derive(Clone, Copy)]
pub(super) enum WipeSide {
    Waiting,
    Feathered,
    Full,
}

impl WipeSide {
    fn mix(self, strength: Option<f32>) -> Option<Mix> {
        let Some(strength) = strength.filter(|strength| *strength < 1.) else {
            return Some(Mix::Full);
        };
        match self {
            Self::Waiting if strength == 0. => None,
            Self::Waiting => Some(Mix::Fixed(strength.to_bits())),
            Self::Feathered => Some(Mix::Feathered(strength.to_bits())),
            Self::Full => Some(Mix::Full),
        }
    }
}

struct Arguments {
    count: u32,
    slots: Vec<Slot>,
    bytes: Vec<u8>,
}

impl Arguments {
    fn push_track(&mut self, keys: &[[f64; 2]], origin: f64) -> Result<(), String> {
        if keys.is_empty() || keys.windows(2).any(|p| p[0][0] > p[1][0]) {
            return Err("invalid material track keys".into());
        }
        self.slots.push(Slot::Track);
        self.bytes.extend(1u32.to_le_bytes());
        self.bytes.extend((keys.len() as u32).to_le_bytes());
        for [t, v] in keys {
            for n in [origin + t, *v] {
                push_float(&mut self.bytes, n)?;
            }
        }
        self.count += 1;
        Ok(())
    }

    fn bind(
        args: &[Argument],
        paint_keys: &[[f64; 2]],
        origin: f64,
        inputs: &mut BTreeMap<String, NamedInput>,
    ) -> Result<Self, String> {
        let mut out = Self {
            count: 0,
            slots: Vec::with_capacity(args.len()),
            bytes: Vec::new(),
        };
        for arg in args {
            let values = match arg {
                Argument::Named(input) => {
                    let values = input.components()?;
                    match inputs.get(&input.input) {
                        Some(old) if old != input.as_ref() => {
                            return Err(format!("conflicting paint input {}", input.input))
                        }
                        None => {
                            if inputs.values().any(|old| old.symbol(0) == input.symbol(0)) {
                                return Err("conflicting paint input uniforms".into());
                            }
                            inputs.insert(input.input.clone(), input.as_ref().clone());
                        }
                        _ => {}
                    }
                    out.slots
                        .push(Slot::Input(input.input.clone(), values.len()));
                    continue;
                }
                Argument::Scalar(v) => slice::from_ref(v),
                Argument::Vector(values) if matches!(values.len(), 2 | 3) => values,
                Argument::Vector(_) => {
                    return Err("material vectors require two or three components".into())
                }
                Argument::Track { keys } => {
                    out.push_track(keys, origin)?;
                    continue;
                }
                Argument::TrackRange {
                    range: [start, count],
                } => {
                    let keys = paint_keys
                        .get(*start..)
                        .and_then(|s| s.get(..*count))
                        .ok_or("material track outside paint key table")?;
                    out.push_track(keys, origin)?;
                    continue;
                }
            };
            out.slots.push(Slot::Values(values.len()));
            out.bytes.extend(0u32.to_le_bytes());
            out.bytes.extend((values.len() as u32).to_le_bytes());
            for &v in values {
                push_float(&mut out.bytes, f64::from(v))?;
            }
            out.count += 1;
        }
        Ok(out)
    }
}

fn push_float(out: &mut Vec<u8>, value: f64) -> Result<(), String> {
    let v = value as f32;
    if !v.is_finite() {
        return Err("material parameters must fit in f32".into());
    }
    out.extend(v.to_le_bytes());
    Ok(())
}

fn call_expression(ns: &str, args: &[String], mix: Mix) -> String {
    let mut params = vec![
        "material".to_string(),
        format!("{ns}_KaraPaintContext(local,screen,coverage,t,progress,component)"),
    ];
    params.extend_from_slice(args);
    let result = format!("{ns}_kara_compile_paint({})", params.join(","));
    let weight = match mix {
        Mix::Full => return format!("material={result};"),
        Mix::Fixed(bits) => format!("{:.9e}", f32::from_bits(bits)),
        Mix::Feathered(bits) => format!("mix({:.9e},1.,wipeWeight)", f32::from_bits(bits)),
    };
    format!("material=mix(material,{result},{weight});")
}

impl<'a> Library<'a> {
    pub fn new(modules: &'a BTreeMap<String, Definition>) -> Self {
        Self {
            modules,
            inputs: BTreeMap::new(),
            functions: BTreeMap::new(),
            cases: BTreeMap::new(),
            signatures: HashMap::new(),
            bound: HashMap::new(),
            tracks: false,
            feathered: false,
        }
    }

    pub fn calls(
        &mut self,
        clips: &[Rc<Clip>],
        (plane, side): (u32, WipeSide),
        life: [f64; 2],
        clock: [f64; 2],
        paint_keys: &[[f64; 2]],
    ) -> Result<Vec<u8>, String> {
        let mut out = Vec::new();
        let mut count = 0u32;
        for clip in clips {
            if !matches!(
                (&clip.target, plane),
                (Target::All, _) | (Target::Fill, 0) | (Target::Outline, 1) | (Target::Shadow, 2)
            ) {
                continue;
            }
            let Some(mix) = side.mix(clip.wipe_mix) else {
                continue;
            };
            let origin = clip.lyric_clock.map_or(life[0], |span| span[0]);
            let start = origin + clip.start;
            if clip.duration.is_some_and(|v| v <= 0.) {
                return Err("material duration must be positive".into());
            }
            let end = clip.duration.map_or(life[1], |d| start + d);
            let lo = super::timeline::seconds(start);
            let hi = super::timeline::seconds(end);
            if lo.max(clock[0]) >= hi.min(clock[1]) || (lo as f32) == hi as f32 {
                continue;
            }
            let key = (Rc::as_ptr(clip), origin.to_bits(), end.to_bits(), mix);
            if let Some(call) = self.bound.get(&key) {
                out.extend_from_slice(&call.bytes);
            } else {
                let duration = clip.duration.unwrap_or_else(|| {
                    clip.lyric_clock.map_or(end - start, |span| span[1] - span[0])
                });
                let bytes = self.bind(clip, origin, [lo, hi, start, duration], paint_keys, mix)?;
                out.extend_from_slice(&bytes);
                self.bound.insert(
                    key,
                    BoundCall {
                        _clip: Rc::clone(clip),
                        bytes,
                    },
                );
            }
            count += 1;
        }
        let mut prefixed = count.to_le_bytes().to_vec();
        prefixed.extend(out);
        Ok(prefixed)
    }

    fn bind(
        &mut self,
        clip: &Clip,
        origin: f64,
        times: [f64; 4],
        paint_keys: &[[f64; 2]],
        mix: Mix,
    ) -> Result<Vec<u8>, String> {
        let args = Arguments::bind(&clip.arguments, paint_keys, origin, &mut self.inputs)?;
        let id = self.case(
            &clip.program,
            Signature {
                slots: args.slots,
                mix,
            },
        )?;
        let mut out = (id as u32).to_le_bytes().to_vec();
        for v in times {
            push_float(&mut out, v)?;
        }
        out.extend(args.count.to_le_bytes());
        out.extend(args.bytes);
        Ok(out)
    }

    fn case(&mut self, program: &str, signature: Signature) -> Result<usize, String> {
        if let Some(id) = self
            .signatures
            .get(program)
            .and_then(|known| known.get(&signature))
        {
            return Ok(*id);
        }
        let ns = format!("kara_effect_{program}");
        let mut types = Vec::with_capacity(signature.slots.len());
        let mut expressions = Vec::with_capacity(signature.slots.len());
        let mut offset = 0;
        for slot in &signature.slots {
            let (size, expression) = match slot {
                Slot::Track => {
                    let expr = format!("paintTrack(refAt(data+{offset}),time)");
                    offset += 1;
                    self.tracks = true;
                    (1, expr)
                }
                Slot::Values(size) => {
                    let items = (offset..offset + size)
                        .map(|i| format!("item(data+{i})"))
                        .collect::<Vec<_>>();
                    offset += size;
                    (*size, items.join(","))
                }
                Slot::Input(name, size) => {
                    let input = &self.inputs[name];
                    (
                        *size,
                        (0..*size)
                            .map(|i| input.symbol(i))
                            .collect::<Vec<_>>()
                            .join(","),
                    )
                }
            };
            types.push(match size {
                1 => "f32",
                2 => "vec2<f32>",
                _ => "vec3<f32>",
            });
            expressions.push(if size == 1 {
                expression
            } else {
                format!("vec{size}({expression})")
            });
        }
        if let Some((previous, _)) = self.functions.get(&ns) {
            if previous != &types {
                return Err("conflicting material program signatures".into());
            }
        } else {
            let (source, entry) = match self.modules.get(program) {
                Some(def) => (def.wgsl.as_str(), def.entry.as_str()),
                None => match program {
                    SCANLINE => (
                        include_str!("../shaders/scanline.wgsl"),
                        "shade",
                    ),
                    GLOW_MIX => (
                        include_str!("../shaders/glow_mix.wgsl"),
                        "shade",
                    ),
                    "wipe_tint" => (
                        include_str!("../shaders/wipe_tint.wgsl"),
                        "shade",
                    ),
                    _ => return Err("unknown material program".into()),
                },
            };
            let glsl = compile(source, &ns, entry, &types)?;
            self.functions.insert(ns.clone(), (types, glsl));
        }
        self.feathered |= matches!(signature.mix, Mix::Feathered(_));
        let code = call_expression(&ns, &expressions, signature.mix);
        let next = self.cases.len();
        let id = *self.cases.entry(code).or_insert(next);
        self.signatures
            .entry(program.into())
            .or_default()
            .insert(signature, id);
        Ok(id)
    }

    pub fn parameters(&self) -> String {
        use std::fmt::Write;
        let mut result = String::new();
        for input in self.inputs.values() {
            for (i, v) in input
                .components()
                .expect("validated paint input")
                .iter()
                .enumerate()
            {
                writeln!(
                    result,
                    "//!PARAM {}\n//!TYPE DYNAMIC float\n{:.9e}\n",
                    input.symbol(i),
                    *v as f32
                )
                .unwrap();
            }
        }
        result
    }

    pub fn input_metadata(&self) -> serde_json::Map<String, serde_json::Value> {
        self.inputs
            .iter()
            .map(|(name, input)| {
                let values = input.components().expect("validated paint input");
                let kind = match values.len() {
                    1 => "float",
                    2 => "vec2",
                    _ => "color",
                };
                let uniforms: Vec<_> = (0..values.len()).map(|i| input.symbol(i)).collect();
                let mut metadata =
                    serde_json::json!({"kind":kind, "uniforms": uniforms, "default": values});
                if let Some(control) = &input.control {
                    metadata["control"] = control.clone();
                }
                (name.clone(), metadata)
            })
            .collect()
    }

    pub fn link(&self, table: &mut super::records::Table) -> String {
        let mut remap = vec![0; self.cases.len()];
        for (i, &id) in self.cases.values().enumerate() {
            remap[id] = i as u32;
        }
        table.remap_materials(&remap);
        let functions = self
            .functions
            .values()
            .map(|(_, s)| s.as_str())
            .collect::<Vec<_>>();
        let cases = self.cases.keys().map(String::as_str).collect::<Vec<_>>();
        dispatch(&functions, &cases, self.tracks, self.feathered)
    }
}
