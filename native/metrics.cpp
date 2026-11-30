// Text geometry for authoring. All face and layout state belongs to the Python
// module.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "text/api.h"
#include <fontconfig/fontconfig.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_OUTLINE_H
#include FT_SYNTHESIS_H
#include FT_TRUETYPE_TABLES_H
#include <algorithm>
#include <cmath>
#include <cstring>
#ifdef _WIN32
#include <cstdlib>
#include <filesystem>
#endif
#include <fribidi.h>
#include <hb-ft.h>
#include <hb-ot.h>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

using Code = uint32_t;
struct Face {
  std::string data;
  std::string source;
  FT_Face ft = nullptr;
  hb_font_t *hb = nullptr;
  int ascender = 0;
  int descender = 0;
  ~Face() {
    if (hb)
      hb_font_destroy(hb);
    if (ft)
      FT_Done_Face(ft);
  }
  void initialize() {
    // ASS script pixels scale the Windows cell height, which can exceed the em.
    ascender = ft->ascender;
    descender = ft->descender;
    const auto *os2 = static_cast<const TT_OS2 *>(FT_Get_Sfnt_Table(ft, ft_sfnt_os2));
    if (os2 && os2->version != 0xffff) {
      const int top = static_cast<FT_Short>(os2->usWinAscent);
      const int bottom = static_cast<FT_Short>(os2->usWinDescent);
      if (top + bottom > 0) {
        ascender = top;
        descender = -bottom;
      }
    }
    hb_face_t *face = hb_ft_face_create_referenced(ft);
    hb = hb_font_create(face);
    hb_face_destroy(face);
    hb_ot_font_set_funcs(hb);
  }
  const char *family() const { return ft->family_name ? ft->family_name : ""; }
  const char *style() const { return ft->style_name ? ft->style_name : ""; }
  double height() const {
    return std::max(1, ascender - descender);
  }
};
static void check_match(int status) {
  if (status < 0) throw std::bad_alloc();
  if (status == 0) throw std::runtime_error("no usable font face");
}

