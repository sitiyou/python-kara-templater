//! Desktop system font discovery and interpreter-owned registration via pure-Rust fontdb
//! with a persistent directory-mtime-validated metadata cache.
use super::woff;
use fontdb::{Database, Family, Query, Source, Stretch, Style, Weight};
use rustybuzz::ttf_parser::{name::Table as NameTable, name_id, Face as TtfFace, Language as NameLang};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeSet, HashMap, HashSet},
    io::{Read, Seek, SeekFrom},
    path::{Path, PathBuf},
    slice, str,
    sync::{Arc, Mutex, OnceLock},
    time::UNIX_EPOCH,
};

const CACHE_VERSION: u32 = 2;

struct RegisteredFace {
    bytes: Arc<[u8]>,
    family: String,
    families: Vec<String>,
    aliases: Vec<String>,
    style: String,
    bold: bool,
    italic: bool,
}

impl RegisteredFace {
    fn covers(&self, ch: char) -> bool {
        TtfFace::parse(&self.bytes, 0)
            .ok()
            .and_then(|f| f.glyph_index(ch))
            .is_some()
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
enum FaceKey {
    Registered(usize),
    System(usize),
}

#[derive(Serialize, Deserialize)]
struct DirStamp {
    path: String,
    secs: u64,
    nanos: u32,
}

#[derive(Serialize, Deserialize)]
struct CachedFace {
    path: String,
    index: u32,
    families: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    aliases: Vec<String>,
    weight: u16,
    italic: bool,
    monospaced: bool,
    normal_width: bool,
}

#[derive(Default, Serialize, Deserialize)]
struct Generics {
    sans_serif: String,
    serif: String,
    monospace: String,
    cursive: String,
    fantasy: String,
}

#[derive(Serialize, Deserialize)]
struct FontCache {
    version: u32,
    dirs: Vec<DirStamp>,
    generics: Generics,
    faces: Vec<CachedFace>,
}

struct SystemFaceInfo {
    family: String,
    style: String,
}

struct Registry {
    system_loaded: bool,
    generics: Generics,
    system_faces: Vec<CachedFace>,
    by_family: HashMap<String, Vec<usize>>,
    by_alias: HashMap<String, Vec<usize>>,
    registered: Vec<RegisteredFace>,
    system_files: HashMap<String, Option<Arc<[u8]>>>,
    system_info: HashMap<usize, SystemFaceInfo>,
    choices: HashMap<(String, bool, bool, u32), FaceKey>,
}

fn extract_name(face: &TtfFace<'_>, preferred: u16, fallback: u16) -> String {
    for target in [preferred, fallback] {
        let mut best: Option<(u8, String)> = None;
        for name in face.names() {
            if name.name_id != target {
                continue;
            }
            let Some(text) = name.to_string() else {
                continue;
            };
            if text.is_empty() {
                continue;
            }
            let rank = if name.is_unicode() && name.language() == NameLang::English_UnitedStates {
                3
            } else if name.is_unicode() {
                2
            } else {
                1
            };
            if best.as_ref().is_none_or(|(r, _)| rank > *r) {
                best = Some((rank, text));
                if rank == 3 {
                    break;
                }
            }
        }
        if let Some((_, text)) = best {
            return text;
        }
    }
    String::new()
}

fn cache_file_path() -> Option<PathBuf> {
    #[cfg(target_os = "windows")]
    {
        std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .map(|p| p.join("kara-templater").join("font-index-v1.json"))
    }
    #[cfg(target_os = "macos")]
    {
        std::env::var_os("HOME")
            .map(PathBuf::from)
            .map(|p| p.join("Library/Caches/kara-templater/font-index-v1.json"))
    }
    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    {
        let base = std::env::var_os("XDG_CACHE_HOME")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .or_else(|| {
                std::env::var_os("HOME")
                    .filter(|v| !v.is_empty())
                    .map(|h| PathBuf::from(h).join(".cache"))
            })?;
        Some(base.join("kara-templater").join("font-index-v1.json"))
    }
}

fn dir_mtime(path: &Path) -> Option<(u64, u32)> {
    let meta = std::fs::metadata(path).ok()?;
    let modified = meta.modified().ok()?;
    let dur = modified.duration_since(UNIX_EPOCH).unwrap_or_default();
    Some((dur.as_secs(), dur.subsec_nanos()))
}

fn standard_font_roots() -> Vec<PathBuf> {
    let mut roots = Vec::new();
    #[cfg(target_os = "windows")]
    {
        if let Some(w) = std::env::var_os("WINDIR") {
            roots.push(PathBuf::from(w).join("Fonts"));
        }
        if let Some(l) = std::env::var_os("LOCALAPPDATA") {
            roots.push(PathBuf::from(l).join("Microsoft").join("Windows").join("Fonts"));
        }
    }
    #[cfg(target_os = "macos")]
    {
        roots.push(PathBuf::from("/System/Library/Fonts"));
        roots.push(PathBuf::from("/Library/Fonts"));
        if let Some(h) = std::env::var_os("HOME") {
            roots.push(PathBuf::from(h).join("Library/Fonts"));
        }
    }
    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    {
        roots.push(PathBuf::from("/usr/share/fonts"));
        roots.push(PathBuf::from("/usr/local/share/fonts"));
        roots.push(PathBuf::from("/etc/fonts/conf.d"));
        if let Some(h) = std::env::var_os("HOME") {
            let home = PathBuf::from(h);
            roots.push(home.join(".local/share/fonts"));
            roots.push(home.join(".fonts"));
        }
    }
    roots
}

fn cache_valid(cache: &FontCache) -> bool {
    if cache.version != CACHE_VERSION || cache.faces.is_empty() {
        return false;
    }
    for stamp in &cache.dirs {
        match dir_mtime(Path::new(&stamp.path)) {
            Some((secs, nanos)) if secs == stamp.secs && nanos == stamp.nanos => {}
            None if stamp.secs == 0 && stamp.nanos == 0 => {}
            _ => return false,
        }
    }
    true
}

fn has_custom_fontconfig() -> bool {
    std::env::var_os("FONTCONFIG_FILE").is_some_and(|v| !v.is_empty())
        || std::env::var_os("FONTCONFIG_PATH").is_some_and(|v| !v.is_empty())
}

fn load_cached_index() -> Option<FontCache> {
    if has_custom_fontconfig() {
        return None;
    }
    let path = cache_file_path()?;
    let data = std::fs::read(path).ok()?;
    let cache: FontCache = serde_json::from_slice(&data).ok()?;
    cache_valid(&cache).then_some(cache)
}

fn save_cached_index(cache: &FontCache) {
    if has_custom_fontconfig() {
        return;
    }
    let Some(path) = cache_file_path() else {
        return;
    };
    let Some(parent) = path.parent() else {
        return;
    };
    if std::fs::create_dir_all(parent).is_err() {
        return;
    }
    let Ok(bytes) = serde_json::to_vec(cache) else {
        return;
    };
    let tmp = parent.join(format!(".font-index-{}.tmp", std::process::id()));
    if std::fs::write(&tmp, &bytes).is_ok() {
        let _ = std::fs::rename(&tmp, &path);
    }
}

fn push_unique_ci(dst: &mut Vec<String>, value: String) {
    if !value.is_empty() && !dst.iter().any(|existing| existing.eq_ignore_ascii_case(&value)) {
        dst.push(value);
    }
}

fn read_sfnt_names(
    file: &mut std::fs::File,
    index: u32,
    buf: &mut Vec<u8>,
    families: &mut Vec<String>,
    aliases: &mut Vec<String>,
) {
    if file.seek(SeekFrom::Start(0)).is_err() {
        return;
    }
    let mut hdr = [0u8; 12];
    if file.read_exact(&mut hdr).is_err() {
        return;
    }
    if &hdr[0..4] == b"ttcf" {
        let count = u32::from_be_bytes([hdr[8], hdr[9], hdr[10], hdr[11]]);
        if index >= count {
            return;
        }
        if file
            .seek(SeekFrom::Start(12 + u64::from(index) * 4))
            .is_err()
        {
            return;
        }
        let mut off_bytes = [0u8; 4];
        if file.read_exact(&mut off_bytes).is_err() {
            return;
        }
        let sfnt_offset = u64::from(u32::from_be_bytes(off_bytes));
        if file.seek(SeekFrom::Start(sfnt_offset)).is_err() || file.read_exact(&mut hdr).is_err() {
            return;
        }
    } else if index != 0 {
        return;
    }
    let num_tables = usize::from(u16::from_be_bytes([hdr[4], hdr[5]]));
    if num_tables == 0 || num_tables > 4096 {
        return;
    }
    buf.resize(num_tables * 16, 0);
    if file.read_exact(buf).is_err() {
        return;
    }
    let mut name_loc = None;
    for chunk in buf.chunks_exact(16) {
        if &chunk[0..4] == b"name" {
            let offset = u64::from(u32::from_be_bytes([
                chunk[8], chunk[9], chunk[10], chunk[11],
            ]));
            let length = u32::from_be_bytes([chunk[12], chunk[13], chunk[14], chunk[15]]) as usize;
            if length > 0 && length <= 4 * 1024 * 1024 {
                name_loc = Some((offset, length));
            }
            break;
        }
    }
    let Some((offset, length)) = name_loc else {
        return;
    };
    buf.resize(length, 0);
    if file.seek(SeekFrom::Start(offset)).is_err() || file.read_exact(buf).is_err() {
        return;
    }
    let Some(table) = NameTable::parse(buf) else {
        return;
    };
    for name in table.names {
        match name.name_id {
            name_id::FAMILY | name_id::TYPOGRAPHIC_FAMILY => {
                if let Some(text) = name.to_string() {
                    push_unique_ci(families, text);
                }
            }
            name_id::FULL_NAME | name_id::POST_SCRIPT_NAME => {
                if let Some(text) = name.to_string() {
                    push_unique_ci(aliases, text);
                }
            }
            _ => {}
        }
    }
}

fn scan_system_fonts() -> FontCache {
    let mut db = Database::new();
    db.load_system_fonts();

    let mut dir_set = BTreeSet::new();
    for root in standard_font_roots() {
        dir_set.insert(root);
    }

    let mut seen_faces: HashSet<(String, u32)> = HashSet::new();
    let mut open_file: Option<(String, std::fs::File)> = None;
    let mut scratch = Vec::new();
    let mut faces = Vec::new();
    for face in db.faces() {
        let Source::File(path) = &face.source else {
            continue;
        };
        if let Some(parent) = path.parent() {
            dir_set.insert(parent.to_path_buf());
        }
        let Some(path_str) = path.to_str() else {
            continue;
        };
        if !seen_faces.insert((path_str.to_owned(), face.index)) {
            continue;
        }
        let mut families = Vec::new();
        for (name, _) in &face.families {
            push_unique_ci(&mut families, name.clone());
        }
        let mut aliases = Vec::new();
        if open_file
            .as_ref()
            .is_none_or(|(p, _)| p.as_str() != path_str)
        {
            open_file = std::fs::File::open(path)
                .ok()
                .map(|f| (path_str.to_owned(), f));
        }
        if let Some((_, file)) = open_file.as_mut() {
            read_sfnt_names(file, face.index, &mut scratch, &mut families, &mut aliases);
        }
        aliases.retain(|alias| !families.iter().any(|f| f.eq_ignore_ascii_case(alias)));
        if families.is_empty() {
            continue;
        }
        faces.push(CachedFace {
            path: path_str.to_owned(),
            index: face.index,
            families,
            aliases,
            weight: face.weight.0,
            italic: !matches!(face.style, Style::Normal),
            monospaced: face.monospaced,
            normal_width: matches!(face.stretch, Stretch::Normal),
        });
    }

    let query_generic = |family: Family<'_>, preferred: &[&str]| -> String {
        if let Some(id) = db.query(&Query {
            families: &[family],
            weight: Weight::NORMAL,
            style: Style::Normal,
            stretch: Stretch::Normal,
        }) {
            if let Some(f) = db.face(id) {
                if matches!(f.stretch, Stretch::Normal) {
                    if let Some((n, _)) = f.families.first() {
                        return n.clone();
                    }
                }
            }
        }
        for &cand in preferred {
            if db
                .query(&Query {
                    families: &[Family::Name(cand)],
                    ..Query::default()
                })
                .is_some()
            {
                return cand.to_owned();
            }
        }
        if let Some(id) = db.query(&Query {
            families: &[family],
            ..Query::default()
        }) {
            if let Some(f) = db.face(id) {
                if let Some((n, _)) = f.families.first() {
                    return n.clone();
                }
            }
        }
        faces
            .first()
            .and_then(|f| f.families.first())
            .cloned()
            .unwrap_or_default()
    };

    let generics = Generics {
        sans_serif: query_generic(
            Family::SansSerif,
            &[
                "DejaVu Sans",
                "Noto Sans",
                "Liberation Sans",
                "Arial",
                "Segoe UI",
                "Helvetica Neue",
            ],
        ),
        serif: query_generic(
            Family::Serif,
            &["DejaVu Serif", "Noto Serif", "Liberation Serif", "Times New Roman"],
        ),
        monospace: query_generic(
            Family::Monospace,
            &["DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono", "Consolas"],
        ),
        cursive: query_generic(Family::Cursive, &[]),
        fantasy: query_generic(Family::Fantasy, &[]),
    };

    let dirs = dir_set
        .into_iter()
        .filter_map(|p| {
            let path = p.to_str()?.to_owned();
            let (secs, nanos) = dir_mtime(&p).unwrap_or((0, 0));
            Some(DirStamp { path, secs, nanos })
        })
        .collect();

    let cache = FontCache {
        version: CACHE_VERSION,
        dirs,
        generics,
        faces,
    };
    save_cached_index(&cache);
    cache
}

fn style_score(face: &CachedFace, bold: bool, italic: bool) -> i32 {
    let target_weight = if bold { 700i32 } else { 400i32 };
    let mut score = 0i32;
    if face.italic == italic {
        score += 1000;
    }
    if face.normal_width {
        score += 300;
    }
    score -= (i32::from(face.weight) - target_weight).abs();
    score
}

impl Registry {
    fn new() -> Self {
        Self {
            system_loaded: false,
            generics: Generics::default(),
            system_faces: Vec::new(),
            by_family: HashMap::new(),
            by_alias: HashMap::new(),
            registered: Vec::new(),
            system_files: HashMap::new(),
            system_info: HashMap::new(),
            choices: HashMap::new(),
        }
    }

