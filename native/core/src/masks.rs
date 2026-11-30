//! Compose grayscale glyph planes in painter order, including antialiased
//! extrusion and fractional box blurs. Filtering follows Pillow's 8-bit
//! arithmetic (MIT-CMU; see vendor/runtime-licenses/core/LICENSES.txt).
use std::slice;

#[derive(Clone, Copy)]
pub(super) struct Size {
    pub w: usize,
    pub h: usize,
}
#[derive(Clone, Copy)]
struct Rect {
    x: usize,
    y: usize,
    r: usize,
    b: usize,
}

fn bounds(mask: &[u8], size: Size) -> Option<Rect> {
    let mut rect = Rect {
        x: size.w,
        y: size.h,
        r: 0,
        b: 0,
    };
    for (y, row) in mask.chunks_exact(size.w).enumerate() {
        if let Some(x) = row.iter().position(|&v| v != 0) {
            rect.y = rect.y.min(y);
            rect.b = y + 1;
            rect.x = rect.x.min(x);
            rect.r = rect.r.max(row.iter().rposition(|&v| v != 0).unwrap() + 1);
        }
    }
    (rect.b != 0).then_some(rect)
}

struct Blur {
    radius: usize,
    inner: u32,
    outer: u32,
}
impl Blur {
    fn new(sigma: f32) -> Self {
        let variance = sigma * sigma / 3.;
        let len = (12. * f64::from(variance) + 1.).sqrt() as f32;
        let r = ((len - 1.) / 2.).floor();
        let f = (2. * r + 1.) * (r * (r + 1.) - 3. * variance)
            / (6. * (variance - (r + 1.) * (r + 1.)));
        let float_radius = r + f;
        let radius = float_radius as usize;
        let inner = ((1u32 << 24) as f32 / (2. * float_radius + 1.)) as u32;
        let outer = ((1u32 << 24) - (2 * radius as u32 + 1) * inner) / 2;
        Self {
            radius,
            inner,
            outer,
        }
    }
    fn line(&self, input: &[u8], output: &mut [u8]) {
        let last = input.len() - 1;
        let (r, inner, outer) = (self.radius, self.inner, self.outer);
        let mut sum = (r + 1) as u32 * u32::from(input[0]);
        for j in 1..=r {
            sum += u32::from(input[j.min(last)]);
        }
        for (i, pixel) in output.iter_mut().enumerate() {
            let left = u32::from(input[i.saturating_sub(r + 1)]);
            let right = u32::from(input[(i + r + 1).min(last)]);
            *pixel = ((sum * inner + (left + right) * outer + (1 << 23)) >> 24) as u8;
            sum = sum + right - u32::from(input[i.saturating_sub(r)]);
        }
    }
    fn apply(&self, input: &[u8], size: Size) -> Vec<u8> {
        let mut a = input.to_vec();
        let mut b = vec![0; input.len()];
        for _ in 0..3 {
            for (row, out) in a.chunks_exact(size.w).zip(b.chunks_exact_mut(size.w)) {
                self.line(row, out);
            }
            std::mem::swap(&mut a, &mut b);
        }
        for y in 0..size.h {
            for x in 0..size.w {
                b[x * size.h + y] = a[y * size.w + x];
            }
        }
        for _ in 0..3 {
            for (row, out) in b.chunks_exact(size.h).zip(a.chunks_exact_mut(size.h)) {
                self.line(row, out);
            }
            std::mem::swap(&mut a, &mut b);
        }
        for x in 0..size.w {
            for y in 0..size.h {
                a[y * size.w + x] = b[x * size.h + y];
            }
        }
        a
    }
}