struct Fonts {
  FT_Library ft = nullptr;
  std::unique_ptr<FcConfig, decltype(&FcConfigDestroy)> config{nullptr,
                                                               FcConfigDestroy};
  std::unique_ptr<void, decltype(&kara_registry_free)> registry{kara_registry_new(), kara_registry_free};
  Fonts() {
#ifdef _WIN32
    // Repaired wheels can run outside MSYS2, without its fonts.conf.
    if (!std::getenv("FONTCONFIG_FILE")) {
      config.reset(FcConfigCreate());
      if (!config)
        throw std::bad_alloc();
      auto add_directory = [&](const wchar_t *variable, const wchar_t *suffix) {
        if (const auto *root = _wgetenv(variable)) {
          auto path = (std::filesystem::path(root) / suffix).u8string();
          FcConfigAppFontAddDir(
              config.get(), reinterpret_cast<const FcChar8 *>(path.c_str()));
        }
      };
      add_directory(L"WINDIR", L"Fonts");
      add_directory(L"LOCALAPPDATA", L"Microsoft/Windows/Fonts");
    }
#endif
    if (FT_Init_FreeType(&ft))
      throw std::runtime_error("FreeType initialization failed");
  }
  ~Fonts() {
    registry.reset();
    FT_Done_FreeType(ft);
  }
  Face *match(const char *family, bool bold, bool italic, Code cp) {
    void *out = nullptr;
    check_match(kara_registry_match(registry.get(), this, family, bold, italic, cp, &out));
    return static_cast<Face *>(out);
  }
};
void kara_face_free(void *face) { delete static_cast<Face *>(face); }
int kara_face_score(void *handle, const char *family, bool bold, bool italic) {
  const auto *face = static_cast<Face *>(handle);
  if (FcStrCmpIgnoreCase(reinterpret_cast<const FcChar8 *>(family),
                         reinterpret_cast<const FcChar8 *>(face->family()))) return -1;
  return (bool(face->ft->style_flags & FT_STYLE_FLAG_BOLD) == bold) +
         (bool(face->ft->style_flags & FT_STYLE_FLAG_ITALIC) == italic);
}
bool kara_platform_search(void *db, const char *family, bool bold, bool italic, Code cp, FontSearch *out) {
  auto *config = static_cast<Fonts *>(db)->config.get();
  std::unique_ptr<FcPattern, decltype(&FcPatternDestroy)> query(FcPatternCreate(), FcPatternDestroy);
  if (!query) return false;
  FcPatternAddString(query.get(), FC_FAMILY, reinterpret_cast<const FcChar8 *>(family));
  FcPatternAddInteger(query.get(), FC_WEIGHT, bold ? FC_WEIGHT_BOLD : FC_WEIGHT_REGULAR);
  FcPatternAddInteger(query.get(), FC_SLANT, italic ? FC_SLANT_ITALIC : FC_SLANT_ROMAN);
  if (cp) {
    std::unique_ptr<FcCharSet, decltype(&FcCharSetDestroy)> chars(FcCharSetCreate(), FcCharSetDestroy);
    if (!chars) return false;
    FcCharSetAddChar(chars.get(), cp);
    FcPatternAddCharSet(query.get(), FC_CHARSET, chars.get());
  }
  FcConfigSubstitute(config, query.get(), FcMatchPattern);
  FcDefaultSubstitute(query.get());
  FcResult status;
  auto *result = FcFontMatch(config, query.get(), &status);
  out->pattern = result;
  FcChar8 *file;
  if (result && FcPatternGetString(result, FC_FILE, 0, &file) == FcResultMatch) {
    out->file = reinterpret_cast<const char *>(file);
    FcPatternGetInteger(result, FC_INDEX, 0, &out->index);
  }
  return true;
}
void kara_platform_search_free(void *pattern) { FcPatternDestroy(static_cast<FcPattern *>(pattern)); }
bool kara_platform_load(void *db, const char *file, int index, void **out) {
  try {
    auto face = std::make_unique<Face>();
    if (!FT_New_Face(static_cast<Fonts *>(db)->ft, file, index, &face->ft)) {
      face->source = file;
      face->initialize();
      *out = face.release();
    }
    return true;
  } catch (const std::bad_alloc &) {
    return false;
  }
}
static Fonts &fonts(PyObject *module) {
  auto **slot = static_cast<Fonts **>(PyModule_GetState(module));
  if (!*slot)
    *slot = new Fonts();
  return **slot;
}
static PyObject *add_font(PyObject *module, PyObject *args) {
  const char *name, *data;
  Py_ssize_t size;
  if (!PyArg_ParseTuple(args, "sy#", &name, &data, &size))
    return nullptr;
  try {
    auto &db = fonts(module);
    auto face = std::make_unique<Face>();
    face->data.assign(data, size);
    if (FT_New_Memory_Face(db.ft, (const FT_Byte *)face->data.data(), size, 0,
                           &face->ft))
      throw std::runtime_error("invalid or unsupported font data");
    face->initialize();
    const char *family = face->family();
    kara_registry_register(db.registry.get(), face.release());
    return PyUnicode_DecodeUTF8(family, std::strlen(family), "replace");
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
    return nullptr;
  }
}

// Expose the same selected face to the portable shaping engine. Registered
// faces supply their immutable bytes. System faces supply their file and TTC index.
static PyObject *primary_face(PyObject *module, PyObject *args) {
  const char *family;
  int bold, italic;
  unsigned codepoint;
  if (!PyArg_ParseTuple(args, "sppI", &family, &bold, &italic, &codepoint))
    return nullptr;
  try {
    auto *face = fonts(module).match(family, bold, italic, codepoint);
    auto *source = face->data.empty()
        ? PyUnicode_DecodeFSDefault(face->source.c_str())
        : PyBytes_FromStringAndSize(face->data.data(), Py_ssize_t(face->data.size()));
    if (!source)
      return nullptr;
    return Py_BuildValue("(Niss)", source, int(face->ft->face_index), face->family(), face->style());
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
    return nullptr;
  }
}

