//! Fit lyric rule durations to row handoffs and bind paint aliases to node-local clocks.
mod anchors;
pub(crate) mod line;
mod row;
mod targets;
use super::{hook_index::Reader, timeline::seconds};
use std::{collections::HashMap, slice};
type Result<T> = std::result::Result<T, &'static str>;

#[derive(Clone, Copy, serde::Serialize)]
#[serde(untagged)]
pub(crate) enum Anchor {
    Display(&'static str),
    Time(f64),
}
pub(crate) struct FitWindow {
    pub scales: [f64; 2],
    pub display: f64,
    pub release: f64,
    pub timing: f64,
    pub adaptive: bool,
}
pub(crate) struct Fitted {
    anchor: Anchor,
    duration: f64,
    offset: f64,
    pub(crate) prefix: f64,
    pub(crate) hold: bool,
}

impl FitWindow {
    fn read(r: &mut Reader) -> Result<Self> {
        Ok(Self {
            scales: [r.time()?, r.time()?],
            display: r.time()?,
            release: r.time()?,
            timing: r.time()?,
            adaptive: r.u32()? != 0,
        })
    }
    fn rule(&self, r: &mut Reader) -> Result<Option<Fitted>> {
        let flags = r.u32()?;
        let at = r.time()?;
        let duration = r.time()?;
        let offset = r.time()?;
        if flags & !63 != 0 || duration < 0. {
            return Err("invalid lyric rule");
        }
        let anchor = match flags & 3 {
            1 => Anchor::Display("enter"),
            2 => Anchor::Display("exit"),
            0 => Anchor::Time(at),
            _ => return Err("invalid lyric rule"),
        };
        let fit_end = if flags & 8 != 0 {
            Some("before_exit")
        } else {
            (flags & 16 != 0).then_some("display")
        };
        Ok(self.fit(
            anchor,
            duration,
            offset,
            flags & 4 != 0,
            fit_end,
            flags & 32 != 0,
        ))
    }
    pub(crate) fn fit(
        &self,
        anchor: Anchor,
        duration: f64,
        offset: f64,
        cue: bool,
        fit_end: Option<&str>,
        mut hold: bool,
    ) -> Option<Fitted> {
        let scale = match (anchor, cue) {
            (Anchor::Display("enter"), false) => self.scales[0],
            (Anchor::Display(_), false) => self.scales[1],
            _ => 1.,
        };
        let mut duration = duration * scale;
        let mut prefix = 1.;
        if let Anchor::Time(at) = anchor {
            match fit_end.filter(|_| self.adaptive) {
                Some("before_exit") => {
                    let room = self.timing.max(self.release) - at - offset;
                    if room < duration {
                        prefix = if duration > 0. {
                            room.max(0.) / duration
                        } else {
                            0.
                        };
                        duration = room;
                        hold = false;
                    }
                }
                Some("display") => duration = duration.min(self.display - at - offset),
                _ => (),
            }
        }
        (duration > 0.).then_some(Fitted {
            anchor,
            duration,
            offset: offset * scale,
            prefix,
            hold,
        })
    }
}
impl Fitted {
    pub(crate) fn absolute(&self, [birth, end]: [f64; 2]) -> [f64; 2] {
        let at = match self.anchor {
            Anchor::Display("enter") => birth,
            Anchor::Display(_) => end - self.duration,
            Anchor::Time(t) => t,
        };
        [at + self.offset, self.duration]
    }
    pub(crate) fn position(&self, [birth, end, origin]: [f64; 3]) -> [f64; 2] {
        let [start, duration] = self.absolute([birth, end]);
        let local = seconds(start - origin);
        let stop = seconds(start + duration - origin);
        let length = if stop > local && seconds(local + duration) != stop {
            seconds(stop - local)
        } else {
            duration
        };
        [local, length]
    }
}
fn clock(r: &mut Reader) -> Result<[f64; 3]> {
    Ok([r.time()?, r.time()?, r.time()?])
}
fn clock_key(clock: [f64; 3]) -> [u64; 3] {
    clock.map(|v| if v == 0. { 0 } else { v.to_bits() })
}

fn bind(bytes: &[u8]) -> Result<Vec<u8>> {
    let mut r = Reader(bytes);
    let context = FitWindow::read(&mut r)?;
    let mut out = Vec::new();
    while !r.0.is_empty() {
        let fit = context.rule(&mut r)?;
        let n = r.u32()? as usize;
        let mut aliases =
            Reader(r.take(n.checked_mul(24).ok_or("invalid number of lyric aliases")?)?);
        let Some(fit) = fit else {
            out.extend(0u32.to_le_bytes());
            continue;
        };
        out.extend((1 + u32::from(fit.hold)).to_le_bytes());
        out.extend(fit.prefix.to_le_bytes());
        out.extend((n as u32).to_le_bytes());
        let mut resolved = HashMap::new();
        for _ in 0..n {
            let clock = clock(&mut aliases)?;
            let next = resolved.len() as u32;
            let (slot, [start, duration]) = *resolved
                .entry(clock_key(clock))
                .or_insert_with(|| (next, fit.position(clock)));
            out.extend(slot.to_le_bytes());
            out.extend(start.to_le_bytes());
            out.extend(duration.to_le_bytes());
        }
    }
    Ok(out)
}

/// # Safety
/// ptr spans len bytes of fitting context and rule/alias clocks. Free the
/// returned fitted clips with kara_free_bytes, using the byte count from size.
#[no_mangle]
pub unsafe extern "C" fn kara_bind_rules(ptr: *const u8, len: usize, size: *mut usize) -> *mut u8 {
    response(bind(slice::from_raw_parts(ptr, len)), &mut *size)
}

/// # Safety
/// Input spans len bytes of row clocks, rules and alias indices. Free the
/// returned fitted clips and shared timeline assignments with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_fit_lyric_row(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
) -> *mut u8 {
    response(row::bind(slice::from_raw_parts(ptr, len)), &mut *size)
}

fn response(result: Result<Vec<u8>>, size: &mut usize) -> *mut u8 {
    match result {
        Ok(bytes) => {
            *size = bytes.len();
            Box::into_raw(bytes.into_boxed_slice()) as *mut u8
        }
        Err(_) => {
            *size = 0;
            std::ptr::null_mut()
        }
    }
}