fn sweep(mask: &[u8], size: Size, offset: [f64; 2], shaded: bool) -> (Vec<u8>, Option<Vec<u8>>) {
    let mut side = mask.to_vec();
    let mut depth = shaded.then(|| vec![0u8; mask.len()]);
    let Some(rect) = bounds(mask, size) else {
        return (side, depth);
    };
    let steps = offset[0].abs().max(offset[1].abs()).ceil() as usize;
    // Sample the original silhouette in its one-texel transparent frame.
    let (left, top) = (rect.x as i64 - 1, rect.y as i64 - 1);
    let (w, h) = (rect.r - rect.x + 2, rect.b - rect.y + 2);
    let sample = |x: i64, y: i64| {
        if x < 0 || x >= size.w as i64 || y < 0 || y >= size.h as i64 {
            0.
        } else {
            f64::from(mask[y as usize * size.w + x as usize])
        }
    };
    for step in 1..=steps {
        let p = step as f64 / steps as f64;
        let [dx, dy] = offset.map(|d| d * p);
        let (ix, iy) = (dx.floor() as i64, dy.floor() as i64);
        let (tx, ty) = (ix as f64 - dx, iy as f64 - dy);
        let distance = step as f64 - 0.5;
        for y in 0..h {
            let dest_y = top + y as i64 + iy;
            if !(0..size.h as i64).contains(&dest_y) {
                continue;
            }
            let sy = (y as f64 + 0.5 + ty) - 0.5;
            let y0 = sy.floor() as i64;
            let fy = sy - y0 as f64;
            for x in 0..w {
                let dest_x = left + x as i64 + ix;
                if !(0..size.w as i64).contains(&dest_x) {
                    continue;
                }
                let sx = (x as f64 + 0.5 + tx) - 0.5;
                let x0 = sx.floor() as i64;
                let fx = sx - x0 as f64;
                let lerp = |a: f64, b: f64, t: f64| a + (b - a) * t;
                let row = |v: i64| {
                    lerp(
                        sample(left + x0, top + v),
                        sample(left + x0 + 1, top + v),
                        fx,
                    )
                };
                let v = lerp(row(y0), row(y0 + 1), fy) as u8;
                let i = dest_y as usize * size.w + dest_x as usize;
                if v > side[i] {
                    if let Some(ref mut depth) = depth {
                        depth[i] = depth[i].saturating_add(
                            (f64::from(v - side[i]) * distance / steps as f64).round_ties_even()
                                as u8,
                        );
                    }
                    side[i] = v;
                }
            }
        }
    }
    for (i, v) in side.iter_mut().enumerate() {
        let face = u32::from(mask[i]);
        let extra = u32::from(*v) - face;
        if let Some(ref mut depth) = depth {
            depth[i] = if extra == 0 {
                0
            } else {
                (255. * f64::from(depth[i]) / f64::from(extra)).round_ties_even() as u8
            };
        }
        *v = if extra > 0 && face > 0 {
            ((extra * 255 + (255 - face) / 2) / (255 - face)) as u8
        } else {
            extra as u8
        };
    }
    (side, depth)
}

pub(super) struct Mask {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
    pub kind: u32,
    pub pixels: Vec<u8>,
}

