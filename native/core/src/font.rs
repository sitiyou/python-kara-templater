//! Shape explicitly selected OpenType faces in canvas pixels per em.
mod clusters;
mod design;
mod outlines;
mod positioned;
#[cfg(not(target_arch = "wasm32"))]
pub(crate) mod system;
#[cfg(target_arch = "wasm32")]
#[path = "font/browser.rs"]
pub(crate) mod system;
#[cfg(not(target_arch = "wasm32"))]
mod woff;
pub(crate) use clusters::Cluster;
use kara_font_geometry::{normalized, subpixel, Placement};
use rustybuzz::{
    ttf_parser::{GlyphId, OutlineBuilder, Tag},
    Direction, Face, Feature, Language, Script as HbScript, ShapePlan, UnicodeBuffer,
};
use serde_json::{json, Value};
use std::{
    collections::{HashMap, HashSet},
    slice, str,
    sync::{Arc, Mutex},
};
use unicode_bidi::{BidiInfo, Level};
use unicode_script::{Script, UnicodeScript};

type PlanKey = (Direction, Option<HbScript>, Option<Language>, u32);

pub struct Font<'a> {
    face: Face<'a>,
    metrics: std::sync::OnceLock<Option<fontdone::tt::hmtx::HmtxTable>>,
    plans: Mutex<HashMap<PlanKey, Arc<ShapePlan>>>,
    asc: f64,
    desc: f64,
    units_per_em: f64,
}

impl Font<'_> {
    pub(crate) fn new(data: &[u8], index: u32) -> Option<Font<'_>> {
        let face = Face::from_slice(data, index)?;
        let asc = face.ascender();
        let desc = face.descender();
        let units_per_em = f64::from(face.units_per_em());
        if units_per_em <= 0. || asc <= desc {
            return None;
        }
        Some(Font {
            face,
            metrics: Default::default(),
            plans: Mutex::new(HashMap::new()),
            asc: f64::from(asc),
            desc: f64::from(desc),
            units_per_em,
        })
    }

    fn shape_plan(
        &self,
        direction: Direction,
        script: Option<HbScript>,
        language: Option<Language>,
        palt: u32,
    ) -> Arc<ShapePlan> {
        let key = (direction, script, language.clone(), palt);
        if let Some(plan) = self.plans.lock().unwrap().get(&key) {
            return Arc::clone(plan);
        }
        let features = [
            // A ranged mask disables kerning on every cluster. rustybuzz 0.20.1
            // skips restoring RTL order in a legacy kern subtable for global kern=0.
            Feature {
                tag: Tag::from_bytes(b"kern"),
                value: 0,
                start: 0,
                end: u32::MAX - 1,
            },
            Feature::new(Tag::from_bytes(b"palt"), palt, ..),
        ];
        let plan = Arc::new(ShapePlan::new(
            &self.face,
            direction,
            script,
            language.as_ref(),
            &features,
        ));
        let mut cache = self.plans.lock().unwrap();
        Arc::clone(cache.entry(key).or_insert(plan))
    }
}

/// # Safety
/// The caller pins len immutable font bytes at ptr until kara_font_free.
/// Collections select their zero-based face index.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_font_new<'a>(
    ptr: *const u8,
    len: usize,
    index: u32,
) -> *mut Font<'a> {
    Font::new(unsafe { slice::from_raw_parts(ptr, len) }, index)
        .map_or(std::ptr::null_mut(), |f| Box::into_raw(Box::new(f)))
}

/// # Safety
/// Release a live face once before releasing its font bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_font_free(ptr: *mut Font) {
    drop(unsafe { Box::from_raw(ptr) });
}

fn lines(text: &str) -> Vec<String> {
    let mut lines = vec![String::new()];
    for cp in normalized(text.chars().map(u32::from)) {
        if cp == 10 {
            lines.push(String::new());
        } else {
            // Normalization maps valid scalars to valid scalars.
            lines.last_mut().unwrap().push(char::from_u32(cp).unwrap());
        }
    }
    lines
}

