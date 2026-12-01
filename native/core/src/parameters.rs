//! Evaluate relative lengths and durations at the target's actual font, canvas and clock.
use serde::Deserialize;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Operation {
    Add,
    Multiply,
    Divide,
    Clamp,
}

impl Operation {
    fn apply(self, v: f64, a: f64, b: Option<f64>) -> Result<f64, &'static str> {
        Ok(match self {
            Self::Add => v + a,
            Self::Multiply => v * a,
            Self::Divide if a != 0. => v / a,
            Self::Divide => return Err("relative parameter divisor is zero"),
            Self::Clamp => v.clamp(
                a,
                b.filter(|&max| max >= a)
                    .ok_or("invalid relative parameter clamp")?,
            ),
        })
    }
}

#[derive(Clone, Deserialize)]
struct Step(Operation, f64, #[serde(default)] Option<f64>);
#[derive(Clone, Deserialize)]
#[serde(untagged)]
pub(crate) enum Parameter {
    Value(f64),
    Expression(Expression),
}
impl Default for Parameter {
    fn default() -> Self {
        Self::Value(0.)
    }
}
#[derive(Clone, Deserialize)]
pub(crate) struct Expression {
    field: String,
    #[serde(default)]
    steps: Vec<Step>,
}
#[derive(Default, Deserialize)]
#[serde(default, rename_all = "camelCase")]
struct Context {
    font_size: Option<f64>,
    canvas_height: Option<f64>,
    note_duration: Option<f64>,
    animation_duration: Option<f64>,
}
impl Parameter {
    fn resolve(&self, context: &Context) -> Result<f64, String> {
        let e = match self {
            Self::Value(value) => return Ok(*value),
            Self::Expression(expr) => expr,
        };
        let mut value = match e.field.as_str() {
            "Glyph.font_size" => context.font_size,
            "Canvas.height" => context.canvas_height,
            "Note.duration" => context.note_duration,
            "Animation.duration" => context.animation_duration,
            _ => return Err(format!("unknown relative parameter field {}", e.field)),
        }
        .ok_or_else(|| format!("requires {} at binding", e.field))?;
        for Step(op, a, b) in &e.steps {
            value = op.apply(value, *a, *b)?;
        }
        value
            .is_finite()
            .then_some(value)
            .ok_or_else(|| "geometry and animation values must be finite".into())
    }
    pub(crate) fn pixels(&self, size: f64, height: u32) -> Result<f64, String> {
        self.resolve(&Context {
            font_size: Some(size),
            canvas_height: Some(f64::from(height)),
            ..Default::default()
        })
    }
}

