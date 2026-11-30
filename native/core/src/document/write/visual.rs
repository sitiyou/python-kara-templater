//! Format resolved scene drawings and channel tweens in standard ASS syntax.
use serde::Deserialize;
use std::fmt::Write;

fn number(value: f64) -> String {
    let text = format!("{value:.6}");
    let s = text.trim_end_matches('0').trim_end_matches('.');
    if s == "-0" {
        "0".into()
    } else {
        s.into()
    }
}

fn whole(v: f64) -> String {
    let v = v.round_ties_even();
    if v == 0. {
        "0".into()
    } else {
        format!("{v:.0}")
    }
}

fn color([r, g, b]: [u8; 3]) -> String {
    format!("&H{b:02X}{g:02X}{r:02X}&")
}

#[derive(Deserialize)]
#[serde(default, rename_all = "camelCase")]
pub(super) struct State {
    position: [f64; 2],
    scale: [f64; 2],
    skew: [f64; 2],
    rotation: f64,
    opacity: f64,
    face_opacity: f64,
    shadow_opacity: f64,
    fill: [u8; 3],
    outline: [u8; 3],
    border: f64,
    blur: f64,
    shadow: [f64; 2],
}

impl Default for State {
    fn default() -> Self {
        Self {
            position: [0.; 2],
            scale: [1.; 2],
            skew: [0.; 2],
            rotation: 0.,
            opacity: 1.,
            face_opacity: 1.,
            shadow_opacity: 1.,
            fill: [255; 3],
            outline: [0; 3],
            border: 0.,
            blur: 0.,
            shadow: [0.; 2],
        }
    }
}

impl State {
    fn validate(&self) -> Result<(), String> {
        if [self.opacity, self.face_opacity, self.shadow_opacity]
            .iter()
            .all(|v| (0. ..=1.).contains(v))
            && self.border >= 0.
            && self.blur >= 0.
        {
            Ok(())
        } else {
            Err("invalid ASS opacity, border or blur".into())
        }
    }

    fn opacity(&self, filled: bool) -> String {
        let alpha = |v: f64| ((1. - self.opacity * v) * 255.).round_ties_even() as u8;
        let (face, shadow) = (alpha(self.face_opacity), alpha(self.shadow_opacity));
        if filled && face == shadow {
            return format!(r"\alpha&H{face:02X}&");
        }
        let mut out = if filled {
            format!(r"\1a&H{face:02X}&\2a&H{face:02X}&")
        } else {
            r"\1a&HFF&".into()
        };
        write!(out, r"\3a&H{face:02X}&\4a&H{shadow:02X}&").unwrap();
        out
    }

    fn scale_tags(&self) -> String {
        format!(
            r"\fscx{}\fscy{}",
            number(self.scale[0] * 100.),
            number(self.scale[1] * 100.)
        )
    }
    fn fill_tags(&self) -> String {
        let fill = color(self.fill);
        format!(r"\1c{fill}\2c{fill}")
    }

    fn tags(&self, filled: bool, pen_scale: Option<[f64; 2]>) -> String {
        let mut out = self.scale_tags();
        write!(
            out,
            r"\frz{}\frx0\fry0\fax{}\fay{}{}\3c{}\4c&H000000&{}",
            number(-self.rotation),
            number(self.skew[0]),
            number(self.skew[1]),
            self.fill_tags(),
            color(self.outline),
            self.opacity(filled)
        )
        .unwrap();
        if let Some([x, y]) = pen_scale.filter(|_| self.border != 0.) {
            write!(
                out,
                r"\xbord{}\ybord{}",
                number(self.border * x.abs()),
                number(self.border * y.abs())
            )
            .unwrap();
        } else {
            write!(out, r"\bord{}", number(self.border)).unwrap();
        }
        write!(
            out,
            r"\blur{}\be0\xshad{}\yshad{}",
            number(self.blur),
            number(self.shadow[0]),
            number(self.shadow[1])
        )
        .unwrap();
        out
    }
}