/// # Safety
/// font is a live face, text spans len UTF-8 bytes, and out is writable.
/// Return missing Unicode scalars once in first-use order after ASS normalization.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_font_missing(
    font: &Font,
    text: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let result = str::from_utf8(unsafe { slice::from_raw_parts(text, len) })
        .map_err(|e| e.to_string())
        .map(|text| {
            let mut seen = HashSet::new();
            let mut missing = Vec::new();
            for line in lines(text) {
                for ch in line.chars() {
                    if seen.insert(ch) && font.face.glyph_index(ch).is_none() {
                        missing.push(ch as u32);
                    }
                }
            }
            missing
        });
    super::ass::response(result, unsafe { &mut *out })
}

struct Run {
    start: usize,
    end: usize,
    cluster: usize,
    script: Script,
    level: Level,
    face: usize,
}

struct Fonts<'a> {
    faces: &'a [&'a Font<'a>],
    selectors: HashMap<char, usize>,
}

impl Fonts<'_> {
    fn coverage_error(&self, text: &str) -> String {
        let Some(ch) = text.chars().find(|&ch| !ch.is_control() && self.face_for(ch, false).is_none()) else {
            return "font stack does not cover text".into();
        };
        let names = self.faces.iter().map(|font| {
            font.face.names().into_iter()
                .filter(|name| name.name_id == rustybuzz::ttf_parser::name_id::FAMILY)
                .find_map(|name| name.to_string())
                .unwrap_or_else(|| "<unnamed>".into())
        }).collect::<Vec<_>>();
        format!("font stack does not cover text: {ch} (U+{:04X}) in {}", ch as u32, names.join(", "))
    }

    fn face_for(&self, ch: char, resolved: bool) -> Option<usize> {
        if let Some(&i) = self.selectors.get(&ch) {
            return (resolved || self.faces[i].face.glyph_index(ch).is_some()).then_some(i);
        }
        self.faces
            .iter()
            .position(|font| font.face.glyph_index(ch).is_some())
    }
}

fn runs(text: &str, fonts: &Fonts, resolved: bool) -> Option<Vec<Run>> {
    let bidi = BidiInfo::new(text, None);
    let mut runs = Vec::<Run>::new();
    for (cluster, (i, ch)) in text.char_indices().enumerate() {
        let face = fonts.face_for(ch, resolved)?;
        let script = ch.script();
        let level = bidi.levels[i];
        let common = matches!(script, Script::Common | Script::Inherited);
        if let Some(last) = runs.last_mut() {
            if last.face == face
                && last.level == level
                && (common || last.script == Script::Common || last.script == script)
            {
                last.end = i + ch.len_utf8();
                if !common {
                    last.script = script;
                }
                continue;
            }
        }
        runs.push(Run {
            start: i,
            end: i + ch.len_utf8(),
            cluster,
            script,
            level,
            face,
        });
    }
    // Reorder shaped runs, leaving each run's internal glyph order to OpenType.
    let order = BidiInfo::reorder_visual(&runs.iter().map(|r| r.level).collect::<Vec<_>>());
    let mut input: Vec<_> = runs.into_iter().map(Some).collect();
    Some(
        order
            .into_iter()
            .map(|i| input[i].take().unwrap())
            .collect(),
    )
}

struct GlyphContour {
    start: [f64; 2],
    segments: Vec<Vec<f64>>,
}

