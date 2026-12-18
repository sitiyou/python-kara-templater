const vertexSource = `#version 300 es
out vec2 uv;
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  uv = vec2(p.x, 1.0 - p.y);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

const fragmentHeader = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
in vec2 uv;
out vec4 pixel;
uniform sampler2D KARAMASK, KARADATA;
uniform float PTS;
#define HOOKED_pos uv
#define HOOKED_tex(p) vec4(0.0)
#define frame 1
`;

export function previewPixelRatio() {
  return Math.min(2, Math.max(1, window.devicePixelRatio));
}

export function observePreviewPixelRatio(update, signal) {
  function watch() {
    matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`).addEventListener("change", () => {
      watch();
      update();
    }, {once: true, signal});
  }
  watch();
}

let factory;

async function selectRenderer() {
  const requested = new URLSearchParams(location.search).get("renderer") ?? "auto";
  if (requested === "webgl2") return webGLContext;
  if (requested !== "auto" && requested !== "webgpu") throw Error("Unknown renderer: " + requested);
  let device;
  try {
    const adapter = await navigator.gpu?.requestAdapter();
    if (!adapter || adapter.info?.isFallbackAdapter) throw Error("No hardware WebGPU adapter");
    // Chromium on Linux/RDNA 4 reset the graphics queue under a full gallery.
    // Leave forced backends explicit so regression tests never pass via fallback.
    if (requested === "auto" && adapter.info?.architecture === "rdna-4" && /Linux/.test(navigator.userAgent))
      throw Error("WebGPU preview disabled on Linux RDNA 4 after a GPU timeout");
    if (!document.createElement("canvas").getContext("webgpu")) throw Error("No WebGPU canvas support");
    device = await adapter.requestDevice();
  } catch (error) {
    if (requested === "webgpu") throw error;
    console.warn("Using WebGL 2 because WebGPU initialization failed.", error);
    return webGLContext;
  }
  const {webGPUFactory} = await import("./preview-webgpu.js");
  return webGPUFactory(device);
}

export async function createContext(canvas, grid = false, signal) {
  const create = await (factory ??= selectRenderer());
  signal?.throwIfAborted();
  const context = create(canvas, grid);
  canvas.dataset.renderer = create === webGLContext ? "webgl2" : "webgpu";
  return context;
}

function webGLContext(canvas, preserveDrawingBuffer) {
  const gl = canvas.getContext("webgl2", {alpha: true, premultipliedAlpha: true, antialias: false, preserveDrawingBuffer});
  if (!gl) throw new Error("This browser could not start WebGL 2.");
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  return {
    compile: (...args) => createPreview(gl, ...args),
    clear: () => gl.clear(gl.COLOR_BUFFER_BIT),
    present() {},
    isContextLost: () => gl.isContextLost(),
    destroy: () => gl.getExtension("WEBGL_lose_context")?.loseContext(),
  };
}

function makeShader(gl, type, source) {
  const shader = gl.createShader(type);
  if (!shader) throw new Error("Could not allocate a preview shader.");
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

async function makeProgram(gl, fragment, signal) {
  const program = gl.createProgram();
  if (!program) throw new Error("Could not allocate a preview program.");
  const shaders = [];
  try {
    shaders.push(makeShader(gl, gl.VERTEX_SHADER, vertexSource));
    shaders.push(makeShader(gl, gl.FRAGMENT_SHADER, fragment));
    for (const shader of shaders) gl.attachShader(program, shader);
    const parallel = gl.getExtension("KHR_parallel_shader_compile");
    gl.linkProgram(program);
    // LINK_STATUS waits for the driver. Poll completion first on supporting GPUs.
    if (parallel) {
      while (!gl.getProgramParameter(program, parallel.COMPLETION_STATUS_KHR)) {
        if (gl.isContextLost()) throw Error("WebGL context lost during shader compilation.");
        signal?.throwIfAborted();
        await new Promise(requestAnimationFrame);
      }
    }
    signal?.throwIfAborted();
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      throw new Error(shaders.map((shader) => gl.getShaderInfoLog(shader)).filter(Boolean).join("\n")
        || gl.getProgramInfoLog(program) || "Could not link the preview shader.");
    }
    return program;
  } catch (error) {
    gl.deleteProgram(program);
    throw error;
  } finally {
    for (const shader of shaders) gl.deleteShader(shader);
  }
}

function makeTexture(gl, size, data, isMask) {
  const [width, height] = size;
  const limit = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  const bytesPerTexel = isMask ? 1 : 16;
  if (width > limit || height > limit || data.byteLength !== width * height * bytesPerTexel) {
    throw new Error("Invalid or unsupported preview texture size.");
  }
  const texture = gl.createTexture();
  if (!texture) throw new Error("Could not allocate a preview texture.");
  gl.bindTexture(gl.TEXTURE_2D, texture);
  const filter = isMask ? gl.LINEAR : gl.NEAREST;
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  if (isMask) {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, width, height, 0, gl.RED, gl.UNSIGNED_BYTE, data);
  } else {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, width, height, 0, gl.RGBA, gl.FLOAT, data);
  }
  return texture;
}

export async function compiledPreview(context, buffer, signal) {
  const header = new DataView(buffer);
  const metaEnd = 12 + header.getUint32(0, true);
  const fragEnd = metaEnd + header.getUint32(4, true);
  const maskEnd = fragEnd + header.getUint32(8, true);
  const decoder = new TextDecoder();
  const meta = JSON.parse(decoder.decode(new Uint8Array(buffer, 12, metaEnd - 12)));
  const renderer = await context.compile(meta, decoder.decode(new Uint8Array(buffer, metaEnd, fragEnd - metaEnd)),
    new Uint8Array(buffer, fragEnd, maskEnd - fragEnd), new Float32Array(buffer, maskEnd), signal);
  const parameters = Object.entries(meta.parameters ?? {}).map(([name, slot]) => ({
    name,
    kind: slot.kind,
    defaults: slot.default,
    control: slot.control ?? {},
    locations: slot.uniforms.map((symbol) => renderer.location(symbol)),
  }));
  for (const slot of parameters) renderer.setParameter(slot, slot.defaults);
  const continuous = meta.time?.version === 1;
  const [fps, start, duration, frames] = continuous
    ? [meta.previewSeekRate ?? 60, meta.time.start, meta.time.end - meta.time.start,
      Math.ceil((meta.time.end - meta.time.start) * (meta.previewSeekRate ?? 60))]
    : [meta.clock[0], meta.clock[1] / meta.clock[0], meta.clock[2] / meta.clock[0], meta.clock[2]];
  return {
    start, fps, frames, continuous, duration, parameters,
    setParameter: renderer.setParameter,
    dispose: renderer.dispose,
    draw(frame, ...viewport) {
      renderer.draw(continuous ? start + frame / fps : (meta.clock[1] + frame) / fps, ...viewport);
    },
  };
}

async function createPreview(gl, data, frag, mask, table, signal) {
  const materialSlots = Object.entries(data.parameters ?? {});
  const uniforms = materialSlots.flatMap(([, slot]) => slot.uniforms)
    .map((name) => `uniform float ${name};`).join("\n");
  const program = await makeProgram(gl, `${fragmentHeader}${uniforms}\n${frag}\nvoid main() { pixel = hook(); }`, signal);
  const textures = [];
  function dispose() {
    for (const texture of textures) gl.deleteTexture(texture);
    gl.deleteProgram(program);
  }
  try {
    textures.push(makeTexture(gl, data.KARAMASK, mask, true));
    textures.push(makeTexture(gl, data.KARADATA, table, false));
    if (gl.getError() !== gl.NO_ERROR) throw Error("Could not upload preview textures.");
    gl.useProgram(program);
    for (const [unit, name] of ["KARAMASK", "KARADATA"].entries()) {
      gl.uniform1i(gl.getUniformLocation(program, name), unit);
    }
    const timeLocation = gl.getUniformLocation(program, "PTS");
    function setParameter(slot, values) {
      gl.useProgram(program);
      for (const [index, location] of slot.locations.entries()) {
        gl.uniform1f(location, values[index]);
      }
    }
    return {
      location: name => gl.getUniformLocation(program, name),
      setParameter,
      dispose,
      draw(time, x = 0, y = 0, width = gl.drawingBufferWidth, height = gl.drawingBufferHeight) {
        gl.viewport(x, y, width, height);
        gl.useProgram(program);
        for (const [unit, texture] of textures.entries()) {
          gl.activeTexture(gl.TEXTURE0 + unit);
          gl.bindTexture(gl.TEXTURE_2D, texture);
        }
        gl.uniform1f(timeLocation, time);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      },
    };
  } catch (error) {
    dispose();
    throw error;
  }
}

// Match the card loop's sampling rate and its optional first/last frame holds.
export function loopFrame(scene, elapsed, hold = 0, rate = scene.fps) {
  const samples = Math.max(1, Math.ceil(scene.duration * rate - 1e-9));
  const time = elapsed % (samples / rate + 2 * hold) - hold;
  const sample = Math.max(0, Math.min(samples - 1, Math.floor(time * rate)));
  const frame = sample * scene.fps / rate;
  return scene.continuous ? frame : Math.floor(frame);
}
