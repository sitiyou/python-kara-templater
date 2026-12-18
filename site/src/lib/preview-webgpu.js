const vertex = `
struct Vertex {
  @builtin(position) position: vec4f,
  @location(0) uv: vec2f,
}
@vertex fn main(@builtin(vertex_index) index: u32) -> Vertex {
  let p = vec2f(f32((index << 1u) & 2u), f32(index & 2u));
  return Vertex(vec4f(p * 2.0 - 1.0, 0.0, 1.0), vec2f(p.x, 1.0 - p.y));
}`;

function translator() {
  const worker = new Worker(new URL("./wgsl.worker.js", import.meta.url), {type: "module"});
  const pending = new Map();
  let serial = 0, failure;
  worker.onmessage = ({data: {id, code, error}}) => {
    const task = pending.get(id);
    pending.delete(id);
    if (error) task.reject(Error(error));
    else task.resolve(code);
  };
  worker.onerror = (event) => {
    failure = Error(event.message || "WebGPU shader worker failed");
    for (const task of pending.values()) task.reject(failure);
    pending.clear();
    worker.terminate();
  };
  return (body, uniforms) => new Promise((resolve, reject) => {
    if (failure) return reject(failure);
    const id = ++serial;
    pending.set(id, {resolve, reject});
    worker.postMessage({id, body, uniforms});
  });
}

export function webGPUFactory(device) {
  const format = navigator.gpu.getPreferredCanvasFormat();
  const translate = translator();
  const vertexModule = device.createShaderModule({code: vertex});
  const sampler = device.createSampler({magFilter: "linear", minFilter: "linear"});
  const pipelines = new Map();
  const surfaces = new Set();
  let lost;
  device.lost.then(({message}) => {
    lost = Error("WebGPU device lost: " + message);
    console.error(lost);
    for (const canvas of surfaces) canvas.dispatchEvent(new Event("previewlost"));
  });

  function pipelineFor(body, uniforms) {
    const key = uniforms.join(",") + "\n" + body;
    if (!pipelines.has(key)) {
      const result = translate(body, uniforms).then(code => device.createRenderPipelineAsync({
        layout: "auto",
        vertex: {module: vertexModule, entryPoint: "main"},
        fragment: {module: device.createShaderModule({code}), entryPoint: "main", targets: [{format}]},
      }));
      pipelines.set(key, result);
      if (pipelines.size > 24) pipelines.delete(pipelines.keys().next().value);
    }
    return pipelines.get(key);
  }

  function upload([width, height], pixels, format, stride) {
    const size = [width, height];
    if (width > device.limits.maxTextureDimension2D || height > device.limits.maxTextureDimension2D ||
        pixels.byteLength !== width * height * stride) throw Error("Invalid preview texture dimensions");
    const texture = device.createTexture({
      size, format, usage: GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.COPY_DST,
    });
    device.queue.writeTexture({texture}, pixels, {bytesPerRow: width * stride}, size);
    return texture;
  }

  return (canvas, grid) => {
    if (lost) throw lost;
    const context = canvas.getContext("webgpu");
    if (!context) throw Error("Cannot configure WebGPU canvas");
    context.configure({
      device, format, alphaMode: "premultiplied",
      usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_DST,
    });
    surfaces.add(canvas);
    let retained, encoder, pass, pendingFrame;
    // Presentation discards the swapchain texture. Keep the shared grid's
    // unchanged tiles in a separate attachment and present once per tick.
    function beginFrame(clear) {
      const {width, height} = canvas;
      if (grid && (retained?.width !== width || retained?.height !== height)) {
        retained?.destroy();
        retained = device.createTexture({
          size: [width, height], format, usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_SRC,
        });
        clear = true;
      }
      encoder = device.createCommandEncoder();
      pass = encoder.beginRenderPass({colorAttachments: [{
        view: (retained ?? context.getCurrentTexture()).createView(),
        loadOp: clear ? "clear" : "load", storeOp: "store",
      }]});
    }
    function endFrame() {
      if (!pass) return;
      pass.end();
      if (retained) encoder.copyTextureToTexture(
        {texture: retained}, {texture: context.getCurrentTexture()}, [canvas.width, canvas.height],
      );
      device.queue.submit([encoder.finish()]);
      encoder = pass = null;
      if (grid) {
        pendingFrame = device.queue.onSubmittedWorkDone();
        pendingFrame.then(() => {pendingFrame = null;}, error => {
          pendingFrame = null;
          console.error(error);
        });
      }
    }

    async function compile(data, body, mask, table, signal) {
      const slots = Object.values(data.parameters ?? {});
      const names = slots.flatMap(slot => slot.uniforms);
      const pipeline = await pipelineFor(body, names);
      signal?.throwIfAborted();
      if (lost) throw lost;
      const values = new Float32Array(1 + names.length);
      const resources = [];
      const dispose = () => resources.forEach(resource => resource.destroy());
      try {
        resources.push(upload(data.KARAMASK, mask, "r8unorm", 1));
        resources.push(upload(data.KARADATA, table, "rgba32float", 16));
        const buffer = device.createBuffer({
          label: grid ? "catalog-card" : "main-preview",
          size: values.byteLength, usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
        });
        resources.push(buffer);
        const bindings = device.createBindGroup({
          layout: pipeline.getBindGroupLayout(0),
          entries: [
            {binding: 0, resource: resources[0].createView()},
            {binding: 1, resource: resources[1].createView()},
            {binding: 2, resource: sampler},
            {binding: 3, resource: {buffer}},
          ],
        });
        return {
          location: name => names.indexOf(name) + 1,
          setParameter(slot, channels) {
            slot.locations.forEach((index, i) => {values[index] = channels[i];});
          },
          dispose,
          draw(time, x = 0, y = 0, w = canvas.width, h = canvas.height) {
            if (lost) throw lost;
            values[0] = time;
            device.queue.writeBuffer(buffer, 0, values);
            if (!pass) beginFrame(!grid);
            pass.setPipeline(pipeline);
            pass.setBindGroup(0, bindings);
            pass.setViewport(x, canvas.height - y - h, w, h, 0, 1);
            pass.draw(3);
            if (!grid) endFrame();
          },
        };
      } catch (error) {
        dispose();
        throw error;
      }
    }
    return {
      compile, isContextLost: () => !!lost,
      get busy() {return Boolean(pendingFrame);},
      clear: () => beginFrame(true), present: endFrame,
      destroy() {
        surfaces.delete(canvas);
        retained?.destroy();
        context.unconfigure();
      },
    };
  };
}
