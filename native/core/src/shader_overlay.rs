//! Optional occupied-region uniforms for native-resolution transparent hosts.
use std::fmt::Write;

pub(super) fn assemble(
    source: &str,
    tiles: &[u8],
    width: u32,
    height: u32,
) -> Result<String, String> {
    let cols = width.div_ceil(64);
    if width == 0
        || height == 0
        || (u64::from(cols) * u64::from(height.div_ceil(64)) * 4) != tiles.len() as u64
    {
        return Err("invalid overlay tile directory".into());
    }
    let (mut left, mut top, mut right, mut bottom) = (cols, height.div_ceil(64), 0, 0);
    for (i, record) in tiles.chunks_exact(4).enumerate() {
        if f32::from_le_bytes(record.try_into().unwrap()) >= 0. {
            let (x, y) = (i as u32 % cols, i as u32 / cols);
            left = left.min(x);
            top = top.min(y);
            right = right.max(x + 1);
            bottom = bottom.max(y + 1);
        }
    }
    if right == 0 || (left == 0 && top == 0 && right == cols && bottom == height.div_ceil(64)) {
        return Ok(source.into());
    }
    let fraction = |n: u32, d: u32| (f64::from(n) * 64. / f64::from(d)).min(1.);
    let mut result = String::new();
    for (name, value) in [
        ("LEFT", fraction(left, width)),
        ("TOP", fraction(top, height)),
        ("RIGHT", fraction(right, width)),
        ("BOTTOM", fraction(bottom, height)),
        ("CANVAS_W", 0.),
        ("CANVAS_H", 0.),
    ] {
        writeln!(
            result,
            "//!PARAM OVERLAY_{name}\n//!TYPE DYNAMIC float\n{value:.12}\n"
        )
        .unwrap();
    }
    result.push_str(&source.replace(
        "return karaSceneAt(HOOKED_tex(HOOKED_pos), HOOKED_pos, time);",
        r#"vec2 uv = HOOKED_pos;
    vec2 canvas = vec2(OVERLAY_CANVAS_W, OVERLAY_CANVAS_H);
    if (canvas.x > 0. && canvas.y > 0.) {
        vec2 origin = round(vec2(OVERLAY_LEFT, OVERLAY_TOP) * canvas);
        uv = (origin + floor(uv * HOOKED_size) + 0.5) / canvas;
    }
    return karaSceneAt(HOOKED_tex(HOOKED_pos), uv, time);"#,
    ));
    Ok(result)
}

/// # Safety
/// Input is little-endian canvas dimensions, directory byte count, tile floats and UTF-8 shader.
#[no_mangle]
pub unsafe extern "C" fn kara_overlay_shader(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let mut input = crate::hook_index::Reader(std::slice::from_raw_parts(ptr, len));
    let result = (|| {
        let (width, height, n) = (input.u32()?, input.u32()?, input.u32()?);
        let tiles = input.take(n as usize)?;
        let source = std::str::from_utf8(input.0).map_err(|_| "invalid overlay shader")?;
        assemble(source, tiles, width, height)
    })();
    crate::shader::text_response(result, &mut *out)
}