    fn ensure_system_loaded(&mut self) {
        if self.system_loaded {
            return;
        }
        self.system_loaded = true;
        let cache = load_cached_index().unwrap_or_else(scan_system_fonts);
        self.generics = cache.generics;
        self.system_faces = cache.faces;
        self.by_family.clear();
        self.by_alias.clear();
        for (idx, face) in self.system_faces.iter().enumerate() {
            for fam in &face.families {
                self.by_family
                    .entry(fam.to_ascii_lowercase())
                    .or_default()
                    .push(idx);
            }
            for alias in &face.aliases {
                self.by_alias
                    .entry(alias.to_ascii_lowercase())
                    .or_default()
                    .push(idx);
            }
        }
    }

    fn generic_family(&self, name: &str) -> Option<&str> {
        if name.is_empty()
            || name.eq_ignore_ascii_case("sans-serif")
            || name.eq_ignore_ascii_case("sans")
            || name.eq_ignore_ascii_case("system-ui")
        {
            Some(&self.generics.sans_serif)
        } else if name.eq_ignore_ascii_case("serif") {
            Some(&self.generics.serif)
        } else if name.eq_ignore_ascii_case("monospace") || name.eq_ignore_ascii_case("mono") {
            Some(&self.generics.monospace)
        } else if name.eq_ignore_ascii_case("cursive") {
            Some(&self.generics.cursive)
        } else if name.eq_ignore_ascii_case("fantasy") {
            Some(&self.generics.fantasy)
        } else {
            None
        }
    }

