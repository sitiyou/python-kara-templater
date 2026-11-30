//! Assemble the continuous scene shader and package its two textures.
use std::{fmt::Write, io, slice, str};

const TEMPLATE: &str = include_str!("scene.glsl");
const FEATURES: [&str; 8] = [
    "HAS_ANIMATED_COLORS",
    "HAS_GRADIENT",
    "HAS_FIXED_STROKE",
    "HAS_GROUP_CLIP",
    "HAS_MOTION",
    "HAS_COMPOSED",
    "HAS_BANDS",
    "HAS_BATCHES",
];
const APPLY_PAINT: &str = "
            int paint=refAt(p+8);
            if(paint>=0) {
                float opacity=alpha*item(p+3);
                applyPaint(paint,screen,local,coverage,time,ink,opacity,pen);
                a=coverage*clamp(opacity,0.,1.);
            }
        ";
const APPLY_MATERIALS: &str = "
            int materialList=refAt(p+11);
            if(materialList>=0 && coverage>0.) {
                float opacity=a/coverage;
                applyMaterials(materialList,local,screen,coverage,time,kind,ink,opacity);
                a=coverage*clamp(opacity,0.,1.);
            }
";

pub(super) fn assemble(flags: u32, parts: [&str; 5], fps: f64) -> String {
    let [motion, material, sweep, cases, paints] = parts;
    let mut source = TEMPLATE.to_owned();
    for (bit, name) in FEATURES.iter().enumerate() {
        source = source.replace(name, if flags & (1 << bit) != 0 { "1" } else { "0" });
    }
    let mut clock = "PTS >= 0. ? PTS : ".to_owned();
    if fps == 0. {
        clock.push_str("-1.");
    } else {
        let rate = format!("{fps:.12e}");
        let (mantissa, exp) = rate.split_once('e').unwrap();
        write!(
            clock,
            "item(1) + float(frame-1)/{mantissa}e{:+03}",
            exp.parse::<i32>().unwrap()
        )
        .unwrap();
    }
    source
        .replace("MOTION_FUNCTIONS", motion)
        .replace("MATERIAL_FUNCTIONS", &format!("{material}{sweep}"))
        .replace(
            "SWEEP_COLOR",
            if sweep.is_empty() {
                ""
            } else {
                "ink=paintSweep(ink,before,phase,refAt(feather+4));"
            },
        )
        .replace("MOTION_CASES", cases)
        .replace("PAINT_CASES", paints)
        .replace(
            "APPLY_PAINT",
            if paints.is_empty() { "" } else { APPLY_PAINT },
        )
        .replace(
            "APPLY_MATERIALS",
            if material.is_empty() {
                ""
            } else {
                APPLY_MATERIALS
            },
        )
        .replace("TILESIZE", "64")
        .replace("TEXWIDTH", "2048")
        .replace("KARA_CLOCK", &clock)
}

pub(super) fn strings<const N: usize>(mut payload: &[u8]) -> Option<[&str; N]> {
    let mut parts = [""; N];
    for part in &mut parts {
        let (bytes, rest) = payload.split_at_checked(4)?;
        let size = u32::from_le_bytes(bytes.try_into().ok()?) as usize;
        let (text, rest) = rest.split_at_checked(size)?;
        *part = str::from_utf8(text).ok()?;
        payload = rest;
    }
    payload.is_empty().then_some(parts)
}

/// # Safety
/// Payload contains length-prefixed module, namespace and entry strings.
/// The first result byte is zero on success and one for WGSL diagnostics.
/// Release the returned buffer with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_translate(
    ptr: *const u8,
    len: usize,
    out_len: *mut usize,
) -> *mut u8 {
    let result = strings(slice::from_raw_parts(ptr, len))
        .ok_or_else(|| "invalid WGSL compiler input".to_owned())
        .and_then(|[source, namespace, entry]| kara_wgsl::translate(source, namespace, entry));
    text_response(result, &mut *out_len)
}

