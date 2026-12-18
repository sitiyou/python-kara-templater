// Minimal single-path WebAssembly binding for kara-core.

const encoder = new TextEncoder();
const decoder = new TextDecoder();

function u32le(value) {
  const buf = new Uint8Array(4);
  new DataView(buf.buffer).setUint32(0, value, true);
  return buf;
}

export async function loadCore(wasmBytes, {onWarning = message => console.warn(message)} = {}) {
  const { instance } = await WebAssembly.instantiate(wasmBytes, {});
  const exports = instance.exports;
  const memory = exports.memory;

  function allocBytes(bytes) {
    const words = Math.max(1, Math.ceil(bytes.length / 8));
    const ptr = exports.kara_alloc(words);
    new Uint8Array(memory.buffer, ptr, bytes.length).set(bytes);
    return { ptr, words, len: bytes.length };
  }

  function freeBytes(alloc) {
    exports.kara_free(alloc.ptr, alloc.words);
  }

  function readStatusBuffer(resPtr, lenPtr) {
    const outLen = new DataView(memory.buffer).getUint32(lenPtr, true);
    try {
      if (outLen === 0) {
        throw new Error("empty native response");
      }
      const raw = new Uint8Array(memory.buffer, resPtr, outLen);
      const status = raw[0];
      const body = raw.subarray(1);
      if (status === 0) {
        return body.slice();
      }
      if (status === 2 && body.byteLength >= 4) {
        const sizeAt = body.byteLength - 4;
        const warningAt = sizeAt - new DataView(body.buffer, body.byteOffset).getUint32(sizeAt, true);
        if (warningAt < 0) throw new Error("invalid native advisory");
        const result = body.slice(0, warningAt);
        onWarning(decoder.decode(body.subarray(warningAt, sizeAt)));
        return result;
      }
      throw new Error(decoder.decode(body) || `native error status ${status}`);
    } finally {
      exports.kara_free_bytes(resPtr, outLen);
    }
  }

  function withOutLen(fn) {
    const slot = exports.kara_alloc(1);
    try {
      const resPtr = fn(slot);
      return readStatusBuffer(resPtr, slot);
    } finally {
      exports.kara_free(slot, 1);
    }
  }

  function withBytes(bytes, fn) {
    const data = allocBytes(bytes);
    try {
      return fn(data.ptr, data.len);
    } finally {
      freeBytes(data);
    }
  }

  function decodeJson(bytes) {
    return JSON.parse(decoder.decode(bytes));
  }

  class FontFace {
    constructor(data, index = 0) {
      if (!Number.isInteger(index) || index < 0 || index > 0xffffffff) {
        throw new RangeError("invalid font index");
      }
      const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
      this._alloc = allocBytes(bytes);
      this.handle = exports.kara_font_new(this._alloc.ptr, bytes.length, index >>> 0);
      if (!this.handle) {
        freeBytes(this._alloc);
        throw new Error("invalid OpenType font data");
      }
    }

    missing(text) {
      if (!this.handle) throw new Error("font face is closed");
      return withBytes(encoder.encode(text), (ptr, len) =>
        decodeJson(withOutLen(out => exports.kara_font_missing(this.handle, ptr, len, out))));
    }

    shapedOutlines(text, size) {
      const run = decodeJson(fontRun(this, text, size, false));
      if (!run) throw new Error("font does not cover the text");
      return run;
    }

    textOutline(text, size) {
      const packet = fontRun(this, text, size, true);
      if (!packet.length) throw new Error("font does not cover the text");
      return packet.slice(32);
    }

    close() {
      if (this.handle) {
        exports.kara_font_free(this.handle);
        freeBytes(this._alloc);
        this.handle = 0;
      }
    }
  }

  function fontRun(face, text, size, path) {
    if (!Number.isFinite(size) || size <= 0) throw new RangeError("invalid font size");
    const options = new Uint8Array(Float64Array.of(size, 100, 100, 0, 0, 0).buffer);
    return withFontTable([face], (faces, count) =>
      withBytes(encoder.encode(text), (ptr, len) =>
        withBytes(options, opts => withOutLen(out => path
          ? exports.kara_font_text_path(faces, count, ptr, len, opts, 0, 5, 65536, out)
          : exports.kara_font_layout(faces, count, 0, 0, ptr, len, opts, 2 | 4 | 16, out)))));
  }

  function withFontTable(faces, fn) {
    const count = faces.length;
    if (count === 0) return fn(0, 0);
    const words = Math.max(1, Math.ceil((count * 4) / 8));
    const ptr = exports.kara_alloc(words);
    try {
      const view = new DataView(memory.buffer);
      for (let i = 0; i < count; i++) {
        const face = faces[i];
        if (!(face instanceof FontFace) || !face.handle) {
          throw new Error("expected an open FontFace from this core");
        }
        view.setUint32(ptr + i * 4, face.handle, true);
      }
      return fn(ptr, count);
    } finally {
      exports.kara_free(ptr, words);
    }
  }

  function packScenePayload(scene) {
    if (scene instanceof Uint8Array) {
      return scene;
    }
    const jsonBytes = encoder.encode(JSON.stringify(scene));
    const out = new Uint8Array(4 + jsonBytes.length);
    out.set(u32le(jsonBytes.length), 0);
    out.set(jsonBytes, 4);
    return out;
  }

  class PreparedScene {
    constructor(scene, faces = []) {
      const payload = allocBytes(packScenePayload(scene));
      let handleSlot;
      try {
        handleSlot = exports.kara_alloc(1);
        withFontTable(faces, (facesPtr, count) => {
          withOutLen((lenSlot) =>
            exports.kara_prepare_draws(payload.ptr, payload.len, lenSlot, facesPtr, count, handleSlot)
          );
        });
        this.handle = new DataView(memory.buffer).getUint32(handleSlot, true);
      } finally {
        freeBytes(payload);
        if (handleSlot !== undefined) exports.kara_free(handleSlot, 1);
      }
    }

    compile(options = {}, resources = false) {
      if (!this.handle) throw new Error("prepared scene is closed");
      const optBytes = allocBytes(encoder.encode(JSON.stringify(options)));
      try {
        return withOutLen((lenSlot) =>
          exports.kara_compile_prepared(optBytes.ptr, optBytes.len, lenSlot, this.handle, resources ? 1 : 0)
        );
      } finally {
        freeBytes(optBytes);
      }
    }

    close() {
      if (this.handle) {
        exports.kara_free_scene(this.handle);
        this.handle = 0;
      }
    }
  }

  return {
    FontFace,
    PreparedScene,
    registerFont(data) {
      return withBytes(new Uint8Array(data), (ptr, len) =>
        decodeJson(withOutLen(out => exports.kara_register_font(ptr, len, out))));
    },
    resolveFont(family, bold = false, italic = false, codepoint = 0, withData = false) {
      if (!Number.isInteger(codepoint) || codepoint < 0 || codepoint > 0x10ffff) {
        throw new RangeError("invalid codepoint");
      }
      const {ptr, ...info} = withBytes(encoder.encode(family), (name, len) =>
        decodeJson(withOutLen(out => exports.kara_resolve_font(name, len, bold, italic, codepoint, out))));
      if (withData) info.data = new Uint8Array(memory.buffer, ptr, info.bytes_len).slice();
      return info;
    },
    setFontAliases(aliases) {
      withBytes(encoder.encode(JSON.stringify(aliases)), (ptr, len) =>
        withOutLen(out => exports.kara_set_font_aliases(ptr, len, out)));
    },
    setFallbacks(names) {
      withBytes(encoder.encode(JSON.stringify(names)), (ptr, len) =>
        withOutLen(out => exports.kara_set_fallbacks(ptr, len, out)));
    },
    clearFonts() {
      exports.kara_clear_fonts();
    },
    portableFonts(json, callerCount = 0) {
      if (!Number.isSafeInteger(callerCount) || callerCount < 0 || callerCount > 0xffffffff) {
        throw new RangeError("invalid font count");
      }
      return withBytes(encoder.encode(json), (ptr, len) => {
        const slot = exports.kara_alloc(1);
        const read = addr => new DataView(memory.buffer).getUint32(addr, true);
        let handle;
        try {
          const body = withOutLen(out => exports.kara_portable_fonts(ptr, len, callerCount, out, slot));
          handle = read(slot);
          const views = exports.kara_portable_font_views(handle, slot);
          const fonts = Array.from({length: read(slot)}, (_, i) => {
            const view = views + 12 * i;
            const data = new Uint8Array(memory.buffer, read(view), read(view + 4)).slice();
            return {data, index: read(view + 8)};
          });
          return {bindings: decodeJson(body), fonts};
        } finally {
          if (handle) exports.kara_free_portable_fonts(handle);
          exports.kara_free(slot, 1);
        }
      });
    },
    exportDraws(scene, faces = []) {
      const payload = allocBytes(packScenePayload(scene));
      try {
        return withFontTable(faces, (facesPtr, count) =>
          withOutLen((lenSlot) =>
            exports.kara_export_draws(payload.ptr, payload.len, lenSlot, facesPtr, count)
          )
        );
      } finally {
        freeBytes(payload);
      }
    },
    sceneResources(scene, faces = []) {
      const payload = allocBytes(packScenePayload(scene));
      try {
        return withFontTable(faces, (facesPtr, count) =>
          withOutLen((lenSlot) =>
            exports.kara_scene_resources(payload.ptr, payload.len, lenSlot, facesPtr, count)
          )
        );
      } finally {
        freeBytes(payload);
      }
    },
    layoutScene(scene, faces = [], { includeSyllables = false, request } = {}) {
      if (includeSyllables && request !== undefined) throw new Error("conflicting layout options");
      const query = includeSyllables ? {type: "layout", syllables: true} : request;
      const bytes = query === undefined ? new Uint8Array() : encoder.encode(JSON.stringify(query));
      return withBytes(packScenePayload(scene), (ptr, len) =>
        withBytes(bytes, (req, size) =>
          withFontTable(faces, (table, count) =>
            decodeJson(withOutLen(out =>
              exports.kara_layout_scene(ptr, len, out, table, count, req, size))))));
    },
    translateWgsl(wgsl, namespace = "kara_effect_user", entry = "main") {
      const parts = [wgsl, namespace, entry].map((s) => encoder.encode(s));
      const total = parts.reduce((acc, p) => acc + 4 + p.length, 0);
      const buf = new Uint8Array(total);
      let off = 0;
      for (const p of parts) {
        buf.set(u32le(p.length), off);
        off += 4;
        buf.set(p, off);
        off += p.length;
      }
      const bytes = allocBytes(buf);
      try {
        const body = withOutLen((lenSlot) => exports.kara_translate(bytes.ptr, bytes.len, lenSlot));
        return decoder.decode(body);
      } finally {
        freeBytes(bytes);
      }
    },
    parseAssDocument(assText) {
      const bytes = allocBytes(encoder.encode(assText));
      try {
        const body = withOutLen((lenSlot) => exports.kara_document(bytes.ptr, bytes.len, lenSlot));
        return JSON.parse(decoder.decode(body));
      } finally {
        freeBytes(bytes);
      }
    },
  };
}
