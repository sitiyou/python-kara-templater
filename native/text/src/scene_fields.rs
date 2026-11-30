//! Materialize an editable scene record from its declared fields and sparse edits.
//! Cached geometry and timeline values belong to the old record.
use std::ffi::{c_int, c_void};

type Object = *mut c_void;

extern "C" {
    fn PyTuple_Size(tuple: Object) -> isize;
    fn PyTuple_GetItem(tuple: Object, index: isize) -> Object;
    fn PyDict_GetItemWithError(dict: Object, key: Object) -> Object;
    fn PyDict_Next(dict: Object, pos: *mut isize, key: *mut Object, value: *mut Object) -> c_int;
    fn PyDict_Copy(dict: Object) -> Object;
    fn PyDict_Update(dict: Object, other: Object) -> c_int;
    fn PyDict_Size(dict: Object) -> isize;
    fn PyDict_New() -> Object;
    fn PyDict_SetItem(dict: Object, key: Object, value: Object) -> c_int;
    fn PyObject_GetAttr(obj: Object, key: Object) -> Object;
    fn PyErr_Occurred() -> Object;
    fn Py_DecRef(obj: Object);
}

/// # Safety
/// The CPython bridge holds the GIL, checks container types, and owns these
/// arguments for the call. The result is a new reference or a Python error.
#[no_mangle]
pub unsafe extern "C" fn kara_copy_scene_fields(
    source: Object,
    fields: Object,
    edits: Object,
    names: Object,
) -> Object {
    let null = std::ptr::null_mut();
    let count = PyTuple_Size(names);
    let mut pos = 0;
    let mut key = null;
    // Generated initializers write interned names in declaration order.
    // Copy complete records in bulk. Project just the declared fields when
    // there are cached properties or a record came from an older pickle.
    let ordered = PyDict_Size(fields) == count
        && (0..count).all(|i| {
            PyDict_Next(fields, &mut pos, &mut key, std::ptr::null_mut()) != 0
                && key == PyTuple_GetItem(names, i)
        });
    let output = if ordered {
        PyDict_Copy(fields)
    } else {
        PyDict_New()
    };
    if output.is_null() {
        return null;
    }
    if !ordered {
        for i in 0..count {
            let key = PyTuple_GetItem(names, i);
            // An edit supersedes even a field absent from an older instance.
            let edited = PyDict_GetItemWithError(edits, key);
            let status = if !edited.is_null() {
                PyDict_SetItem(output, key, edited)
            } else if !PyErr_Occurred().is_null() {
                -1
            } else {
                let value = PyObject_GetAttr(source, key);
                if value.is_null() {
                    -1
                } else {
                    let status = PyDict_SetItem(output, key, value);
                    Py_DecRef(value);
                    status
                }
            };
            if status < 0 {
                Py_DecRef(output);
                return null;
            }
        }
    }
    if PyDict_Size(edits) > 0 && PyDict_Update(output, edits) < 0 {
        Py_DecRef(output);
        return null;
    }
    output
}
