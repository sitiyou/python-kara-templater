//! FreeType sends unscaled design points through these callbacks.
use kara_font_geometry::{Outline, Placement};
use std::ffi::c_long;

#[repr(C)]
pub struct Vector {
    x: c_long,
    y: c_long,
}

pub struct Pen {
    placement: Placement,
    shape: Outline,
}
impl Pen {
    fn point(&self, v: &Vector) -> [f64; 2] {
        self.placement.point(v.x as f64, v.y as f64)
    }
}

#[no_mangle]
pub extern "C" fn kara_outline_new(placement: Placement) -> *mut Pen {
    Box::into_raw(Box::new(Pen {
        placement,
        shape: Outline::default(),
    }))
}

#[no_mangle]
pub extern "C" fn kara_outline_move(to: &Vector, pen: &mut Pen) -> i32 {
    pen.shape.begin(pen.point(to));
    0
}

#[no_mangle]
pub extern "C" fn kara_outline_line(to: &Vector, pen: &mut Pen) -> i32 {
    pen.shape.segment(&[], pen.point(to));
    0
}

#[no_mangle]
pub extern "C" fn kara_outline_quad(a: &Vector, to: &Vector, pen: &mut Pen) -> i32 {
    pen.shape.segment(&[pen.point(a)], pen.point(to));
    0
}

#[no_mangle]
pub extern "C" fn kara_outline_cubic(a: &Vector, b: &Vector, to: &Vector, pen: &mut Pen) -> i32 {
    pen.shape
        .segment(&[pen.point(a), pen.point(b)], pen.point(to));
    0
}

#[repr(C)]
pub struct Contours {
    points: *const [f64; 2],
    count: usize,
    orders: *const u8,
    segments: usize,
}

#[no_mangle]
pub extern "C" fn kara_outline_finish(pen: &mut Pen) -> Contours {
    pen.shape.close();
    Contours {
        points: pen.shape.points.as_ptr(),
        count: pen.shape.points.len(),
        orders: pen.shape.orders.as_ptr(),
        segments: pen.shape.orders.len(),
    }
}

/// # Safety
/// Release the owned pen once after consuming its borrowed output.
#[no_mangle]
pub unsafe extern "C" fn kara_outline_free(pen: *mut Pen) {
    drop(Box::from_raw(pen));
}