    fn name_match(&self, key: FaceKey, requested: &str, cp: u32) -> &'static str {
        let (families, aliases) = match key {
            FaceKey::Registered(i) => (&self.registered[i].families, &self.registered[i].aliases),
            FaceKey::System(i) => (&self.system_faces[i].families, &self.system_faces[i].aliases),
        };
        if families.iter().any(|name| name.eq_ignore_ascii_case(requested)) {
            "family"
        } else if aliases.iter().any(|name| name.eq_ignore_ascii_case(requested)) {
            "alias"
        } else if self.generic_family(requested).is_some_and(|family|
            cp == 0 || families.iter().any(|name| name.eq_ignore_ascii_case(family))
        ) {
            "generic"
        } else {
            "fallback"
        }
    }

    fn best_in_family(&self, family: &str, bold: bool, italic: bool) -> Option<usize> {
        let key = family.to_ascii_lowercase();
        let list = self.by_family.get(&key).or_else(|| self.by_alias.get(&key))?;
        list.iter()
            .copied()
            .max_by_key(|&i| style_score(&self.system_faces[i], bold, italic))
    }

    fn load_file(&mut self, path: &str) -> Option<Arc<[u8]>> {
        if let Some(cached) = self.system_files.get(path) {
            return cached.clone();
        }
        let loaded = std::fs::read(path).ok().map(Arc::<[u8]>::from);
        self.system_files.insert(path.to_owned(), loaded.clone());
        loaded
    }

