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

  class FontFace {
    constructor(data, index = 0) {
      const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
      this._alloc = allocBytes(bytes);
      this.handle = exports.kara_font_new(this._alloc.ptr, bytes.length, index >>> 0);
      if (!this.handle) {
        freeBytes(this._alloc);
        throw new Error("invalid OpenType font data");
      }
    }

    close() {
      if (this.handle) {
        exports.kara_font_free(this.handle);
        freeBytes(this._alloc);
        this.handle = 0;
      }
    }
  }

  function withFontTable(faces, fn) {
    const count = faces.length;
    if (count === 0) return fn(0, 0);
    const words = Math.max(1, Math.ceil((count * 4) / 8));
    const ptr = exports.kara_alloc(words);
    const view = new DataView(memory.buffer);
    for (let i = 0; i < count; i++) {
      view.setUint32(ptr + i * 4, faces[i].handle, true);
    }
    try {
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
      const handleSlot = exports.kara_alloc(1);
      try {
        withFontTable(faces, (facesPtr, count) => {
          withOutLen((lenSlot) =>
            exports.kara_prepare_draws(payload.ptr, payload.len, lenSlot, facesPtr, count, handleSlot)
          );
        });
        this.handle = new DataView(memory.buffer).getUint32(handleSlot, true);
      } finally {
        freeBytes(payload);
        exports.kara_free(handleSlot, 1);
      }
    }

    compile(options = {}, resources = false) {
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
    exportTrack(input, bodyFaces, rubyFaces = []) {
      const jsonBytes = allocBytes(encoder.encode(JSON.stringify(input)));
      const allFaces = [...bodyFaces, ...rubyFaces];
      try {
        return withFontTable(allFaces, (facesPtr, count) =>
          withOutLen((lenSlot) =>
            exports.kara_export_ass_track(
              jsonBytes.ptr,
              jsonBytes.len,
              lenSlot,
              facesPtr,
              count,
              bodyFaces.length
            )
          )
        );
      } finally {
        freeBytes(jsonBytes);
      }
    },
    layoutTracks(tracks, faces, { reconcile = true } = {}) {
      const jsonBytes = allocBytes(encoder.encode(JSON.stringify({ tracks, reconcile })));
      try {
        const body = withFontTable(faces, (facesPtr, count) =>
          withOutLen((lenSlot) =>
            exports.kara_layout_tracks(jsonBytes.ptr, jsonBytes.len, lenSlot, facesPtr, count)
          )
        );
        return JSON.parse(decoder.decode(body));
      } finally {
        freeBytes(jsonBytes);
      }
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