struct Pen {
    placement: Placement,
    truetype: bool,
    contours: Vec<GlyphContour>,
    current: [f64; 2],
}
impl Pen {
    fn point(&self, x: f32, y: f32) -> [f64; 2] {
        // The unscaled FreeType TrueType outline divides adjacent off-curve
        // coordinates on its integer font-unit grid before pixel conversion.
        let (x, y) = if self.truetype {
            (x.trunc(), y.trunc())
        } else {
            (x, y)
        };
        self.placement.point(f64::from(x), f64::from(y))
    }
    fn segment(&mut self, points: &[[f64; 2]]) {
        self.current = *points.last().unwrap();
        self.contours
            .last_mut()
            .unwrap()
            .segments
            .push(points.concat());
    }
}
impl OutlineBuilder for Pen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.current = self.point(x, y);
        self.contours.push(GlyphContour {
            start: self.current,
            segments: Vec::new(),
        });
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.segment(&[self.point(x, y)]);
    }
    fn quad_to(&mut self, a: f32, b: f32, x: f32, y: f32) {
        let control = self.point(a, b);
        let end = self.point(x, y);
        let cubic = |p: [f64; 2]| std::array::from_fn(|i| p[i] + (control[i] - p[i]) * (2. / 3.));
        self.segment(&[cubic(self.current), cubic(end), end]);
    }
    fn curve_to(&mut self, a: f32, b: f32, c: f32, d: f32, x: f32, y: f32) {
        self.segment(&[self.point(a, b), self.point(c, d), self.point(x, y)]);
    }
    fn close(&mut self) {}
}

struct Glyph {
    face: usize,
    id: GlyphId,
    line: usize,
    cluster: u32,
    x: f64,
    y: f64,
    advance: f64,
}

impl Glyph {
    fn write_placement(&self, out: &mut Vec<u8>) {
        out.extend((self.face as u32).to_ne_bytes());
        out.extend(u32::from(self.id.0).to_ne_bytes());
        out.extend(self.x.to_ne_bytes());
        out.extend(self.y.to_ne_bytes());
    }
}

fn layout(
    fonts: &Fonts,
    text: &str,
    options: [f64; 6],
    flags: u32,
    mut visit: impl FnMut(Glyph),
) -> Result<Option<[f64; 4]>, String> {
    let [size, scale_x, scale_y, spacing, _, border] = options;
    if options.iter().any(|v| !v.is_finite())
        || size <= 0.
        || scale_x <= 0.
        || scale_y <= 0.
        || border < 0.
        || !(size * scale_x).is_finite()
        || !(size * scale_y).is_finite()
    {
        return Err("invalid font size, scale, spacing, placement or outline".into());
    }
    let (sx, sy) = (scale_x * (size / 100.), scale_y * (size / 100.));
    let mut baseline = 0.;
    let mut width = 0f64;
    let mut height = 0.;
    let mut descent = 0f64;
    let palt = flags & 1;
    let _ = u32::try_from(text.len()).map_err(|_| "text too long")?;
    for (line_index, line) in lines(text).into_iter().enumerate() {
        let resolved = flags & 512 != 0;
        let Some(runs) = runs(&line, fonts, resolved) else {
            return Ok(None);
        };
        let primary = fonts.faces[0];
        let (mut asc, mut desc) = (
            primary.asc / primary.units_per_em * sy,
            -primary.desc / primary.units_per_em * sy,
        );
        for run in &runs {
            let font = fonts.faces[run.face];
            asc = asc.max(font.asc / font.units_per_em * sy);
            desc = desc.max(-font.desc / font.units_per_em * sy);
        }
        let (asc, desc) = (subpixel(asc), subpixel(desc));
        if line_index == 0 {
            baseline = asc;
        }
        let mut x = 0.;
        let mut ink = false;
        for run in runs {
            let font = fonts.faces[run.face];
            let face = &font.face;
            let mut buffer = UnicodeBuffer::new();
            buffer.set_pre_context(&line[..run.start]);
            for (i, ch) in line[run.start..run.end].chars().enumerate() {
                buffer.add(ch, (run.cluster + i) as u32);
            }
            buffer.set_post_context(&line[run.end..]);
            buffer.set_direction(if run.level.is_rtl() {
                Direction::RightToLeft
            } else {
                Direction::LeftToRight
            });
            if let Some(script) =
                rustybuzz::Script::from_iso15924_tag(Tag(run.script.as_iso15924_tag()))
            {
                buffer.set_script(script);
            }
            buffer.guess_segment_properties();
            let script = buffer.script();
            let plan = font.shape_plan(
                buffer.direction(),
                (script != rustybuzz::script::UNKNOWN).then_some(script),
                buffer.language(),
                palt,
            );
            let output = rustybuzz::shape_with_plan(face, &plan, buffer);
            for (info, pos) in output.glyph_infos().iter().zip(output.glyph_positions()) {
                let id = GlyphId(info.glyph_id as u16);
                if id.0 == 0 {
                    if !resolved {
                        return Ok(None);
                    }
                    if flags & 2 != 0 {
                        let cp =
                            line.chars()
                                .nth(info.cluster as usize)
                                .ok_or("invalid glyph cluster")? as u32;
                        return Err(format!("missing glyph for U+{cp:04X} after font fallback"));
                    }
                }
                if border > 0. && !ink {
                    ink = design::has_outline(font, id, |b| {
                        b.x_min != b.x_max || b.y_min != b.y_max
                    });
                }
                let advance =
                    subpixel(f64::from(pos.x_advance) * sx / font.units_per_em + spacing * sx / size);
                if flags & 2 != 0 {
                    let gx = x + subpixel(f64::from(pos.x_offset) * sx / font.units_per_em);
                    let gy = height + asc
                        - baseline
                        - subpixel(f64::from(pos.y_offset) * sy / font.units_per_em);
                    visit(Glyph {
                        face: run.face,
                        id,
                        line: line_index,
                        cluster: info.cluster,
                        x: gx,
                        y: gy,
                        advance,
                    });
                }
                x += advance;
            }
        }
        let pad = if ink { border } else { 0. };
        width = width.max(x + 2. * pad);
        height += asc + desc + 2. * pad;
        descent = descent.max(desc + pad);
    }
    Ok(Some([width, height, descent, baseline]))
}

