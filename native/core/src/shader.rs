//! Assemble the continuous scene shader and package its two textures.
use std::{fmt::Write, io, slice, str, sync::OnceLock};

const TEMPLATE: &str = include_str!("scene.glsl");
const FEATURES: [&str; 9] = [
    "HAS_ANIMATED_COLORS",
    "HAS_GRADIENT",
    "HAS_FIXED_STROKE",
    "HAS_GROUP_CLIP",
    "HAS_MOTION",
    "HAS_COMPOSED",
    "HAS_BANDS",
    "HAS_BATCHES",
    "HAS_FRAGMENT_CLIP",
];
const SLOTS: [&str; 10] = [
    "MOTION_FUNCTIONS",
    "MATERIAL_FUNCTIONS",
    "SWEEP_COLOR",
    "MOTION_CASES",
    "PAINT_CASES",
    "APPLY_PAINT",
    "APPLY_MATERIALS",
    "TILESIZE",
    "TEXWIDTH",
    "KARA_CLOCK",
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
            int materialList=refAt((bandSlot>=0 ? refAt(plane+1) : p)+11);
            if(materialList>=0 && coverage>0.) {
                float opacity=a/coverage;
";
const MATERIAL_APPLY: &str = "                if(applyMaterials(materialList,local,screen,coverage,time,kind,";
const MATERIAL_RESULT: &str = "ink,opacity))
                    a=coverage*clamp(opacity,0.,1.);
            }
";
const MATERIAL_WIPE: &str = "                float wipeWeight=feather<0 ? 1. : (waiting ? 0. : (edgeDistance<item(feather+3) ? smoothstep(0.,1.,edgeDistance/item(feather+3)) : 1.));\n";

pub(super) fn assemble(flags: u32, parts: [&str; 5], fps: f64, material_feather: bool) -> String {
    static PLACEHOLDERS: OnceLock<Vec<(usize, usize, usize)>> = OnceLock::new();
    let placeholders = PLACEHOLDERS.get_or_init(|| {
        let mut matches = Vec::new();
        for (index, name) in FEATURES.into_iter().chain(SLOTS).enumerate() {
            matches.extend(
                TEMPLATE
                    .match_indices(name)
                    .map(|(start, _)| (start, start + name.len(), index)),
            );
        }
        matches.sort_unstable();
        matches
    });
    let [motion, material, sweep, cases, paints] = parts;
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
    let apply_materials = match (material.is_empty(), material_feather) {
        (true, _) => String::new(),
        (false, false) => format!("{APPLY_MATERIALS}{MATERIAL_APPLY}{MATERIAL_RESULT}"),
        (false, true) => format!(
            "{APPLY_MATERIALS}{MATERIAL_WIPE}{MATERIAL_APPLY}wipeWeight,{MATERIAL_RESULT}"
        ),
    };
    let slots = [
        [motion, ""],
        [material, sweep],
        [
            if sweep.is_empty() {
                ""
            } else {
                "ink=paintSweep(ink,before,phase,refAt(feather+4));"
            },
            "",
        ],
        [cases, ""],
        [paints, ""],
        [if paints.is_empty() { "" } else { APPLY_PAINT }, ""],
        [&apply_materials, ""],
        ["64", ""],
        ["2048", ""],
        [&clock, ""],
    ];
    let mut source = String::with_capacity(
        TEMPLATE.len() + slots.iter().flatten().map(|part| part.len()).sum::<usize>(),
    );
    let mut cursor = 0;
    for &(start, end, index) in placeholders {
        source.push_str(&TEMPLATE[cursor..start]);
        if index < FEATURES.len() {
            source.push(if flags & (1 << index) != 0 { '1' } else { '0' });
        } else {
            for part in slots[index - FEATURES.len()] {
                source.push_str(part);
            }
        }
        cursor = end;
    }
    source.push_str(&TEMPLATE[cursor..]);
    source
}

#[cfg(test)]
#[test]
fn shader_template_expands_only_its_own_placeholders() {
    let motion = "float KARA_CLOCK = 0.;\n";
    let material = "float custom_material = 0.;\n";
    let sweep = "float custom_sweep = 0.;\n";
    let source = assemble(0, [motion, material, sweep, "", ""], 60., false);
    assert!(source.contains(motion));
    assert!(source.contains(&format!("{material}{sweep}void applyPaint")));
    assert!(source
        .contains("float time = PTS >= 0. ? PTS : item(1) + float(frame-1)/6.000000000000e+01;"));
    assert!(source.contains("ink=paintSweep(ink,before,phase,refAt(feather+4));"));
    assert!(!source.contains("HAS_MOTION"));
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
