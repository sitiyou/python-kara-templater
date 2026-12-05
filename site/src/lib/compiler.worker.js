// Each open player owns a worker. Closing the player releases its Wasm memory.
let core;
let scene;
let faces;
let band;
let advisory;

async function read(url, json = false) {
  const result = await fetch(url);
  if (!result.ok) throw new Error(`Failed to load ${url}: ${result.status}`);
  return json ? result.json() : result.arrayBuffer();
}

self.onmessage = async ({data}) => {
  try {
    if (data.url) {
      const manifest = await read(data.url, true);
      const runtime = new URL(manifest.runtime, data.url);
      const [{loadCore}, wasm, fontData] = await Promise.all([
        import(/* @vite-ignore */ new URL("wrapper.mjs", runtime).href),
        read(new URL("kara_core.wasm", runtime)),
        Promise.all(manifest.fonts.map(name => read(new URL("fonts/" + name, runtime)))),
      ]);
      core = await loadCore(wasm, {onWarning: message => { advisory = message; }});
      faces = fontData.map(bytes => new core.FontFace(bytes));
      scene = manifest.scene;
      // Track scanlines are geometry parameters. Recompile only when a control changes.
      band = scene.draws.map(draw => draw.track?.output.highlight?.scanline).find(Boolean);
    }
    if (data.values && band) Object.assign(band, data.values);
    advisory = null;
    const bytes = core.sceneResources(scene, faces);
    const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    self.postMessage({id: data.id, buffer, band, advisory}, [buffer]);
  } catch (error) {
    self.postMessage({id: data.id, error: String(error)});
  }
};