    fn system_covers(&mut self, idx: usize, ch: char) -> bool {
        let Some(face) = self.system_faces.get(idx) else {
            return false;
        };
        let path = face.path.clone();
        let index = face.index;
        let Some(bytes) = self.load_file(&path) else {
            return false;
        };
        TtfFace::parse(&bytes, index)
            .ok()
            .and_then(|f| f.glyph_index(ch))
            .is_some()
    }

    fn system_face_info(&mut self, idx: usize) -> Option<(&str, u32, &str, &str)> {
        if !self.system_info.contains_key(&idx) {
            let face = self.system_faces.get(idx)?;
            let path = face.path.clone();
            let index = face.index;
            let fallback_family = face.families.first().cloned().unwrap_or_default();
            let bytes = self.load_file(&path)?;
            let parsed = TtfFace::parse(&bytes, index).ok()?;
            let mut family = extract_name(&parsed, name_id::TYPOGRAPHIC_FAMILY, name_id::FAMILY);
            if family.is_empty() {
                family = fallback_family;
            }
            let style = extract_name(&parsed, name_id::TYPOGRAPHIC_SUBFAMILY, name_id::SUBFAMILY);
            self.system_info
                .insert(idx, SystemFaceInfo { family, style });
        }
        let face = self.system_faces.get(idx)?;
        let info = self.system_info.get(&idx)?;
        Some((&face.path, face.index, &info.family, &info.style))
    }