fn yes() -> bool {
    true
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Tween {
    target: State,
    channels: Vec<String>,
    times: [f64; 2],
    #[serde(default = "yes")]
    filled: bool,
    #[serde(default)]
    ease_out: bool,
}
impl Tween {
    pub(super) fn format(self) -> Result<String, String> {
        let s = &self.target;
        s.validate()?;
        let mut out = String::new();
        for key in [
            "scale", "rotation", "opacity", "fill", "outline", "border", "blur", "shadow",
        ] {
            if !self.channels.iter().any(|v| v == key) {
                continue;
            }
            let tag = match key {
                "scale" => s.scale_tags(),
                "rotation" => format!(r"\frz{}", number(-s.rotation)),
                "opacity" => s.opacity(self.filled),
                "fill" => s.fill_tags(),
                "outline" => format!(r"\3c{}", color(s.outline)),
                "border" => format!(r"\bord{}", number(s.border)),
                "blur" => format!(r"\blur{}", number(s.blur)),
                _ => format!(
                    r"\xshad{}\yshad{}",
                    number(s.shadow[0]),
                    number(s.shadow[1])
                ),
            };
            out.push_str(&tag);
        }
        if out.is_empty() {
            return Ok(out);
        }
        let tag = format!(
            r"\t({},{},{out})",
            whole(self.times[0]),
            whole(self.times[1])
        );
        // Applying the same libass transform twice leaves (1-p)^2 of the starting difference.
        Ok(if self.ease_out { tag.repeat(2) } else { tag })
    }
}

fn default_size() -> f64 {
    48.
}
fn default_font() -> String {
    "DejaVu Sans".into()
}
fn default_style() -> String {
    "Default".into()
}
fn alignment() -> u8 {
    7
}
fn drawing_mode() -> u32 {
    1
}

fn default_encoding() -> String {
    "1".into()
}

fn text_encoding<'de, D: serde::Deserializer<'de>>(input: D) -> Result<String, D::Error> {
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum Encoding {
        Numeric(u64),
        Decimal(String),
    }
    match Encoding::deserialize(input)? {
        Encoding::Numeric(n) => Ok(n.to_string()),
        Encoding::Decimal(s) if !s.is_empty() && s.bytes().all(|v| v.is_ascii_digit()) => {
            let n = s.trim_start_matches('0');
            Ok(if n.is_empty() { "0" } else { n }.to_owned())
        }
        _ => Err(serde::de::Error::custom("invalid ASS text encoding")),
    }
}

#[derive(Deserialize)]
struct Text {
    value: String,
    #[serde(default = "default_font")]
    font: String,
    #[serde(default = "default_size")]
    size: f64,
    #[serde(default = "alignment")]
    alignment: u8,
    #[serde(default = "default_encoding", deserialize_with = "text_encoding")]
    encoding: String,
    #[serde(default)]
    bold: bool,
    #[serde(default)]
    italic: bool,
    #[serde(default)]
    spacing: f64,
}

#[derive(Deserialize)]
struct Drawing {
    commands: String,
    #[serde(default = "drawing_mode")]
    mode: u32,
}
#[derive(Deserialize)]
struct Move {
    to: [f64; 2],
    times: [f64; 2],
}
#[derive(Deserialize)]
struct Clip {
    bounds: Option<[f64; 4]>,
    drawing: Option<String>,
    #[serde(default)]
    inverse: bool,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Event {
    #[serde(default = "default_style")]
    style: String,
    #[serde(default)]
    state: State,
    text: Option<Text>,
    drawing: Option<Drawing>,
    #[serde(rename = "move")]
    motion: Option<Move>,
    clip: Option<Clip>,
    #[serde(default = "yes")]
    filled: bool,
    pen_scale: Option<[f64; 2]>,
}
impl Event {
    pub(super) fn format(self) -> Result<String, String> {
        let s = self.state;
        s.validate()?;
        let mut out = format!(r"{{\r{}\q2", self.style);
        let content = match (self.text, self.drawing) {
            (Some(t), None) => {
                if !(1..=9).contains(&t.alignment)
                    || t.size <= 0.
                    || t.font.is_empty()
                    || t.font.contains(['{', '}', '\\', '\r', '\n'])
                    || t.value.contains(['\r', '\0'])
                {
                    return Err("invalid ASS text geometry".into());
                }
                write!(
                    out,
                    r"\an{}\fn{}\fe{}\fs{}\b{}\i{}\u0\s0\fsp{}\p0",
                    t.alignment,
                    t.font,
                    t.encoding,
                    number(t.size),
                    u8::from(t.bold),
                    u8::from(t.italic),
                    number(t.spacing)
                )
                .unwrap();
                t.value
                    .replace('\\', "\\\u{2060}")
                    .replace('{', r"\{")
                    .replace('}', r"\}")
                    .replace('\n', r"\N")
            }
            (None, Some(d)) if d.mode > 0 => {
                write!(out, r"\an7\p{}\pbo0", d.mode).unwrap();
                d.commands
            }
            _ => return Err("ASS event requires one text or vector drawing".into()),
        };
        let [x, y] = s.position.map(number);
        if let Some(m) = self.motion {
            write!(
                out,
                r"\move({x},{y},{},{},{},{})",
                number(m.to[0]),
                number(m.to[1]),
                whole(m.times[0]),
                whole(m.times[1])
            )
            .unwrap();
        } else {
            write!(out, r"\pos({x},{y})").unwrap();
        }
        out.push_str(&s.tags(self.filled, self.pen_scale));
        if let Some(clip) = self.clip {
            let kind = if clip.inverse { "iclip" } else { "clip" };
            match (clip.bounds, clip.drawing) {
                (Some(bounds), None) => write!(out, r"\{kind}({})", bounds.map(whole).join(",")),
                (None, Some(drawing)) => write!(out, r"\{kind}(1,{drawing})"),
                _ => return Err("ASS clip requires bounds or a vector drawing".into()),
            }
            .unwrap();
        }
        out.push('}');
        out.push_str(&content);
        Ok(out)
    }
}
