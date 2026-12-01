//! Retain an expanded, font-independent scene for exports on multiple clocks.
use super::{
    compile, composition, fonts::ResolvedPool, parse_scene, response, shapes, DrawFeatures,
    DrawIndex, Error, ExportOptions, Font, Output, Scene,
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
#[no_mangle]
pub unsafe extern "C" fn kara_prepare_draws(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    faces: *const &Font,
    count: usize,
    handle: *mut *mut Prepared,
) -> *mut u8 {
    *handle = std::ptr::null_mut();
    let caller_fonts = if count == 0 {
        &[][..]
    } else {
        slice::from_raw_parts(faces, count)
    };
    let result = (|| {
        let mut parsed = parse_scene(slice::from_raw_parts(ptr, len))?;
        let mut pool = ResolvedPool::new(caller_fonts.len());
        pool.resolve_scene(&mut parsed.source)?;
        let resolved_owned = pool.parse_fonts()?;
        let mut all_fonts: Vec<&Font> =
            Vec::with_capacity(caller_fonts.len() + resolved_owned.len());
        all_fonts.extend_from_slice(caller_fonts);
        all_fonts.extend(resolved_owned.iter());
        let mut scene = composition::expand(parsed.source, &all_fonts, parsed.shape_draws)?;
        super::finalize_window(&mut scene);
        shapes::resolve_text(&mut scene.draws, &all_fonts).map_err(Error::Message)?;
        let times: Vec<_> = scene.draws.iter().map(|d| [d.first, d.stop]).collect();
        let index = DrawIndex {
            features: DrawFeatures::detect(&scene.draws),
            lifetimes: crate::scene::intervals::Index::new(&times)?,
        };
        *handle = Box::into_raw(Box::new(Prepared {
            scene,
            index,
            pixels: parsed.pixels.to_vec(),
        }));
        Ok(vec![0])
    })();
    response(result, &mut *size)
}

/// # Safety
/// handle is a live, exclusively accessed prepared scene. options spans len
/// UTF-8 bytes. Returned Hook and resource bytes follow kara_export_draws.
#[no_mangle]
pub unsafe extern "C" fn kara_compile_prepared(
    options: *const u8,
    len: usize,
    size: *mut usize,
    handle: &Prepared,
    resources: u32,
) -> *mut u8 {
    let result = serde_json::from_slice::<ExportOptions>(slice::from_raw_parts(options, len))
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
    response(result, &mut *size)
}

/// # Safety
/// handle is owned by the caller and no export is in progress.
#[no_mangle]
pub unsafe extern "C" fn kara_free_scene(handle: *mut Prepared) {
    drop(Box::from_raw(handle));
}
