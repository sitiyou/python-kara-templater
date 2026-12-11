// The Hook and WebGL preview bind these resources to the scene textures.
@group(0) @binding(0) var scene_data: texture_2d<f32>;
@group(0) @binding(1) var mask_atlas: texture_2d<f32>;
@group(0) @binding(2) var mask_sampler: sampler;

fn item(offset: i32) -> f32 {
    let texel = u32(offset) >> 2u;
    let width = textureDimensions(scene_data).x;
    return textureLoad(scene_data, vec2u(texel % width, texel / width), 0)[u32(offset) & 3u];
}

fn ref_at(offset: i32) -> i32 {
    return i32(item(offset));
}

fn pair_at(offset: i32) -> vec2f {
    return vec2f(item(offset), item(offset + 1));
}

fn color_at(offset: i32) -> vec4f {
    return vec4f(item(offset), item(offset + 1), item(offset + 2), item(offset + 3));
}

fn mask_uv_scale() -> vec2f {
    return 1.0 / vec2f(textureDimensions(mask_atlas));
}

fn mask_coverage(uv: vec2f) -> f32 {
    return textureSampleLevel(mask_atlas, mask_sampler, uv, 0.0).r;
}