pub(super) fn text_response(result: Result<String, String>, out_len: &mut usize) -> *mut u8 {
    let (status, text) = match result {
        Ok(s) => (0, s),
        Err(s) => (1, s),
    };
    let mut bytes = Vec::with_capacity(1 + text.len());
    bytes.push(status);
    bytes.extend(text.as_bytes());
    *out_len = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

/// # Safety
/// Payload contains five length-prefixed UTF-8 strings. On success, free
/// the returned bytes using kara_free_bytes and the reported length.
#[no_mangle]
pub unsafe extern "C" fn kara_shader(
    flags: u32,
    fps: f64,
    ptr: *const u8,
    len: usize,
    out_len: *mut usize,
) -> *mut u8 {
    *out_len = 0;
    if !fps.is_finite() || fps < 0. {
        return std::ptr::null_mut();
    }
    let Some(parts) = strings(slice::from_raw_parts(ptr, len)) else {
        return std::ptr::null_mut();
    };
    let bytes = assemble(flags, parts, fps).into_bytes().into_boxed_slice();
    *out_len = bytes.len();
    Box::into_raw(bytes) as *mut u8
}

struct Texture {
    header: String,
    bytes: usize,
}

impl Texture {
    fn new(mask: bool, length: usize) -> Option<Self> {
        let (name, fmt, filter, stride) = if mask {
            ("KARAMASK", "r8", "LINEAR", 2048)
        } else {
            ("KARADATA", "rgba32f", "NEAREST", 2048 * 16)
        };
        let rows = length.div_ceil(stride).max(1);
        if rows > 8192 {
            return None;
        }
        Some(Self {
            header: format!(
                "//!TEXTURE {name}\n//!SIZE 2048 {rows}\n//!FORMAT {fmt}\n//!FILTER {filter}\n"
            ),
            bytes: rows * stride,
        })
    }
    fn size(&self) -> usize {
        self.header.len() + self.bytes * 2 + 2
    }
    fn write(&self, raw: &[u8], out: &mut impl io::Write) -> io::Result<()> {
        out.write_all(self.header.as_bytes())?;
        const HEX_PAIR: [[u8; 2]; 256] = {
            const HEX: &[u8; 16] = b"0123456789abcdef";
            let mut table = [[0u8; 2]; 256];
            let mut i = 0;
            while i < 256 {
                table[i] = [HEX[i >> 4], HEX[i & 15]];
                i += 1;
            }
            table
        };
        let mut buf = vec![0u8; 256 * 1024];
        for chunk in raw.chunks(buf.len() / 2) {
            let mut dst = 0;
            for &byte in chunk {
                let pair = HEX_PAIR[byte as usize];
                buf[dst] = pair[0];
                buf[dst + 1] = pair[1];
                dst += 2;
            }
            out.write_all(&buf[..dst])?;
        }
        let mut padding = (self.bytes - raw.len()) * 2;
        if padding > 0 {
            let fill = padding.min(buf.len());
            buf[..fill].fill(b'0');
            while padding > 0 {
                let n = padding.min(fill);
                out.write_all(&buf[..n])?;
                padding -= n;
            }
        }
        out.write_all(b"\n\n")
    }
}

struct Package<'a> {
    mask: (Texture, &'a [u8]),
    data: (Texture, &'a [u8]),
    shader: &'a [u8],
}

impl Package<'_> {
    fn write(&self, mut out: impl io::Write) -> io::Result<()> {
        self.mask.0.write(self.mask.1, &mut out)?;
        self.data.0.write(self.data.1, &mut out)?;
        out.write_all(self.shader)
    }
}

pub(super) mod resources;

pub(super) enum PackageError {
    Texture(&'static str),
    ByteLimit,
    Write,
    Io(io::Error),
}

// The first byte belongs to the native/Wasm result envelope.
pub(super) fn package_reply(
    mask: &[u8],
    data: &[u8],
    shader: &[u8],
    limit: usize,
    file: Option<std::fs::File>,
) -> Result<Vec<u8>, PackageError> {
    let a = Texture::new(true, mask.len())
        .ok_or(PackageError::Texture("mask exceeds texture capacity"))?;
    let b = Texture::new(false, data.len())
        .ok_or(PackageError::Texture("records exceed texture capacity"))?;
    let required = (a.size() + b.size())
        .checked_add(shader.len())
        .filter(|n| *n <= limit)
        .ok_or(PackageError::ByteLimit)?;
    let package = Package {
        mask: (a, mask),
        data: (b, data),
        shader,
    };
    if let Some(file) = file {
        package.write(file).map_err(PackageError::Io)?;
        return Ok(vec![0]);
    }
    let mut out = Vec::with_capacity(required + 1);
    out.push(0);
    package.write(&mut out).map_err(|_| PackageError::Write)?;
    Ok(out)
}

unsafe fn bytes<'a>(ptr: *const u8, len: usize) -> &'a [u8] {
    if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, len)
    }
}

/// # Safety
/// A null output queries the required byte count and does not access inputs.
/// Otherwise mask, data, shader and output span their supplied lengths. Empty
/// inputs may be null. Input buffers must not alias the output.
#[no_mangle]
pub unsafe extern "C" fn kara_encode_hook(
    mask: *const u8,
    m: usize,
    data: *const u8,
    d: usize,
    shader: *const u8,
    s: usize,
    out: *mut u8,
    capacity: usize,
) -> usize {
    let (Some(a), Some(b)) = (Texture::new(true, m), Texture::new(false, d)) else {
        return 0;
    };
    let Some(required) = (a.size() + b.size()).checked_add(s) else {
        return 0;
    };
    if out.is_null() {
        return required;
    }
    if capacity < required {
        return 0;
    }
    let pkg = Package {
        mask: (a, bytes(mask, m)),
        data: (b, bytes(data, d)),
        shader: bytes(shader, s),
    };
    if pkg.write(slice::from_raw_parts_mut(out, required)).is_err() {
        return 0;
    }
    required
}

/// # Safety
/// handle identifies a live OS file descriptor (Unix) or HANDLE (Windows).
/// Input buffers remain readable for the duration of the call. Returns a
/// system error number on write failure. Ownership stays with the caller.
#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn kara_write_hook(
    handle: usize,
    mask: *const u8,
    m: usize,
    data: *const u8,
    d: usize,
    shader: *const u8,
    s: usize,
) -> i32 {
    let file = duplicate_file(handle);
    let (Some(a), Some(b)) = (Texture::new(true, m), Texture::new(false, d)) else {
        return -1;
    };
    let pkg = Package {
        mask: (a, bytes(mask, m)),
        data: (b, bytes(data, d)),
        shader: bytes(shader, s),
    };
    file.and_then(|owned| pkg.write(owned))
        .err()
        .map_or(0, |err| err.raw_os_error().unwrap_or(-1))
}

/// # Safety
/// The borrowed OS descriptor must refer to an open file throughout this call.
#[cfg(not(target_arch = "wasm32"))]
pub(super) unsafe fn duplicate_file(handle: usize) -> io::Result<std::fs::File> {
    #[cfg(unix)]
    let owned = std::os::fd::BorrowedFd::borrow_raw(handle as i32).try_clone_to_owned()?;
    #[cfg(windows)]
    let owned =
        std::os::windows::io::BorrowedHandle::borrow_raw(handle as *mut _).try_clone_to_owned()?;
    Ok(owned.into())
}
