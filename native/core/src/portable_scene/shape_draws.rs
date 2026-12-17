//! Decode authored shape instances in painter order alongside named scene entries.
use super::{identity, Draw, Result};
use crate::hook_index::Reader;

pub(super) struct Records<'a> {
    input: Reader<'a>,
    named_before: Option<usize>,
}
impl<'a> Records<'a> {
    pub(super) fn new(bytes: &'a [u8]) -> Result<Self> {
        let mut stream = Self {
            input: Reader(bytes),
            named_before: None,
        };
        stream.advance()?;
        Ok(stream)
    }
    fn advance(&mut self) -> Result<()> {
        self.named_before = if self.input.0.is_empty() {
            None
        } else {
            Some(self.input.u32()? as usize)
        };
        Ok(())
    }
    pub(super) fn is_empty(&self) -> bool {
        self.named_before.is_none()
    }
    pub(super) fn next_at(&mut self, index: usize) -> Result<Option<Draw>> {
        let Some(position) = self.named_before else {
            return Ok(None);
        };
        if position < index {
            return Err("shape draw positions must be ordered");
        }
        if position != index {
            return Ok(None);
        }
        let shape = self.input.u32()? as usize;
        let layer = self.input.u32()? as usize;
        let stack = self.input.u32()?;
        let clip = self.input.u32()?;
        let count = self.input.u32()? as usize;
        let first = self.input.time()?;
        let stop = self.input.time()?;
        let clock = self.input.time()?;
        let materials = self.input.take(
            count
                .checked_mul(4)
                .ok_or("invalid shape draw material count")?,
        )?;
        let (layer_refs, layer_stack) = if stack == u32::MAX {
            (Some(vec![layer]), None)
        } else {
            (None, Some(vec![stack as usize, layer]))
        };
        let draw = Draw {
            _nested: (),
            animated_border: false,
            lyric_cell: None,
            wipe_waiting: false,
            fragment_clip: None,
            ancestry: Default::default(),
            layer_refs,
            layer_stack,
            clip_ref: (clip != u32::MAX).then_some(clip as usize),
            shape_ref: Some(shape),
            material_refs: (!materials.is_empty()).then(|| {
                materials
                    .chunks_exact(4)
                    .map(|x| u32::from_le_bytes(x.try_into().unwrap()) as usize)
                    .collect()
            }),
            clock_start: Some(clock),
            band: None,
            sweep: None,
            paint: None,
            first,
            stop,
            transform: identity(),
            opacity: 1.,
            motion: None,
            clip: None,
            gradient: None,
            materials: Vec::new(),
            shape: None,
            planes: Vec::new(),
        };
        self.advance()?;
        Ok(Some(draw))
    }
}

