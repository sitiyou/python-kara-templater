use std::{env, fs, path::PathBuf};

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=shaders/scene_textures.wgsl");
    println!("cargo:rerun-if-changed=shaders/stipple.wgsl");
    let stipple = concat!(
        include_str!("shaders/scene_textures.wgsl"),
        "\n",
        include_str!("shaders/stipple.wgsl")
    );
    let glsl = kara_wgsl::translate_renderer(stipple, "kara_effect_stipple", "swarm")
        .unwrap_or_else(|error| panic!("could not compile stipple WGSL: {error}"));
    let output = PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("stipple.glsl");
    fs::write(output, glsl).expect("write compiled stipple GLSL");

    if env::var("CARGO_CFG_TARGET_ARCH").as_deref() == Ok("wasm32")
        && env::var("PROFILE").as_deref() == Ok("release")
    {
        // Release builds strip debug info, so shortening relocated operands is safe.
        println!("cargo:rustc-link-arg-cdylib=--compress-relocations");
    }
}
