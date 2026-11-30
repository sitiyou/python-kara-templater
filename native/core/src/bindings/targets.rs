//! Query authored lyric identities while respecting their visual ancestry and paint aliases.
use crate::scene::branch::Branch;
use serde::Deserialize;
use std::{
    collections::{HashMap, HashSet},
    slice,
    sync::Mutex,
};

#[derive(Clone, Copy, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "snake_case")]
#[repr(u8)]
enum Role {
    Line,
    Syllable,
    Segment,
    Character,
    Ruby,
    Cue,
    CueIcon,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Target {
    id: String,
    node_id: Option<String>,
    role: Role,
    #[serde(default)]
    tags: Vec<String>,
    #[serde(default)]
    aliases: Vec<String>,
}
impl Target {
    fn node(&self) -> &str {
        self.node_id.as_deref().unwrap_or(&self.id)
    }
}
#[derive(Deserialize)]
struct Line {
    id: String,
    #[serde(default)]
    parents: HashMap<String, String>,
    targets: Vec<Target>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Identity {
    id: String,
    node_id: Option<String>,
    role: Role,
}
#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Query {
    roles: Vec<Role>,
    tags: Vec<String>,
    targets: Option<Vec<Identity>>,
}

struct Entry {
    target: Target,
    node: usize,
    aliases: Vec<usize>,
}

pub struct Catalog {
    line: String,
    entries: Vec<Entry>,
    by_id: HashMap<String, usize>,
    // A strict descendant has an entry time inside (first, stop).
    spans: Vec<(usize, usize)>,
    role_slots: Mutex<HashMap<u8, Box<[u32]>>>,
}
impl Catalog {
    fn new(line: Line, branches: &[&Branch]) -> Result<Self, String> {
        let mut names = HashMap::<&[u8], usize>::new();
        let mut intern = |name| {
            let next = names.len();
            *names.entry(name).or_insert(next)
        };
        // Explicit edges describe additional visual trees (e.g. independent
        // cues) and take precedence, as in the editable row traversal.
        let mut parents = Vec::new();
        let mut set_parent = |child, parent| {
            let child = intern(child);
            let parent = intern(parent);
            if child >= parents.len() {
                parents.resize(child + 1, None);
            }
            parents[child] = Some(parent);
        };
        for branch in branches {
            for (child, parent) in branch.named_edges()? {
                set_parent(child, parent);
            }
        }
        for (child, parent) in &line.parents {
            set_parent(child.as_bytes(), parent.as_bytes());
        }
        let nodes: Vec<_> = line
            .targets
            .iter()
            .map(|target| {
                let node = intern(target.node().as_bytes());
                let aliases = target
                    .aliases
                    .iter()
                    .map(|s| intern(s.as_bytes()))
                    .collect();
                (node, aliases)
            })
            .collect();
        let count = names.len();
        if line.targets.len() > u32::MAX as usize {
            return Err("too many lyric targets".into());
        }
        let mut by_id = HashMap::new();
        let entries = line
            .targets
            .into_iter()
            .zip(nodes)
            .enumerate()
            .map(|(index, (target, (node, aliases)))| {
                by_id.insert(target.id.clone(), index);
                Entry {
                    target,
                    node,
                    aliases,
                }
            })
            .collect();
        parents.resize(count, None);
        let mut children = vec![Vec::new(); count];
        for (child, parent) in parents.iter().enumerate() {
            if let Some(parent) = parent {
                children[*parent].push(child);
            }
        }
        let mut spans = vec![(0, 0); count];
        let mut pending: Vec<_> = (0..count)
            .filter(|&i| parents[i].is_none())
            .map(|i| (i, false))
            .collect();
        let mut time = 0;
        while let Some((node, closing)) = pending.pop() {
            if closing {
                spans[node].1 = time;
            } else {
                spans[node].0 = time;
                time += 1;
                pending.push((node, true));
                pending.extend(children[node].iter().map(|&i| (i, false)));
            }
        }
        if time != count {
            return Err("cyclic lyric target hierarchy".into());
        }
        Ok(Self {
            line: line.id,
            entries,
            by_id,
            spans,
            role_slots: Mutex::default(),
        })
    }

