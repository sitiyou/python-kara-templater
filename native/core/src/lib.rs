//! Shared scene compiler for desktop and WebAssembly hosts.
pub(crate) const DEFAULT_LYRIC_SIZE: f64 = 72.;

mod affine;
mod ass;
mod atlas;
mod bindings;
mod cells;
mod clips;
mod coverage;
mod cues;
mod document;
mod draws;
mod event_text;
mod font;
mod gradient;
mod highlights;
mod hook_index;
mod lyrics;
mod masks;
mod material;
mod motion_records;
mod motion_shader;
mod packed;
mod row_layout;
mod parameters;
mod particles;
mod path;
mod portable_scene;
mod records;
mod ruby_layout;
mod scanline;
mod scene;
mod shader;
mod shader_overlay;
mod source_records;
mod text_bounds;
mod timeline;
mod track_window;
mod tracks;
mod transitions;
mod unit_timing;
mod vertical;

// WebAssembly hosts allocate transient, aligned typed-array storage in
// module memory. Native callers lend their existing arrays directly.
#[cfg(target_arch = "wasm32")]
#[unsafe(no_mangle)]
pub extern "C" fn kara_alloc(length: usize) -> *mut f64 {
    Box::into_raw(vec![0.; length].into_boxed_slice()) as *mut f64
}

#[cfg(target_arch = "wasm32")]
#[unsafe(no_mangle)]
/// # Safety
/// ptr and length must identify the same live allocation from kara_alloc.
pub unsafe extern "C" fn kara_free(ptr: *mut f64, length: usize) {
    let buffer = std::ptr::slice_from_raw_parts_mut(ptr, length);
    drop(unsafe { Box::from_raw(buffer) });
}