// Resolve fallback using the same Fontconfig and registered-face priority as
// the primary selection. Each distinct face is identified by one codepoint
// which selects it, so a line never copies a font resource once per glyph.
static PyObject *fallback_selectors(PyObject *module, PyObject *args) {
  const char *family;
  int bold, italic;
  PyObject *codepoints;
  if (!PyArg_ParseTuple(args, "sppO!", &family, &bold, &italic, &PyList_Type, &codepoints))
    return nullptr;
  try {
    auto &db = fonts(module);
    const size_t count = PyList_GET_SIZE(codepoints);
    std::vector<Code> codes(count), selectors(count);
    for (size_t i = 0; i < count; ++i) {
      const auto raw = PyLong_AsUnsignedLong(PyList_GET_ITEM(codepoints, i));
      if (PyErr_Occurred()) return nullptr;
      if (raw > 0x10ffff) {
        PyErr_SetString(PyExc_ValueError, "invalid font selector");
        return nullptr;
      }
      codes[i] = static_cast<Code>(raw);
    }
    check_match(kara_registry_fallbacks(db.registry.get(), &db, family, bold, italic,
                                       codes.data(), codes.size(), selectors.data()));
    std::unique_ptr<PyObject, decltype(&Py_DecRef)> out(PyDict_New(), Py_DecRef);
    if (!out) return nullptr;
    for (size_t i = 0; i < count; ++i) {
      const auto cp = codes[i], selected = selectors[i];
      std::unique_ptr<PyObject, decltype(&Py_DecRef)> key(PyLong_FromUnsignedLong(cp), Py_DecRef);
      std::unique_ptr<PyObject, decltype(&Py_DecRef)> value(PyLong_FromUnsignedLong(selected), Py_DecRef);
      if (!key || !value || PyDict_SetItem(out.get(), key.get(), value.get())) return nullptr;
    }
    return out.release();
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
    return nullptr;
  }
}

struct Glyph {
  Face *face;
  unsigned id;
  double x, y;
};
static PyObject *outline(const Glyph &g, double xscale, double yscale,
                         bool bold, bool italic) {
  auto ft = g.face->ft;
  std::unique_ptr<void, decltype(&kara_outline_free)> pen(kara_outline_new({
      g.x, g.y, xscale / g.face->height(), yscale / g.face->height(),
      italic && !(ft->style_flags & FT_STYLE_FLAG_ITALIC) ? .2 : 0}), kara_outline_free);
  if (!FT_Load_Glyph(ft, g.id, FT_LOAD_NO_SCALE | FT_LOAD_NO_BITMAP) &&
      ft->glyph->format == FT_GLYPH_FORMAT_OUTLINE) {
    auto &shape = ft->glyph->outline;
    if (bold && !(ft->style_flags & FT_STYLE_FLAG_BOLD))
      FT_Outline_Embolden(&shape, ft->units_per_EM / 32);
    FT_Outline_Funcs funcs{kara_outline_move, kara_outline_line, kara_outline_quad, kara_outline_cubic, 0, 0};
    FT_Outline_Decompose(&shape, &funcs, pen.get());
  }
  const auto contours = kara_outline_finish(pen.get());
  PyObject *points = PyTuple_New(contours.count);
  if (!points)
    return nullptr;
  for (size_t i = 0; i < contours.count; i++) {
    auto [x, y] = contours.points[i];
    auto *point = Py_BuildValue("(dd)", x, y);
    if (!point) {
      Py_DECREF(points);
      return nullptr;
    }
    PyTuple_SET_ITEM(points, i, point);
  }
  return Py_BuildValue("(Ny#(dd)(ssid))", points, reinterpret_cast<const char *>(contours.orders),
                       Py_ssize_t(contours.segments), g.x, g.y,
                       g.face->family(), g.face->style(), int(g.id),
                       ft->units_per_EM / g.face->height());
}
struct SystemContext {
  Fonts &db;
  const char *family;
  bool bold, italic, palt;
  double border;
  std::vector<Glyph> glyphs;
};