    fn select(&self, query: Query) -> Result<Vec<usize>, String> {
        let accepts = |t: &Target| {
            (query.roles.is_empty() || query.roles.contains(&t.role))
                && query.tags.iter().all(|name| t.tags.contains(name))
        };
        let selected: Vec<_> = if let Some(requested) = query.targets {
            let mut seen = HashSet::new();
            let mut indices = Vec::new();
            for t in requested {
                let node = t.node_id.as_ref().unwrap_or(&t.id);
                let index = self
                    .by_id
                    .get(&t.id)
                    .copied()
                    .filter(|&i| {
                        let current = &self.entries[i].target;
                        current.node() == node && current.role == t.role
                    })
                    .ok_or_else(|| {
                        format!(
                            "lyric target {:?} does not belong to line {:?}",
                            t.id, self.line
                        )
                    })?;
                if seen.insert(index) && accepts(&self.entries[index].target) {
                    indices.push(index);
                }
            }
            indices
        } else {
            self.entries
                .iter()
                .enumerate()
                .filter(|(_, v)| accepts(&v.target))
                .map(|(i, _)| i)
                .collect()
        };
        Ok(self.outermost(selected))
    }

    fn outermost(&self, mut selected: Vec<usize>) -> Vec<usize> {
        let mut coverage = vec![0isize; self.spans.len() + 1];
        for &index in &selected {
            let e = &self.entries[index];
            for node in std::iter::once(&e.node).chain(&e.aliases) {
                let (first, stop) = self.spans[*node];
                if first + 1 < stop {
                    coverage[first + 1] += 1;
                    coverage[stop] -= 1;
                }
            }
        }
        let mut level = 0;
        for d in &mut coverage {
            level += *d;
            *d = level;
        }
        selected.retain(|&i| coverage[self.spans[self.entries[i].node].0] == 0);
        selected
    }

    fn role_slots<T>(&self, mask: u8, consume: impl FnOnce(&[u32]) -> T) -> T {
        let mut cache = self.role_slots.lock().unwrap();
        let slots = cache.entry(mask).or_insert_with(|| {
            let selected = self
                .entries
                .iter()
                .enumerate()
                .filter_map(|(i, e)| {
                    (mask == 0 || mask & (1 << e.target.role as u8) != 0).then_some(i)
                })
                .collect();
            self.outermost(selected)
                .into_iter()
                .map(|i| i as u32)
                .collect()
        });
        consume(slots)
    }
}

/// # Safety
/// Input spans len UTF-8 bytes. On success handle receives an owned catalog.
/// Free the response with kara_free_bytes and the catalog with kara_free_targets.
#[no_mangle]
pub unsafe extern "C" fn kara_prepare_targets(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    handle: *mut *mut Catalog,
) -> *mut u8 {
    kara_prepare_branch_targets(ptr, len, size, handle, std::ptr::null(), 0)
}

/// # Safety
/// Supply count live branch handles during preparation. The catalog owns all
/// of its query data and can outlive every input branch.
#[no_mangle]
pub unsafe extern "C" fn kara_prepare_branch_targets(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    handle: *mut *mut Catalog,
    branches: *const &Branch,
    count: usize,
) -> *mut u8 {
    let branches = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(branches, count)
    };
    let result = serde_json::from_slice(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|line| Catalog::new(line, branches))
        .map(|catalog| {
            *handle = Box::into_raw(Box::new(catalog));
        });
    crate::ass::response(result, &mut *size)
}

/// # Safety
/// Input spans len UTF-8 bytes and catalog is live. Free the response with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_query_targets(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    catalog: &Catalog,
) -> *mut u8 {
    let query: Query = match serde_json::from_slice(slice::from_raw_parts(ptr, len)) {
        Ok(value) => value,
        Err(err) => return crate::ass::response::<()>(Err(err.to_string()), &mut *size),
    };
    if query.tags.is_empty() && query.targets.is_none() {
        let mask = query.roles.iter().fold(0, |m, role| m | (1 << *role as u8));
        return catalog.role_slots(mask, |slots| crate::ass::response(Ok(slots), &mut *size));
    }
    crate::ass::response(catalog.select(query), &mut *size)
}

/// # Safety
/// The catalog and count are live. Returns its borrowed dense target indices
/// until the catalog is freed. Bits follow the Role declaration, zero selects all.
#[no_mangle]
pub unsafe extern "C" fn kara_target_role_slots(
    catalog: &Catalog,
    mask: u32,
    count: &mut usize,
) -> *const u32 {
    *count = 0;
    if mask >= 128 {
        return std::ptr::null();
    }
    catalog.role_slots(mask as u8, |slots| {
        *count = slots.len();
        slots.as_ptr()
    })
}

/// # Safety
/// The handle is owned by the caller and no queries are active.
#[no_mangle]
pub unsafe extern "C" fn kara_free_targets(handle: *mut Catalog) {
    drop(Box::from_raw(handle));
}
