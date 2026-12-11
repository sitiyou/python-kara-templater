import {loadCore} from "../../../native/core/wrapper.mjs";

const runtimes = new Map();
const manifests = new Map();

async function fetchAsset(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Failed to load ${url}: ${response.status}`);
  return response;
}

function loadOnce(cache, key, load) {
  if (!cache.has(key)) {
    cache.set(key, load().catch(error => {
      cache.delete(key);
      throw error;
    }));
  }
  return cache.get(key);
}

async function loadRuntime(url, runtime) {
  const response = await fetchAsset(url);
  const stream = response.body.pipeThrough(new DecompressionStream("gzip"));
  const wasm = await new Response(stream).arrayBuffer();
  return loadCore(wasm, {onWarning: message => { runtime.advisory = message; }});
}

function runtimeFor(url) {
  if (!runtimes.has(url)) {
    const runtime = {fonts: new Map(), advisory: null};
    runtime.core = loadRuntime(url, runtime).catch(error => {
      runtimes.delete(url);
      throw error;
    });
    runtimes.set(url, runtime);
  }
  return runtimes.get(url);
}

self.onmessage = async ({data: {id, url, values}}) => {
  try {
    const manifest = await loadOnce(manifests, url, async () => (await fetchAsset(url)).json());
    const runtimeUrl = new URL(manifest.runtime, url);
    const runtime = runtimeFor(new URL(manifest.wasm, runtimeUrl).href);
    const [core, faces] = await Promise.all([
      runtime.core,
      Promise.all(manifest.fonts.map(name =>
        loadOnce(runtime.fonts, name, async () => {
          const [core, bytes] = await Promise.all([
            runtime.core,
            fetchAsset(new URL("fonts/" + name, runtimeUrl)).then(response => response.arrayBuffer()),
          ]);
          return new core.FontFace(bytes);
        }),
      )),
    ]);

    // The cached manifest stays at its defaults when a player tweaks its own controls.
    const scene = values ? structuredClone(manifest.scene) : manifest.scene;
    const band = scene.draws.map(draw => draw.track?.output?.highlight?.scanline).find(Boolean);
    if (values && band) Object.assign(band, values);
    runtime.advisory = null;
    const {buffer} = core.sceneResources(scene, faces);
    self.postMessage({id, buffer, band, advisory: runtime.advisory}, [buffer]);
  } catch (error) {
    self.postMessage({id, error: String(error)});
  }
};
