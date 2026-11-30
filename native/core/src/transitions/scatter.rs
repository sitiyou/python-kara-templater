//! Reproducible samples for glyph scattering and particle trajectories.
fn sample(seed: u32, channel: u32) -> f64 {
    let value = seed
        .wrapping_mul(0x85eb_ca77)
        .wrapping_add(channel.wrapping_mul(0xc2b2_ae3d));
    let mixed = (value ^ (value >> 15)).wrapping_mul(0x2545_f491);
    f64::from((mixed ^ (mixed >> 13)) & 0xff_ffff) / 0x100_0000 as f64
}

pub(crate) fn samples(seed: u32) -> [f64; 7] {
    std::array::from_fn(|i| sample(seed, i as u32 + 1))
}

pub(super) fn travel(seed: u32, em: f64) -> [f64; 3] {
    let angle = std::f64::consts::TAU * sample(seed, 1);
    let reach = em * 2.2 * (0.55 + 0.45 * sample(seed, 2));
    [
        angle.cos() * reach,
        angle.sin() * reach,
        (sample(seed, 3) - 0.5) * 720.,
    ]
}

/// # Safety
/// out holds three writable doubles for horizontal and vertical travel and rotation.
#[no_mangle]
pub unsafe extern "C" fn kara_scatter_travel(out: *mut [f64; 3], seed: u32, em: f64) {
    *out = travel(seed, em);
}