pub(super) fn encode(masks: Vec<Mask>) -> Vec<u8> {
    let mut data = Vec::with_capacity(1 + masks.iter().map(|m| 20 + m.pixels.len()).sum::<usize>());
    data.push(0);
    for m in masks {
        for v in [m.x as u32, m.y as u32, m.width, m.height, m.kind] {
            data.extend(v.to_le_bytes());
        }
        data.extend(m.pixels);
    }
    data
}
struct Planes {
    data: Vec<Mask>,
    size: Size,
    blur: Option<Blur>,
}
impl Planes {
    fn append(&mut self, mask: &[u8], kind: u32, soft: bool, crop: Option<Rect>) -> Option<Rect> {
        let filtered;
        let mask = match self.blur.as_ref().filter(|_| soft) {
            Some(blur) => {
                filtered = blur.apply(mask, self.size);
                filtered.as_slice()
            }
            None => mask,
        };
        let rect = crop.or_else(|| bounds(mask, self.size))?;
        let width = rect.r - rect.x;
        let height = rect.b - rect.y;
        let mut pixels = Vec::with_capacity(width * height);
        for y in rect.y..rect.b {
            pixels.extend_from_slice(&mask[y * self.size.w + rect.x..y * self.size.w + rect.r]);
        }
        self.data.push(Mask {
            x: rect.x as i32,
            y: rect.y as i32,
            width: width as u32,
            height: height as u32,
            kind,
            pixels,
        });
        Some(rect)
    }
}
// Flags apply to whole planes. 1 fill, 2 cutout border, 4 shadow, 8
// solid backing, 16 retained face, 32 side extrusion, 64 shaded side.
pub(super) fn compose(
    size: Size,
    fill: &[u8],
    stroke: Option<&[u8]>,
    sigma: f64,
    flags: u32,
    offset: [f64; 2],
) -> Result<Vec<Mask>, &'static str> {
    if size.w.checked_mul(size.h) != Some(fill.len())
        || fill.is_empty()
        || !(0. ..=100.).contains(&sigma)
        || offset.iter().any(|v| !v.is_finite())
        || offset[0].abs() > size.w as f64
        || offset[1].abs() > size.h as f64
    {
        return Err("invalid coverage dimensions or blur");
    }
    let mut planes = Planes {
        size,
        data: Vec::new(),
        blur: (sigma > 0.).then(|| Blur::new(sigma as f32)),
    };
    let backing_pixels;
    let backing = if let Some(stroke) = stroke {
        backing_pixels = fill
            .iter()
            .zip(stroke)
            .map(|(a, b)| *a.max(b))
            .collect::<Vec<_>>();
        backing_pixels.as_slice()
    } else {
        fill
    };
    let filled = flags & 1 != 0;
    let rim_pixels;
    let rim = if stroke.is_some() && (!filled || flags & 2 != 0) {
        rim_pixels = backing
            .iter()
            .zip(fill)
            .map(|(a, b)| a - b)
            .collect::<Vec<_>>();
        rim_pixels.as_slice()
    } else {
        backing
    };
    if flags & 32 != 0 {
        let (side, depth) = sweep(
            if filled { backing } else { rim },
            size,
            offset,
            flags & 64 != 0,
        );
        if let Some(rect) = planes.append(&side, 3, true, None) {
            if let Some(depth) = depth {
                let moment = side
                    .iter()
                    .zip(depth)
                    .map(|(&a, b)| (u16::from(a) * u16::from(b) / 255) as u8)
                    .collect::<Vec<_>>();
                planes.append(&moment, 4, true, Some(rect));
            }
        }
        return Ok(planes.data);
    }
    if flags & 8 != 0 {
        planes.append(backing, u32::from(stroke.is_some()), true, None);
    } else {
        if flags & 4 != 0 && (filled || stroke.is_some()) {
            planes.append(if filled { backing } else { rim }, 2, true, None);
        }
        if stroke.is_some() {
            planes.append(rim, 1, true, None);
        }
        if filled {
            planes.append(fill, 0, stroke.is_none(), None);
        }
    }
    if flags & 16 != 0 && planes.append(fill, 5, false, None).is_none() {
        planes.append(
            fill,
            5,
            false,
            Some(Rect {
                x: 0,
                y: 0,
                r: 1,
                b: 1,
            }),
        );
    }
    Ok(planes.data)
}

/// # Safety
/// fill spans len bytes. stroke is null or spans len bytes. out receives the
/// allocation length, including the status prefix. Release with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_mask_planes(
    fill: *const u8,
    stroke: *const u8,
    len: usize,
    w: u32,
    h: u32,
    sigma: f64,
    flags: u32,
    dx: f64,
    dy: f64,
    out: *mut usize,
) -> *mut u8 {
    let fill = slice::from_raw_parts(fill, len);
    let stroke = (!stroke.is_null()).then(|| slice::from_raw_parts(stroke, len));
    let data = compose(
        Size {
            w: w as usize,
            h: h as usize,
        },
        fill,
        stroke,
        sigma,
        flags,
        [dx, dy],
    )
    .map(encode)
    .unwrap_or_else(|e| {
        let mut data = vec![1];
        data.extend(e.as_bytes());
        data
    });
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