bool kara_system_face(void *state, uint32_t cp, SystemFace *out) {
  auto &ctx = *static_cast<SystemContext *>(state);
  try {
    auto *face = ctx.db.match(ctx.family, ctx.bold, ctx.italic, cp);
    *out = {face, double(face->ascender), double(face->descender), face->height()};
    return true;
  } catch (const std::bad_alloc &) {
    PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
  }
  return false;
}

bool kara_system_has(void *face, uint32_t cp) {
  return FT_Get_Char_Index(static_cast<Face *>(face)->ft, cp) != 0;
}
bool kara_system_bidi(const uint32_t *text, int n, int *visual, int8_t *levels) {
  FriBidiParType direction = FRIBIDI_PAR_ON;
  return fribidi_log2vis(text, n, &direction, nullptr, visual, nullptr, levels) != 0;
}
uint32_t kara_system_script(uint32_t cp) {
  return hb_unicode_script(hb_unicode_funcs_get_default(), cp);
}
bool kara_system_outline(void *state, void *face, uint32_t id, double x, double y) {
  try {
    static_cast<SystemContext *>(state)->glyphs.push_back({static_cast<Face *>(face), id, x, y});
    return true;
  } catch (const std::bad_alloc &) {
    PyErr_NoMemory();
    return false;
  }
}
bool kara_system_shape(void *state, void *handle, const uint32_t *text, int n, unsigned start,
                       int length, bool rtl, uint32_t script, void *pen) {
  auto &ctx = *static_cast<SystemContext *>(state);
  auto *font = static_cast<Face *>(handle)->hb;
  std::unique_ptr<hb_buffer_t, decltype(&hb_buffer_destroy)> buf(hb_buffer_create(), hb_buffer_destroy);
  hb_buffer_add_codepoints(buf.get(), text, n, start, length);
  hb_buffer_set_direction(buf.get(), rtl ? HB_DIRECTION_RTL : HB_DIRECTION_LTR);
  hb_buffer_set_script(buf.get(), static_cast<hb_script_t>(script));
  hb_buffer_guess_segment_properties(buf.get());
  hb_feature_t features[] = {
      {HB_TAG('k', 'e', 'r', 'n'), 0, 0, ~0u},
      {HB_TAG('p', 'a', 'l', 't'), unsigned(ctx.palt), 0, ~0u}};
  hb_shape(font, buf.get(), features, 2);
  unsigned count;
  auto infos = hb_buffer_get_glyph_infos(buf.get(), &count);
  auto positions = hb_buffer_get_glyph_positions(buf.get(), nullptr);
  for (unsigned i = 0; i < count; ++i) {
    auto &pos = positions[i];
    hb_glyph_extents_t extents;
    const bool ink = ctx.border > 0 && hb_font_get_glyph_extents(font, infos[i].codepoint, &extents)
                     && (extents.width || extents.height);
    if (!kara_system_glyph(pen, infos[i].codepoint, text[infos[i].cluster],
                           pos.x_offset, pos.y_offset, pos.x_advance, ink))
      return false;
  }
  return true;
}

