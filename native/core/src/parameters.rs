//! Evaluate relative lengths and durations at the target's actual font, canvas and clock.
use serde::Deserialize;
use std::slice;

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
/// # Safety
/// ptr holds len JSON bytes. Free the result with kara_free_bytes using size.
#[no_mangle]
pub unsafe extern "C" fn kara_parameter(ptr: *const u8, len: usize, size: *mut usize) -> *mut u8 {
    #[derive(Deserialize)]
    struct Request {
        value: Parameter,
        context: Context,
    }
    let result = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| r.value.resolve(&r.context));
    crate::ass::response(result, &mut *size)
}

/// # Safety
/// bytes spans complete little-endian (operation, operand, clamp maximum) records.
#[no_mangle]
pub unsafe extern "C" fn kara_parameter_steps(mut value: f64, bytes: *const u8, len: usize) -> f64 {
    let mut reader = crate::hook_index::Reader(slice::from_raw_parts(bytes, len));
    while !reader.0.is_empty() {
        let (Ok(op), Ok(a), Ok(b)) = (reader.u32(), reader.time(), reader.time()) else {
            return f64::NAN;
        };
        let Some(operation) = [
            Operation::Add,
            Operation::Multiply,
            Operation::Divide,
            Operation::Clamp,
        ]
        .get(op as usize) else {
            return f64::NAN;
        };
        let Ok(next) = operation.apply(value, a, Some(b)) else {
            return f64::NAN;
        };
        value = next;
    }
    value
}
