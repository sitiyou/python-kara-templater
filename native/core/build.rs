fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var("CARGO_CFG_TARGET_ARCH").as_deref() == Ok("wasm32")
        && std::env::var("PROFILE").as_deref() == Ok("release")
    {
        // Release builds strip debug info, so shortening relocated operands is safe.
        println!("cargo:rustc-link-arg-cdylib=--compress-relocations");
    }
}
