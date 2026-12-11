//! Borrow little-endian geometry records when their storage is suitably aligned.
#[cfg(test)]
use std::borrow::Cow;

#[cfg(test)]
fn records<const N: usize>(bytes: &[u8]) -> Cow<'_, [[f64; N]]> {
    // Callers supply complete records. Every f64 bit pattern is valid, so a
    // suitably aligned little-endian input can be borrowed for this call.
    debug_assert_eq!(bytes.len() % (N * 8), 0);
    if cfg!(target_endian = "little") {
        let (prefix, records, suffix) = unsafe { bytes.align_to::<[f64; N]>() };
        if prefix.is_empty() && suffix.is_empty() {
            return Cow::Borrowed(records);
        }
    }
    Cow::Owned(
        bytes
            .chunks_exact(N * 8)
            .map(|row| {
                std::array::from_fn(|i| {
                    f64::from_le_bytes(row[i * 8..i * 8 + 8].try_into().unwrap())
                })
            })
            .collect(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unaligned_bytes_preserve_resets_and_signed_zero() {
        let mut storage = [0u8; 88];
        let offset = (0..8)
            .find(|i| !(storage.as_ptr() as usize + i).is_multiple_of(8))
            .unwrap();
        let bytes = &mut storage[offset..offset + 80];
        let keys = [[0.25, -0., 1., 5., 9.], [0.25, 5., 2., 7., 8.]];
        for (out, value) in bytes.chunks_exact_mut(8).zip(keys.into_iter().flatten()) {
            out.copy_from_slice(&f64::to_le_bytes(value));
        }
        let read = records::<5>(bytes);
        assert_eq!(*read, keys);
        assert!(read[0][1].is_sign_negative());
    }
}