    fn covers(&mut self, key: FaceKey, cp: u32) -> bool {
        if cp == 0 {
            return true;
        }
        let Some(ch) = char::from_u32(cp) else {
            return false;
        };
        match key {
            FaceKey::Registered(i) => self.registered[i].covers(ch),
            FaceKey::System(idx) => self.system_covers(idx, ch),
        }
    }

    fn system_search(&mut self, family: &str, bold: bool, italic: bool, cp: u32) -> Option<usize> {
        self.ensure_system_loaded();
        let resolved = self.generic_family(family).unwrap_or(family).to_owned();
        let fallbacks = [
            resolved.as_str(),
            self.generics.sans_serif.as_str(),
            self.generics.serif.as_str(),
            self.generics.monospace.as_str(),
        ];

        if cp == 0 {
            for fam in fallbacks {
                if !fam.is_empty() {
                    if let Some(idx) = self.best_in_family(fam, bold, italic) {
                        return Some(idx);
                    }
                }
            }
            return (!self.system_faces.is_empty()).then_some(0);
        }

        let ch = char::from_u32(cp)?;
        // 1. Fast path: check requested family and default generics first.
        let fast_candidates: Vec<usize> = fallbacks
            .into_iter()
            .filter(|fam| !fam.is_empty())
            .filter_map(|fam| self.best_in_family(fam, bold, italic))
            .collect();
        let first_match = fast_candidates.first().copied();
        for idx in fast_candidates {
            if self.system_covers(idx, ch) {
                return Some(idx);
            }
        }

        // 2. Scan system faces ranked by style match and broad-coverage sans families.
        let req_lower = resolved.to_ascii_lowercase();
        let mut ranked: Vec<(i32, usize)> = self
            .system_faces
            .iter()
            .enumerate()
            .map(|(i, f)| {
                let mut score = style_score(f, bold, italic);
                if f.families.iter().any(|n| n.eq_ignore_ascii_case(&req_lower)) {
                    score += 10_000;
                }
                if !f.monospaced {
                    score += 100;
                }
                if f.families.iter().any(|n| {
                    n.contains("Noto Sans") || n.contains("DejaVu Sans") || n.contains("Source Han")
                }) {
                    score += 200;
                }
                (score, i)
            })
            .collect();
        ranked.sort_by_key(|a| std::cmp::Reverse(a.0));
        for (_, idx) in ranked {
            if self.system_covers(idx, ch) {
                return Some(idx);
            }
        }
        first_match
    }

