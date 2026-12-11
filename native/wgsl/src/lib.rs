mod offset;

use naga::back::glsl::{Options, PipelineOptions, Version, Writer};
use naga::valid::{Capabilities, ShaderStages, ValidationFlags, Validator};
use naga::{ImageClass, ImageDimension, Module, ScalarKind, ShaderStage, TypeInner};
use std::collections::BTreeMap;

const FRAGMENT: &str = "kara_compile_fragment";
const EFFECT: &str = "kara_compile_paint";
const CONTEXT: &str = "KaraPaintContext";

#[derive(Clone, Copy)]
enum Resources {
    Arguments,
    SceneTextures,
}

impl Resources {
    fn validate(self, module: &Module) -> Result<(), String> {
        if !module.overrides.is_empty() {
            return Err("shader libraries may not declare overrides".into());
        }
        for (_, global) in module.global_variables.iter() {
            if matches!(self, Self::Arguments) {
                return Err(
                    "effect modules receive resources and parameters through their arguments"
                        .into(),
                );
            }
            let binding = global.binding.as_ref().map(|b| (b.group, b.binding));
            let ty = &module.types[global.ty].inner;
            match (binding, ty) {
                (
                    Some((0, 0 | 1)),
                    TypeInner::Image {
                        dim: ImageDimension::D2,
                        arrayed: false,
                        class:
                            ImageClass::Sampled {
                                kind: ScalarKind::Float,
                                multi: false,
                            },
                    },
                )
                | (Some((0, 2)), TypeInner::Sampler { comparison: false }) => {}
                _ => {
                    return Err(
                        "renderer modules may only read the scene data and mask textures".into(),
                    );
                }
            }
        }
        Ok(())
    }
}

fn compile(
    source: &str,
    namespace: &str,
    entry: &str,
    resources: Resources,
) -> Result<String, String> {
    let mut module =
        naga::front::wgsl::parse_str(source).map_err(|err| err.emit_to_string(source))?;
    if module.entry_points.len() != 1 || module.entry_points[0].name != FRAGMENT {
        return Err("effect modules may only declare ordinary functions".into());
    }
    resources.validate(&module)?;
    let effect = module
        .functions
        .iter()
        .find_map(|(handle, f)| (f.name.as_deref() == Some(entry)).then_some(handle))
        .ok_or("missing generated material function")?;
    let info = Validator::new(ValidationFlags::all(), Capabilities::empty())
        .validate(&module)
        .map_err(|err| err.emit_to_string(source))?;
    if info[effect].may_kill
        || !info[effect]
            .available_stages
            .contains(ShaderStages::COMPUTE)
    {
        return Err("material functions may not discard pixels or use fragment derivatives".into());
    }

    for (_, f) in module.functions.iter_mut() {
        if let Some(name) = f.name.as_mut() {
            *name = format!("{namespace}_{name}");
        }
    }
    for (_, c) in module.constants.iter_mut() {
        if let Some(name) = c.name.as_mut() {
            *name = format!("{namespace}_{name}");
        }
    }
    let structs: Vec<_> = module
        .types
        .iter()
        .filter(|(_, ty)| matches!(ty.inner, TypeInner::Struct { .. }))
        .map(|(handle, ty)| (handle, ty.clone()))
        .collect();
    for (handle, mut ty) in structs {
        ty.name = Some(match ty.name {
            Some(name) => format!("{namespace}_{name}"),
            None => format!("{namespace}_type_{}", handle.index()),
        });
        module.types.replace(handle, ty);
    }

    let mut generated = String::new();
    let reflection = Writer::new(
        &mut generated,
        &module,
        &info,
        &Options {
            version: Version::new_gles(300),
            ..Options::default()
        },
        &PipelineOptions {
            shader_stage: ShaderStage::Fragment,
            entry_point: FRAGMENT.into(),
            multiview: None,
        },
        Default::default(),
    )
    .and_then(|mut writer| writer.write())
    .map_err(|err| err.to_string())?;

    // Link only the reflected scene resources. The host owns both sampler uniforms.
    let textures = reflection
        .texture_mapping
        .iter()
        .map(|(name, mapping)| {
            let binding = module.global_variables[mapping.texture]
                .binding
                .as_ref()
                .map(|b| (b.group, b.binding));
            let sampler = mapping.sampler.map(|handle| {
                module.global_variables[handle]
                    .binding
                    .as_ref()
                    .map(|b| (b.group, b.binding))
            });
            let host = match (binding, sampler) {
                (Some((0, 0)), None) => "KARADATA",
                (Some((0, 1)), None | Some(Some((0, 2)))) => "KARAMASK",
                _ => return Err("invalid renderer texture or sampler combination".to_owned()),
            };
            Ok((name.as_str(), host))
        })
        .collect::<Result<BTreeMap<_, _>, _>>()?;

    // The renderer owns the stage and framebuffer. Retain only the library
    // body from Naga's validated fragment entry and its ordinary functions.
    let body = generated
        .split_once("\nvoid main() {")
        .map(|(body, _)| body)
        .ok_or("unexpected GLSL fragment entry from Naga")?;
    if !body.contains(&format!(" {namespace}_{entry}("))
        || (entry == EFFECT && !body.contains(&format!("struct {namespace}_{CONTEXT} ")))
    {
        return Err("unexpected material interface in generated GLSL".into());
    }
    let mut library = String::new();
    for line in body.lines() {
        let uniform = line
            .strip_prefix("uniform highp sampler2D ")
            .or_else(|| line.strip_prefix("uniform sampler2D "))
            .and_then(|name| name.strip_suffix(';'));
        if uniform.is_some_and(|name| textures.contains_key(name)) {
            continue;
        }
        match line {
            "#version 300 es"
            | "precision highp float;"
            | "precision highp int;"
            | "layout(location = 0) out vec4 _fs2p_location0;" => continue,
            _ if line.starts_with('#')
                || line.starts_with("layout(")
                || line.starts_with("uniform ") =>
            {
                return Err(format!("unsupported GLSL stage declaration: {line}"));
            }
            _ => {}
        }
        library.push_str(line);
        library.push('\n');
    }
    for (name, binding) in textures {
        library = replace_identifier(&library, name, binding);
    }
    // Naga's math compatibility helpers are local to each generated module.
    for helper in ["naga_modf", "naga_frexp"] {
        library = library.replace(&format!("{helper}("), &format!("{namespace}_{helper}("));
    }
    Ok(library)
}