fn pen(font: &Font, g: &Glyph, options: [f64; 6], flags: u32) -> Pen {
    Pen {
        placement: Placement {
            x: g.x,
            y: g.y,
            sx: options[1] * (options[0] / 100.) / font.units_per_em,
            sy: options[2] * (options[0] / 100.) / font.units_per_em,
            slant: if flags & 8 != 0 && !font.face.is_italic() {
                0.2
            } else {
                0.
            },
        },
        truetype: font.face.tables().glyf.is_some(),
        contours: Vec::new(),
        current: [0.; 2],
    }
}

fn outline(font: &Font, g: &Glyph, options: [f64; 6], flags: u32) -> Result<Pen, String> {
    let mut pen = pen(font, g, options, flags);
    design::visit(font, g.id, flags, &mut pen)?;
    Ok(pen)
}

pub(crate) fn extents(
    faces: &[&Font],
    text: &str,
    options: [f64; 6],
) -> Result<Option<[f64; 4]>, String> {
    let fonts = Fonts {
        faces,
        selectors: HashMap::new(),
    };
    layout(&fonts, text, options, 0, |_| {})
}

pub(crate) fn lyric_clusters<'a>(
    faces: &[&Font],
    text: &'a str,
    opts: [f64; 6],
    flags: u32,
    wipe_tilt: Option<f64>,
) -> Result<([f64; 4], Vec<Cluster<'a>>), String> {
    if faces.is_empty() {
        return Err("empty font stack".into());
    }
    let fonts = Fonts {
        faces,
        selectors: HashMap::new(),
    };
    let mut cells = Vec::new();
    let run = clusters::measure(&fonts, text, opts, flags | 16, wipe_tilt, |c| cells.push(c))?
        .ok_or_else(|| fonts.coverage_error(text))?;
    Ok((run.metrics, cells))
}

