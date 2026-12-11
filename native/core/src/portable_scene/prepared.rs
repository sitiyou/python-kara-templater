//! Retain an expanded, font-independent scene for exports on multiple clocks.
use super::{
    compile, composition, response, shapes, with_scene_fonts, DrawFeatures, DrawIndex, Error,
    ExportOptions, Font, Output, Scene,
};
use std::slice;

pub struct Prepared {
    scene: Scene,
    pixels: Vec<u8>,
    index: DrawIndex,
}

/// # Safety
/// The inputs follow kara_export_draws. handle is writable and receives an
/// owned scene on success. Serialize access to it and release it with kara_free_scene.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_prepare_draws(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
    handle: *mut *mut Prepared,
) -> *mut u8 {
    unsafe { *handle = std::ptr::null_mut() };
    let caller_fonts = if count == 0 {
        &[][..]
    } else {
        unsafe { slice::from_raw_parts(faces, count) }
    };
    let input = unsafe { slice::from_raw_parts(ptr, len) };
    let result = with_scene_fonts(input, caller_fonts, |parsed, fonts| {
        let mut scene = composition::expand(parsed.source, fonts, parsed.shape_draws)?;
        super::finalize_window(&mut scene);
        shapes::resolve_text(&mut scene.draws, fonts).map_err(Error::Message)?;
        let times: Vec<_> = scene.draws.iter().map(|d| [d.first, d.stop]).collect();
        let index = DrawIndex {
            features: DrawFeatures::detect(&scene.draws),
            lifetimes: crate::scene::intervals::Index::new(&times)?,
        };
        let prepared = Prepared {
            scene,
            index,
            pixels: parsed.pixels.to_vec(),
        };
        unsafe { *handle = Box::into_raw(Box::new(prepared)) };
        Ok(vec![0])
    });
    response(result, unsafe { &mut *size })
}

/// # Safety
/// handle is a live, exclusively accessed prepared scene. options spans len
/// UTF-8 bytes. Returned Hook and resource bytes follow kara_export_draws.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_compile_prepared(
    options: *const u8,
    len: usize,
    size: *mut usize,
    handle: &Prepared,
    resources: u32,
) -> *mut u8 {
    let input = unsafe { slice::from_raw_parts(options, len) };
    let result = serde_json::from_slice::<ExportOptions>(input)
        .map_err(|e| Error::Message(e.to_string()))
        .and_then(|options| {
            let output = if resources != 0 {
                Output::Resources
            } else {
                Output::Hook(None)
            };
            compile(
                &handle.scene,
                &handle.pixels,
                &[],
                output,
                &options,
                Some(&handle.index),
            )
        });
    response(result, unsafe { &mut *size })
}

/// # Safety
/// handle is owned by the caller and no export is in progress.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_free_scene(handle: *mut Prepared) {
    drop(unsafe { Box::from_raw(handle) });
}