fn replace_identifier(source: &str, name: &str, replacement: &str) -> String {
    let mut result = String::with_capacity(source.len());
    let mut start = 0;
    let ident = |c: char| c == '_' || c.is_ascii_alphanumeric();
    for (index, _) in source.match_indices(name) {
        let end = index + name.len();
        if source[..index].chars().next_back().is_some_and(ident)
            || source[end..].chars().next().is_some_and(ident)
        {
            continue;
        }
        result.push_str(&source[start..index]);
        result.push_str(replacement);
        start = end;
    }
    result.push_str(&source[start..]);
    result
}

fn validate_namespace(namespace: &str) -> Result<(), String> {
    if !namespace.starts_with("kara_effect_")
        || !namespace
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
    {
        return Err("invalid shader namespace".into());
    }
    Ok(())
}

/// Compile a built-in fragment library with the renderer's read-only textures.
pub fn translate_renderer(source: &str, namespace: &str, entry: &str) -> Result<String, String> {
    validate_namespace(namespace)?;
    compile(source, namespace, entry, Resources::SceneTextures)
}

pub fn translate(source: &str, namespace: &str, entry: &str) -> Result<String, String> {
    if namespace == "--offset-ir" {
        return offset::instructions(source, entry);
    }
    validate_namespace(namespace)?;
    compile(source, namespace, entry, Resources::Arguments)
}

#[cfg(test)]
mod tests {
    use super::{translate, translate_renderer};

    const SCENE_TEXTURES: &str = r#"
@group(0) @binding(0) var records: texture_2d<f32>;
@group(0) @binding(1) var atlas: texture_2d<f32>;
@group(0) @binding(2) var atlas_sampler: sampler;
fn paint() -> vec4f {
    return textureLoad(records, vec2i(0), 0) + textureSampleLevel(atlas, atlas_sampler, vec2f(0.5), 0.0);
}
@fragment fn kara_compile_fragment() -> @location(0) vec4f {
    return paint();
}
"#;

    #[test]
    fn builtin_scene_bindings_link_to_the_host_samplers() {
        let glsl = translate_renderer(SCENE_TEXTURES, "kara_effect_test", "paint").unwrap();
        assert!(glsl.contains("texelFetch(KARADATA,"));
        assert!(glsl.contains("textureLod(KARAMASK,"));
        assert!(!glsl.contains("uniform "));
    }

    #[test]
    fn author_effects_use_arguments_for_resources() {
        let error = translate(SCENE_TEXTURES, "kara_effect_test", "paint").unwrap_err();
        assert!(error.contains("through their arguments"));
    }

    #[test]
    fn builtin_scene_bindings_reject_unmapped_resources() {
        let source = SCENE_TEXTURES.replace("@binding(1)", "@binding(4)");
        let error = translate_renderer(&source, "kara_effect_test", "paint").unwrap_err();
        assert!(error.contains("scene data and mask textures"));
    }
}