pub(super) fn text_path(
    faces: &[&Font],
    text: &str,
    options: [f64; 6],
    flags: u32,
    alignment: u32,
) -> Result<Vec<super::path::Contour>, String> {
    if faces.is_empty() || !(1..=9).contains(&alignment) {
        return Err("invalid font stack or text alignment".into());
    }
    let fonts = Fonts {
        faces,
        selectors: HashMap::new(),
    };
    let mut glyphs = Vec::new();
    let [width, height, _, baseline] =
        layout(&fonts, text, options, flags | 2, |g| glyphs.push(g))?
            .ok_or_else(|| fonts.coverage_error(text))?;
    let mut outlines = Vec::new();
    for g in glyphs {
        outlines.extend(outline(faces[g.face], &g, options, flags)?.contours);
    }
    let offset = [
        -width * f64::from((alignment - 1) % 3) / 2.,
        baseline - height * f64::from(2 - (alignment - 1) / 3) / 2.,
    ];
    let path = outlines
        .into_iter()
        .filter(|c| !c.segments.is_empty())
        .map(|c| super::path::Contour::from_glyph(c.start, c.segments, offset))
        .collect::<Result<Vec<_>, _>>()?;
    Ok(path)
}

fn shape(fonts: &Fonts, text: &str, options: [f64; 6], flags: u32) -> Result<Value, String> {
    let mut glyphs = Vec::new();
    let mut placed = Vec::new();
    let metrics = layout(fonts, text, options, flags, |g| placed.push(g))?;
    for g in placed {
        let font = fonts.faces[g.face];
        let mut entry = json!({"face":g.face,"id":g.id.0,"line":g.line,"cluster":g.cluster,"x":g.x,"y":g.y,"advance":g.advance});
        if flags & 4 != 0 {
            let pen = outline(font, &g, options, flags)?;
            entry["contours"] = Value::Array(
                pen.contours
                    .into_iter()
                    .filter(|c| !c.segments.is_empty())
                    .map(|c| json!({"start": c.start, "segments": c.segments, "closed": true}))
                    .collect(),
            );
        }
        glyphs.push(entry);
    }
    Ok(match metrics {
        Some([width, height, descent, baseline]) => {
            json!({"width":width,"height":height,"descent":descent,"baseline":baseline,"glyphs":glyphs})
        }
        None => Value::Null,
    })
}

/// # Safety
/// faces holds count live face handles. selectors holds pairs of Unicode scalar
/// and face index. text is UTF-8, options holds six doubles, and out is writable.
/// The host owns all input resources until the call returns.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_font_layout(
    faces: *const &Font,
    count: usize,
    selectors: *const [u32; 2],
    n: usize,
    text: *const u8,
    len: usize,
    options: *const [f64; 6],
    flags: u32,
    out: *mut usize,
) -> *mut u8 {
    let faces = unsafe { slice::from_raw_parts(faces, count) };
    let mut fonts = Fonts {
        faces,
        selectors: HashMap::new(),
    };
    let text =
        str::from_utf8(unsafe { slice::from_raw_parts(text, len) }).map_err(|e| e.to_string());
    let text = text.and_then(|s| {
        if faces.is_empty() {
            return Err("empty font stack".into());
        }
        if n > 0 {
            for &[cp, face] in unsafe { slice::from_raw_parts(selectors, n) } {
                let ch = char::from_u32(cp).ok_or("invalid font selector")?;
                if face as usize >= count {
                    return Err("invalid selected face".into());
                }
                fonts.selectors.insert(ch, face as usize);
            }
        }
        Ok(s)
    });
    if flags & 32 != 0 {
        return super::ass::response(
            text.and_then(|s| clusters::plan(&fonts, s, unsafe { *options }, flags)),
            unsafe { &mut *out },
        );
    }
    if flags & 16 != 0 {
        return super::ass::response(
            text.and_then(|s| shape(&fonts, s, unsafe { *options }, flags)),
            unsafe { &mut *out },
        );
    }
    let mut data = vec![0; 33];
    let result = text.and_then(|s| {
        layout(&fonts, s, unsafe { *options }, flags, |g| {
            g.write_placement(&mut data);
        })
    });
    match result {
        Ok(Some(metrics)) => {
            for (bytes, v) in data[1..33].chunks_exact_mut(8).zip(metrics) {
                bytes.copy_from_slice(&v.to_ne_bytes());
            }
        }
        Ok(None) => data.truncate(1),
        Err(e) => {
            data.clear();
            data.push(1);
            data.extend(e.as_bytes());
        }
    }
    unsafe { *out = data.len() };
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

