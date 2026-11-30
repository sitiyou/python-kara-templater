//! Encode an affine tween or shader invocation into the Hook float texture.
use super::{hook_index::Reader, records::Table};
type Result<T> = std::result::Result<T, &'static str>;

fn word(v: f64) -> u32 {
    (v as f32).to_bits()
}

fn floats(input: &mut Reader, n: usize) -> Result<Vec<u32>> {
    Ok(input
        .take(n.checked_mul(4).ok_or("invalid motion length")?)?
        .chunks_exact(4)
        .map(|bytes| u32::from_le_bytes(bytes.try_into().unwrap()))
        .collect())
}

fn curve(table: &mut Table, input: &mut Reader, local: u8) -> Result<(i32, u8)> {
    match input.u32()? {
        code @ 0..=6 => Ok((code as i32, 0)),
        7 => {
            let n = input.u32()? as usize;
            let mut knots = vec![word(n as f64)];
            knots.extend(floats(
                input,
                n.checked_mul(2).ok_or("invalid knot count")?,
            )?);
            Ok((-4 - table.add(&knots, &[], false)? as i32, local * 2))
        }
        8 => Ok((8 + table.add(&floats(input, 3)?, &[], false)? as i32, local)),
        _ => Err("unknown motion curve"),
    }
}

fn composed(table: &mut Table, input: &mut Reader, local: u8) -> Result<u32> {
    let count = input.u32()?;
    if count == 0 {
        return Err("empty composed motion");
    }
    let mut layers = vec![word(f64::from(count)), 0];
    let mut layer_tags = vec![0, 0];
    for i in 0..count {
        let base = floats(input, 15)?;
        let n = input.u32()?;
        let mut layer = vec![0, word(f64::from(n))];
        let mut tags = vec![local, 0];
        for _ in 0..n {
            let program = input.u32()?;
            let writes = input.u32()?;
            let captured = input.u32()?;
            let args_count = input.u32()? as usize;
            let start = input.time()?;
            let duration = input.time()?;
            let scale = input.time()?;
            let offset = input.time()?;
            let args = if args_count == 0 {
                -1
            } else {
                table.add(&floats(input, args_count)?, &[], false)? as i32
            };
            let pose = if captured != 0 {
                table.add(&floats(input, 15)?, &[], false)? as i32
            } else {
                -1
            };
            let (rate, rate_tag) = curve(table, input, local)?;
            let fields = [
                program as f64,
                args as f64,
                pose as f64,
                writes as f64,
                start,
                duration,
                scale,
                offset,
                rate as f64,
                super::timeline::seconds(start + duration),
            ];
            let refs = [
                5 * local,
                u8::from(args >= 0) * local,
                u8::from(pose >= 0) * local,
                0,
                0,
                0,
                0,
                0,
                rate_tag,
                0,
            ];
            let address = table.add(&fields.map(word), &refs, false)?;
            layer.push(word(address as f64));
            tags.push(local);
            if i + 1 == count {
                let colors = f32::from_bits(layers[1]) as u32 | ((writes >> 6) & 3);
                layers[1] = word(colors as f64);
            }
        }
        layer[0] = word(table.add(&base, &[], false)? as f64);
        layers.push(word(table.add(&layer, &tags, false)? as f64));
        layer_tags.push(local);
    }
    if !input.0.is_empty() {
        return Err("invalid composed motion length");
    }
    let addr = table.add(&layers, &layer_tags, false)?;
    table.add(
        &[0, 0, 0, word(-3.), word(addr as f64)],
        &[0, 0, 0, 0, local],
        false,
    )
}

pub(super) struct Motion {
    pub address: u32,
    // Interpolation of affine matrix entries is bounded by the two endpoints.
    pub endpoint: Option<[f64; 6]>,
}

pub(super) fn encode(table: &mut Table, bytes: &[u8], local: u8) -> Result<Motion> {
    let mut input = Reader(bytes);
    let kind = input.u32()?;
    if kind == 3 {
        return Ok(Motion {
            address: composed(table, &mut input, local)?,
            endpoint: None,
        });
    }
    let start = input.time()?;
    let duration = input.time()?;
    let mut record = vec![word(start), word(duration)];
    let (tags, endpoint) = match kind {
        1 => {
            let peak = input.time()?;
            let fast = input.u32()?;
            let mut matrix = [0.; 6];
            for v in &mut matrix {
                *v = input.time()?;
            }
            let opacity = input.time()?;
            let (code, tag) = curve(table, &mut input, local)?;
            let mut end = matrix.map(word).to_vec();
            end.push(word(opacity));
            let addr = table.add(&end, &[], false)?;
            record.extend([
                word(peak),
                word(code as f64),
                word(addr as f64),
                word(fast as f64),
            ]);
            (vec![0, 0, 0, tag, local, 0], Some(matrix))
        }
        2 => {
            let program = input.u32()?;
            let colors = input.u32()?;
            if colors > 3 {
                return Err("invalid shader color channels");
            }
            let count = input.u32()? as usize;
            let parameters = floats(&mut input, count)?;
            let args = if count > 0 {
                table.add(&parameters, &[], false)? as i32
            } else {
                -1
            };
            let mut binding = vec![word(program as f64), word(args as f64)];
            binding.extend(floats(&mut input, 24)?);
            binding.push(word(colors as f64));
            if colors != 0 {
                binding.extend(floats(&mut input, 6)?);
            }
            let mut tags = vec![0; binding.len()];
            tags[0] = 5 * local;
            tags[1] = u8::from(args >= 0) * local;
            let addr = table.add(&binding, &tags, false)?;
            record.extend([word(0.), word(-1.), word(addr as f64)]);
            (vec![0, 0, 0, 0, local], None)
        }
        _ => return Err("unknown draw motion"),
    };
    if !input.0.is_empty() {
        return Err("invalid draw motion length");
    }
    Ok(Motion {
        address: table.add(&record, &tags, false)?,
        endpoint,
    })
}

/// # Safety
/// table is live and uniquely borrowed, and ptr spans len bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_motion_record(
    table: *mut Table,
    ptr: *const u8,
    len: usize,
    local: u32,
) -> i32 {
    encode(
        &mut *table,
        std::slice::from_raw_parts(ptr, len),
        u8::from(local != 0),
    )
    .map_or_else(
        |e| {
            if e.starts_with("hook data texture") {
                -1
            } else {
                -2
            }
        },
        |m| m.address as i32,
    )
}
