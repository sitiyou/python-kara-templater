// Private interface between the system font libraries and the desktop layout engine.
#pragma once
#include <cstddef>
#include <cstdint>

struct SystemFace {
  void *handle;
  double ascender, descender, cell;
};
struct SystemMetrics { double width, height, descent, baseline; };
struct SystemOptions { double size, sx, sy, spacing, border; bool shapes; };

struct FT_Vector_;
struct GlyphPlacement { double x, y, sx, sy, slant; };
struct GlyphContours {
  const double (*points)[2];
  size_t count;
  const uint8_t *orders;
  size_t segments;
};

struct FontSearch { void *pattern; const char *file; int index; };
extern "C" {
void *kara_registry_new();
void kara_registry_free(void *registry);
void kara_registry_register(void *registry, void *face);
int kara_registry_match(void *registry, void *db, const char *family, bool bold, bool italic, uint32_t cp, void **out);
int kara_registry_fallbacks(void *registry, void *db, const char *family, bool bold, bool italic,
                            const uint32_t *input, size_t count, uint32_t *output);
void kara_face_free(void *face);
int kara_face_score(void *face, const char *family, bool bold, bool italic);
bool kara_platform_search(void *db, const char *family, bool bold, bool italic, uint32_t cp, FontSearch *out);
void kara_platform_search_free(void *pattern);
bool kara_platform_load(void *db, const char *file, int index, void **out);

void *kara_outline_new(GlyphPlacement);
void kara_outline_free(void *);
int kara_outline_move(const FT_Vector_ *, void *);
int kara_outline_line(const FT_Vector_ *, void *);
int kara_outline_quad(const FT_Vector_ *, const FT_Vector_ *, void *);
int kara_outline_cubic(const FT_Vector_ *, const FT_Vector_ *, const FT_Vector_ *, void *);
GlyphContours kara_outline_finish(void *);

int kara_system_layout(void *context, const uint32_t *text, size_t length,
                       const SystemOptions *options, SystemMetrics *metrics, uint32_t *missing);
bool kara_system_face(void *context, uint32_t cp, SystemFace *face);
bool kara_system_has(void *face, uint32_t cp);
bool kara_system_bidi(const uint32_t *text, int n, int *visual, int8_t *levels);
uint32_t kara_system_script(uint32_t cp);
bool kara_system_shape(void *context, void *face, const uint32_t *text, int n,
                       unsigned start, int length, bool rtl, uint32_t script, void *pen);
bool kara_system_glyph(void *pen, uint32_t id, uint32_t cp, int dx, int dy, int advance, bool ink);
bool kara_system_outline(void *context, void *face, uint32_t id, double x, double y);
}