    fn select(&mut self, family: &str, bold: bool, italic: bool, cp: u32) -> Option<FaceKey> {
        let cache_key = (family.to_ascii_lowercase(), bold, italic, cp);
        if let Some(&hit) = self.choices.get(&cache_key) {
            return Some(hit);
        }
        let ch = (cp != 0).then(|| char::from_u32(cp)).flatten();
        if cp != 0 && ch.is_none() {
            return None;
        }
        // 1. Registered faces matching family or alias (last wins on equal score).
        let best_reg = self
            .registered
            .iter()
            .enumerate()
            .filter_map(|(idx, face)| {
                let family_match = face
                    .families
                    .iter()
                    .any(|f| f.eq_ignore_ascii_case(family));
                let alias_match = !family_match
                    && face.aliases.iter().any(|f| f.eq_ignore_ascii_case(family));
                if !family_match && !alias_match {
                    return None;
                }
                if let Some(c) = ch {
                    if !face.covers(c) {
                        return None;
                    }
                }
                let score = (if family_match { 10 } else { 0 })
                    + i32::from(face.bold == bold)
                    + i32::from(face.italic == italic);
                Some((score, idx))
            })
            .max_by_key(|&(score, _)| score)
            .map(|(_, idx)| FaceKey::Registered(idx));

        let selected = if let Some(key) = best_reg {
            Some(key)
        } else {
            let sys = self.system_search(family, bold, italic, cp).map(FaceKey::System);
            if sys.is_some_and(|k| self.covers(k, cp)) {
                sys
            } else {
                let any_reg = (0..self.registered.len())
                    .map(FaceKey::Registered)
                    .find(|&k| self.covers(k, cp));
                any_reg.or(sys)
            }
        };

        if let Some(key) = selected {
            self.choices.insert(cache_key, key);
        }
        selected
    }

