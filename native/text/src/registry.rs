//! Interpreter-owned face selection. Registered faces retain insertion order.
//! Fontconfig and FreeType supply the system match and Unicode coverage.
use std::{
    collections::HashMap,
    ffi::{c_char, c_void, CStr},
    ptr::{self, NonNull},
    slice,
};

type Handle = *mut c_void;
type Style = (bool, bool, u32);
extern "C" {
    fn kara_face_free(face: Handle);
    fn kara_face_score(face: Handle, family: *const c_char, bold: bool, italic: bool) -> i32;
    fn kara_system_has(face: Handle, cp: u32) -> bool;
    fn kara_platform_search(
        db: Handle,
        family: *const c_char,
        bold: bool,
        italic: bool,
        cp: u32,
        result: &mut Search,
    ) -> bool;
    fn kara_platform_search_free(pattern: Handle);
    fn kara_platform_load(db: Handle, file: *const c_char, index: i32, result: &mut Handle)
        -> bool;
}

#[repr(C)]
struct Search {
    pattern: Handle,
    file: *const c_char,
    index: i32,
}
impl Drop for Search {
    fn drop(&mut self) {
        if !self.pattern.is_null() {
            unsafe { kara_platform_search_free(self.pattern) };
        }
    }
}

struct Face(NonNull<c_void>);
impl Drop for Face {
    fn drop(&mut self) {
        unsafe { kara_face_free(self.0.as_ptr()) };
    }
}

#[derive(Default)]
pub struct Registry {
    registered: Vec<Face>,
    system: HashMap<Vec<u8>, HashMap<i32, Face>>,
    choices: HashMap<Vec<u8>, HashMap<Style, NonNull<c_void>>>,
}

impl Registry {
    unsafe fn system(
        &mut self,
        db: Handle,
        family: &CStr,
        (bold, italic, cp): Style,
    ) -> Result<Option<NonNull<c_void>>, ()> {
        let mut found = Search {
            pattern: ptr::null_mut(),
            file: ptr::null(),
            index: 0,
        };
        if !kara_platform_search(db, family.as_ptr(), bold, italic, cp, &mut found) {
            return Err(());
        }
        if found.file.is_null() {
            return Ok(None);
        }
        let path = CStr::from_ptr(found.file).to_bytes();
        if let Some(face) = self
            .system
            .get(path)
            .and_then(|file| file.get(&found.index))
        {
            return Ok(Some(face.0));
        }
        let mut loaded = ptr::null_mut();
        if !kara_platform_load(db, found.file, found.index, &mut loaded) {
            return Err(());
        }
        let face = NonNull::new(loaded);
        if let Some(face) = face {
            self.system
                .entry(path.into())
                .or_default()
                .insert(found.index, Face(face));
        }
        Ok(face)
    }
    unsafe fn select(
        &mut self,
        db: Handle,
        family: &CStr,
        style: Style,
    ) -> Result<Option<NonNull<c_void>>, ()> {
        if let Some(&face) = self
            .choices
            .get(family.to_bytes())
            .and_then(|table| table.get(&style))
        {
            return Ok(Some(face));
        }
        let (bold, italic, cp) = style;
        let covers = |face: NonNull<c_void>| cp == 0 || kara_system_has(face.as_ptr(), cp);
        let best = self
            .registered
            .iter()
            .filter_map(|f| {
                let score = kara_face_score(f.0.as_ptr(), family.as_ptr(), bold, italic);
                (score >= 0 && covers(f.0)).then_some((score, f.0))
            })
            .max_by_key(|&(score, _)| score);
        let selected = if let Some((_, face)) = best {
            Some(face)
        } else {
            let system = self.system(db, family, style)?;
            if system.is_some_and(covers) {
                system
            } else {
                self.registered
                    .iter()
                    .map(|f| f.0)
                    .find(|&f| covers(f))
                    .or(system)
            }
        };
        if let Some(face) = selected {
            if let Some(choices) = self.choices.get_mut(family.to_bytes()) {
                choices.insert(style, face);
            } else {
                self.choices
                    .insert(family.to_bytes().into(), HashMap::from([(style, face)]));
            }
        }
        Ok(selected)
    }
}

#[no_mangle]
pub extern "C" fn kara_registry_new() -> *mut Registry {
    Box::into_raw(Box::default())
}

/// # Safety
/// Release the registry once before closing the platform font library.
#[no_mangle]
pub unsafe extern "C" fn kara_registry_free(reg: *mut Registry) {
    drop(Box::from_raw(reg));
}

/// # Safety
/// Transfer ownership of the new platform face to the live registry.
#[no_mangle]
pub unsafe extern "C" fn kara_registry_register(reg: &mut Registry, face: NonNull<c_void>) {
    reg.registered.push(Face(face));
    reg.choices.clear();
}

/// # Safety
/// The platform registry and NUL-terminated family live for the call. On
/// success the face is borrowed until the registry is destroyed.
#[no_mangle]
pub unsafe extern "C" fn kara_registry_match(
    reg: &mut Registry,
    db: Handle,
    family: *const c_char,
    bold: bool,
    italic: bool,
    cp: u32,
    out: &mut Handle,
) -> i32 {
    match reg.select(db, CStr::from_ptr(family), (bold, italic, cp)) {
        Ok(Some(face)) => {
            *out = face.as_ptr();
            1
        }
        Ok(None) => 0,
        Err(()) => -1,
    }
}

/// # Safety
/// Input/output span n disjoint words. Each returned scalar selects the
/// first occurrence of this fallback face, or zero for the primary.
#[no_mangle]
pub unsafe extern "C" fn kara_registry_fallbacks(
    reg: &mut Registry,
    db: Handle,
    family: *const c_char,
    bold: bool,
    italic: bool,
    input: *const u32,
    n: usize,
    output: *mut u32,
) -> i32 {
    let family = CStr::from_ptr(family);
    let primary = match reg.select(db, family, (bold, italic, 0)) {
        Ok(Some(f)) => f,
        Ok(None) => return 0,
        Err(()) => return -1,
    };
    if n == 0 {
        return 1;
    }
    let mut choices = HashMap::new();
    for (&cp, slot) in slice::from_raw_parts(input, n)
        .iter()
        .zip(slice::from_raw_parts_mut(output, n))
    {
        *slot = if kara_system_has(primary.as_ptr(), cp) {
            0
        } else {
            match reg.select(db, family, (bold, italic, cp)) {
                Ok(Some(f)) if f == primary => 0,
                Ok(Some(f)) => *choices.entry(f).or_insert(cp),
                Ok(None) => return 0,
                Err(()) => return -1,
            }
        };
    }
    1
}
