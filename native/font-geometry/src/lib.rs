//! Text normalization, subpixel glyph placement and closed outline encoding
//! shared by the portable OpenType shaper and native system font adapter.
pub fn normalized(input: impl Iterator<Item = u32>) -> impl Iterator<Item = u32> {
    let mut chars = input.peekable();
    std::iter::from_fn(move || loop {
        let cp = chars.next()?;
        return Some(match cp {
            0x2060 => continue,
            9 => 32,
            92 => match chars.peek() {
                Some(78 | 110) => {
                    chars.next();
                    10
                }
                Some(104) => {
                    chars.next();
                    0xa0
                }
                _ => cp,
            },
            _ => cp,
        });
    })
}

pub fn subpixel(value: f64) -> f64 {
    (value * 64.).round() / 64.
}

#[repr(C)]
pub struct Placement {
    pub x: f64,
    pub y: f64,
    pub sx: f64,
    pub sy: f64,
    pub slant: f64,
}
impl Placement {
    pub fn point(&self, x: f64, y: f64) -> [f64; 2] {
        [
            self.x + subpixel((x + y * self.slant) * self.sx),
            self.y - subpixel(y * self.sy),
        ]
    }
}

#[derive(Default)]
pub struct Outline {
    current: [f64; 2],
    start: Option<[f64; 2]>,
    pub points: Vec<[f64; 2]>,
    pub orders: Vec<u8>,
}
impl Outline {
    pub fn begin(&mut self, point: [f64; 2]) {
        self.close();
        self.start = Some(point);
        self.current = point;
    }
    pub fn segment(&mut self, controls: &[[f64; 2]], end: [f64; 2]) {
        self.orders.push(1 + controls.len() as u8);
        self.points.push(self.current);
        self.points.extend_from_slice(controls);
        self.current = end;
    }
    pub fn close(&mut self) {
        if let Some(start) = self.start.take() {
            if self.current != start {
                self.segment(&[], start);
            }
            if let Some(code) = self.orders.last_mut() {
                *code |= 4;
            }
        }
    }
}