    fn add_font(&mut self, raw: &[u8]) -> Result<String, &'static str> {
        let decoded = woff::decode_if_woff(raw)?;
        let bytes: Arc<[u8]> = Arc::from(decoded.as_ref());
        let parsed = TtfFace::parse(&bytes, 0).map_err(|_| "invalid or unsupported font data")?;
        let family = extract_name(&parsed, name_id::TYPOGRAPHIC_FAMILY, name_id::FAMILY);
        let mut families = Vec::new();
        let mut aliases = Vec::new();
        for name in parsed.names() {
            match name.name_id {
                name_id::FAMILY | name_id::TYPOGRAPHIC_FAMILY => {
                    if let Some(text) = name.to_string() {
                        push_unique_ci(&mut families, text);
                    }
                }
                name_id::FULL_NAME | name_id::POST_SCRIPT_NAME => {
                    if let Some(text) = name.to_string() {
                        push_unique_ci(&mut aliases, text);
                    }
                }
                _ => {}
            }
        }
        aliases.retain(|alias| !families.iter().any(|f| f.eq_ignore_ascii_case(alias)));
        if families.is_empty() {
            families.push(family.clone());
        }
        let style = extract_name(&parsed, name_id::TYPOGRAPHIC_SUBFAMILY, name_id::SUBFAMILY);
        let bold = parsed.is_bold();
        let italic = parsed.is_italic();
        self.registered.push(RegisteredFace {
            bytes,
            family: family.clone(),
            families,
            aliases,
            style,
            bold,
            italic,
        });
        self.choices.clear();
        Ok(family)
    }
}

pub(crate) type FaceBytes = Vec<(Arc<[u8]>, u32)>;

pub(crate) fn resolve_face_bytes(
    family: &str,
    bold: bool,
    italic: bool,
    text: &str,
) -> Result<FaceBytes, &'static str> {
    let mut reg = global().lock().unwrap();
    let primary = reg
        .select(family, bold, italic, 0)
        .ok_or("no usable font face")?;
    let mut keys = vec![primary];
    let mut seen_cps = HashSet::<u32>::new();
    for ch in text.chars() {
        let cp = u32::from(ch);
        if cp < 0x20 || !seen_cps.insert(cp) {
            continue;
        }
        if keys.iter().any(|&k| reg.covers(k, cp)) {
            continue;
        }
        if let Some(k) = reg.select(family, bold, italic, cp) {
            if !keys.contains(&k) {
                keys.push(k);
            }
        }
    }
    let mut out = Vec::with_capacity(keys.len());
    for key in keys {
        match key {
            FaceKey::Registered(idx) => {
                out.push((Arc::clone(&reg.registered[idx].bytes), 0));
            }
            FaceKey::System(idx) => {
                let path = reg.system_faces[idx].path.clone();
                let index = reg.system_faces[idx].index;
                let bytes = reg
                    .load_file(&path)
                    .ok_or("failed to read system font file")?;
                out.push((bytes, index));
            }
        }
    }
    Ok(out)
}

fn global() -> &'static Mutex<Registry> {
    static REGISTRY: OnceLock<Mutex<Registry>> = OnceLock::new();
    REGISTRY.get_or_init(|| Mutex::new(Registry::new()))
}

fn error_response(msg: &str, out: &mut usize) -> *mut u8 {
    let mut data = Vec::with_capacity(1 + msg.len());
    data.push(1);
    data.extend_from_slice(msg.as_bytes());
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

/// # Safety
/// `ptr` spans `len` font bytes (TTF/OTF/TTC/WOFF1) and `out` is writable.
#[no_mangle]
pub unsafe extern "C" fn kara_system_add_font(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let bytes = if len == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, len)
    };
    let mut reg = global().lock().unwrap();
    match reg.add_font(bytes) {
        Ok(family) => {
            let mut data = Vec::with_capacity(1 + family.len());
            data.push(0);
            data.extend_from_slice(family.as_bytes());
            *out = data.len();
            Box::into_raw(data.into_boxed_slice()) as *mut u8
        }
        Err(msg) => error_response(msg, &mut *out),
    }
}

