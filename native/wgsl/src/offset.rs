//! Extract the scalar expression graph used to measure a seekable WGSL offset.
use naga::valid::{Capabilities, ValidationFlags, Validator};
use naga::{
    BinaryOperator as B, Expression as E, Literal, MathFunction as M, Scalar, Statement, TypeInner,
    UnaryOperator, VectorSize,
};

pub fn instructions(source: &str, entry: &str) -> Result<String, String> {
    let module = naga::front::wgsl::parse_str(source).map_err(|e| e.emit_to_string(source))?;
    Validator::new(ValidationFlags::all(), Capabilities::empty())
        .validate(&module)
        .map_err(|e| e.emit_to_string(source))?;
    let (_, f) = module
        .functions
        .iter()
        .find(|(_, f)| f.name.as_deref() == Some(entry))
        .ok_or("missing offset function")?;
    let result = f.result.as_ref().ok_or("offset must return vec2<f32>")?;
    if module.types[result.ty].inner
        != (TypeInner::Vector {
            size: VectorSize::Bi,
            scalar: Scalar::F32,
        })
        || f.arguments.is_empty()
        || f.arguments
            .iter()
            .any(|a| module.types[a.ty].inner != TypeInner::Scalar(Scalar::F32))
    {
        return Err(
            "offset requires f32 progress, optional f32 parameters and a vec2<f32> result".into(),
        );
    }
    let mut ret = None;
    for s in f.body.iter() {
        match s {
            Statement::Emit(_) => (),
            Statement::Return { value: Some(v) } => ret = Some(*v),
            _ => {
                return Err(
                    "portable offsets support immutable scalar expressions and a single return"
                        .into(),
                );
            }
        }
    }
    let end = ret.ok_or("offset must return a vector")?;
    let mut out = format!("args {}\n", f.arguments.len());
    for (id, expression) in f.expressions.iter() {
        let op = match *expression {
            E::Literal(Literal::F32(x)) => format!("literal {x}"),
            E::FunctionArgument(i) => format!("arg {i}"),
            E::Unary {
                op: UnaryOperator::Negate,
                expr,
            } => format!("neg {}", expr.index()),
            E::Binary { op, left, right } => {
                let name = match op {
                    B::Add => "add",
                    B::Subtract => "sub",
                    B::Multiply => "mul",
                    B::Divide => "div",
                    _ => return Err(format!("unsupported offset operator {op:?}")),
                };
                format!("{name} {} {}", left.index(), right.index())
            }
            E::Math {
                fun,
                arg,
                arg1,
                arg2,
                ..
            } => {
                let name = match fun {
                    M::Sin => "sin",
                    M::Cos => "cos",
                    M::Abs => "abs",
                    M::Min => "min",
                    M::Max => "max",
                    M::Clamp => "clamp",
                    M::Floor => "floor",
                    M::Ceil => "ceil",
                    M::Sqrt => "sqrt",
                    M::Pow => "pow",
                    _ => return Err(format!("unsupported offset function {fun:?}")),
                };
                let args = [Some(arg), arg1, arg2]
                    .into_iter()
                    .flatten()
                    .map(|a| a.index().to_string())
                    .collect::<Vec<_>>();
                format!("{name} {}", args.join(" "))
            }
            E::Compose { ref components, .. } if id == end && components.len() == 2 => {
                format!("return {} {}", components[0].index(), components[1].index())
            }
            E::Splat { value, .. } if id == end => {
                format!("return {} {}", value.index(), value.index())
            }
            _ => {
                return Err(format!(
                    "offset expression {expression:?} is outside the portable scalar subset"
                ));
            }
        };
        out.push_str(&op);
        out.push('\n');
    }
    Ok(out)
}