static PyObject *measure(PyObject *module, PyObject *args, bool shapes) {
  const char *family;
  PyObject *text;
  double size, sx, sy, spacing, placement = 0, border = 0;
  int bold, italic, encoding, palt = 0;
  if (!PyArg_ParseTuple(args, shapes ? "sdiidddiU|dp" : "sdiidddiU|dpd", &family, &size, &bold, &italic,
                        &sx, &sy, &spacing, &encoding, &text, &placement,
                        &palt, &border))
    return nullptr;
  if (!(size > 0 && sx > 0 && sy > 0) || !std::isfinite(size * sx) ||
      !std::isfinite(size * sy) || !std::isfinite(placement) ||
      !std::isfinite(spacing) || !std::isfinite(border) || border < 0) {
    PyErr_SetString(PyExc_ValueError,
                    "invalid font size, scale, spacing, placement or outline");
    return nullptr;
  }
  try {
    SystemContext ctx{fonts(module), family, bool(bold), bool(italic), bool(palt), border, {}};
    const auto length = PyUnicode_GET_LENGTH(text);
    std::unique_ptr<Py_UCS4, decltype(&PyMem_Free)> chars(PyUnicode_AsUCS4Copy(text), PyMem_Free);
    if (!chars) return nullptr;
    SystemMetrics metrics{};
    SystemOptions options{size, sx, sy, spacing, border, shapes};
    uint32_t missing = 0;
    int status = kara_system_layout(&ctx, chars.get(), length, &options, &metrics, &missing);
    if (status != 0) {
      if (status == 1)
        PyErr_Format(PyExc_ValueError, "missing glyph for U+%04X after font fallback", missing);
      else if (!PyErr_Occurred())
        PyErr_SetString(PyExc_ValueError, "bidirectional layout failed");
      return nullptr;
    }
    if (!shapes)
      return Py_BuildValue("(dddd)", metrics.width, metrics.height, metrics.descent, 0.);
    using List = std::unique_ptr<PyObject, decltype(&Py_DecRef)>;
    List out(PyList_New(0), Py_DecRef);
    if (!out)
      return nullptr;
    for (auto &glyph : ctx.glyphs) {
      List item(outline(glyph, sx * (size / 100), sy * (size / 100), bold, italic), Py_DecRef);
      if (!item || PyList_Append(out.get(), item.get()) < 0)
        return nullptr;
    }
    return Py_BuildValue("(ddddO)", metrics.width, metrics.height, metrics.descent, metrics.baseline,
                         out.get());
  } catch (const std::bad_alloc &) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError, e.what());
    return nullptr;
  }
}
static PyObject *shape(PyObject *m, PyObject *a) { return measure(m, a, true); }
static PyObject *extents(PyObject *m, PyObject *a) {
  return measure(m, a, false);
}
static void cleanup(void *m) {
  delete *static_cast<Fonts **>(PyModule_GetState(static_cast<PyObject *>(m)));
}
extern "C" PyObject *kara_copy_scene_fields(PyObject *, PyObject *, PyObject *, PyObject *);

static PyObject *copy_scene_fields(PyObject *, PyObject *args) {
  PyObject *source, *names, *changes;
  if (!PyArg_ParseTuple(args, "OO!O!", &source, &PyTuple_Type, &names, &PyDict_Type, &changes))
    return nullptr;
  using Owned = std::unique_ptr<PyObject, decltype(&Py_DecRef)>;
  Owned fields(PyObject_GenericGetDict(source, nullptr), Py_DecRef);
  if (!fields) return nullptr;
  Owned result(kara_copy_scene_fields(source, fields.get(), changes, names), Py_DecRef);
  if (!result) return nullptr;
  if (PyDict_Size(result.get()) != PyTuple_GET_SIZE(names)) {
    PyErr_SetString(PyExc_TypeError, "unknown scene record field");
    return nullptr;
  }
  return result.release();
}
static PyMethodDef methods[] = {
    {"copy_scene_fields", copy_scene_fields, METH_VARARGS, nullptr},
    {"add_font", add_font, METH_VARARGS, nullptr},
    {"fallback_selectors", fallback_selectors, METH_VARARGS, nullptr},
    {"primary_face", primary_face, METH_VARARGS, nullptr},
    {"text_extents", extents, METH_VARARGS, nullptr},
    {"text_shape", shape, METH_VARARGS, nullptr},
    {nullptr, nullptr, 0, nullptr}};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT,
                                 "_text_native",
                                 nullptr,
                                 sizeof(Fonts *),
                                 methods,
                                 nullptr,
                                 nullptr,
                                 nullptr,
                                 cleanup};
PyMODINIT_FUNC PyInit__text_native() { return PyModule_Create(&definition); }