/// # Safety
/// `family_ptr` spans `family_len` UTF-8 bytes and `out` is writable.
#[no_mangle]
pub unsafe extern "C" fn kara_system_primary_face(
    family_ptr: *const u8,
    family_len: usize,
    bold: u32,
    italic: u32,
    cp: u32,
    out: *mut usize,
) -> *mut u8 {
    let family_bytes = if family_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(family_ptr, family_len)
    };
    let Ok(family) = str::from_utf8(family_bytes) else {
        return error_response("invalid font family UTF-8", &mut *out);
    };
    let mut reg = global().lock().unwrap();
    let Some(key) = reg.select(family, bold != 0, italic != 0, cp) else {
        return error_response("no usable font face", &mut *out);
    };
    let mut data = Vec::new();
    data.push(0);
    match key {
        FaceKey::Registered(idx) => {
            let face = &reg.registered[idx];
            data.push(1);
            data.extend_from_slice(&0u32.to_le_bytes());
            data.extend_from_slice(&(face.family.len() as u32).to_le_bytes());
            data.extend_from_slice(face.family.as_bytes());
            data.extend_from_slice(&(face.style.len() as u32).to_le_bytes());
            data.extend_from_slice(face.style.as_bytes());
            data.extend_from_slice(&(face.bytes.len() as u32).to_le_bytes());
            data.extend_from_slice(&face.bytes);
        }
        FaceKey::System(idx) => {
            let Some((path_str, index, fam, style)) = reg.system_face_info(idx) else {
                return error_response("no usable font face", &mut *out);
            };
            data.push(0);
            data.extend_from_slice(&index.to_le_bytes());
            data.extend_from_slice(&(fam.len() as u32).to_le_bytes());
            data.extend_from_slice(fam.as_bytes());
            data.extend_from_slice(&(style.len() as u32).to_le_bytes());
            data.extend_from_slice(style.as_bytes());
            data.extend_from_slice(&(path_str.len() as u32).to_le_bytes());
            data.extend_from_slice(path_str.as_bytes());
        }
    }
    data.extend_from_slice(reg.name_match(key, family, cp).as_bytes());
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

/// # Safety
/// `family_ptr` spans `family_len` UTF-8 bytes, `cps_ptr` spans `count` u32 codepoints.
#[no_mangle]
pub unsafe extern "C" fn kara_system_fallbacks(
    family_ptr: *const u8,
    family_len: usize,
    bold: u32,
    italic: u32,
    cps_ptr: *const u32,
    count: usize,
    out: *mut usize,
) -> *mut u8 {
    let family_bytes = if family_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(family_ptr, family_len)
    };
    let Ok(family) = str::from_utf8(family_bytes) else {
        return error_response("invalid font family UTF-8", &mut *out);
    };
    let cps = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(cps_ptr, count)
    };
    let mut reg = global().lock().unwrap();
    let Some(primary) = reg.select(family, bold != 0, italic != 0, 0) else {
        return error_response("no usable font face", &mut *out);
    };
    let mut data = Vec::with_capacity(1 + count * 4);
    data.push(0);
    let mut chosen: HashMap<FaceKey, u32> = HashMap::new();
    for &cp in cps {
        if cp > 0x10ffff {
            return error_response("invalid font selector", &mut *out);
        }
        let sel = if reg.covers(primary, cp) {
            0
        } else {
            match reg.select(family, bold != 0, italic != 0, cp) {
                Some(face) if face == primary => 0,
                Some(face) => *chosen.entry(face).or_insert(cp),
                None => return error_response("no usable font face", &mut *out),
            }
        };
        data.extend_from_slice(&sel.to_le_bytes());
    }
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn system_sans_serif_resolves() {
        let mut reg = Registry::new();
        let key = reg.select("sans-serif", false, false, 0);
        assert!(key.is_some());
    }
}
