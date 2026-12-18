// Exercise the packaged compiler, fonts and loop timing from the published site.
import assert from "node:assert/strict";
import {globSync, readFileSync} from "node:fs";
import {dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {gunzipSync} from "node:zlib";
import {loopFrame} from "./src/lib/preview-renderer.js";
import {loadCore} from "../native/core/wrapper.mjs";

const build = fileURLToPath(new URL("../build/docs-site/", import.meta.url));
const dist = resolve(build, "dist");
const gallery = JSON.parse(readFileSync(resolve(build, "gallery.json"), "utf8"));
const {cards} = JSON.parse(readFileSync(resolve(build, "components.json"), "utf8"));
const studies = JSON.parse(readFileSync(resolve(build, "caption-studies.json"), "utf8"));
const tutorials = JSON.parse(readFileSync(resolve(build, "tutorials.json"), "utf8"));
const entries = [...Object.values(tutorials), ...gallery, ...Object.values(cards), ...Object.values(studies)
  .flatMap(study => [study.combined, study.comparison, ...study.steps, ...study.variants.flat()])];
const scenes = [...new Set(entries.map(entry => entry.scene))].sort();
assert.deepEqual(globSync("scenes/*.json", {cwd: dist}).sort(), scenes);
const index = JSON.parse(readFileSync(resolve(dist, "examples.json"), "utf8"));
assert.deepEqual([...new Set(Object.values(index).map(item=>item.scene))].sort(),scenes);
const fontCache = new Map();
const first = JSON.parse(readFileSync(resolve(dist, scenes[0]), "utf8"));
const wasmPath = resolve(dist, dirname(scenes[0]), first.runtime, first.wasm);
const core = await loadCore(gunzipSync(readFileSync(wasmPath)));

try {
  for (const file of scenes) {
    const {scene, runtime, fonts, wasm, script} = JSON.parse(readFileSync(resolve(dist, file), "utf8"));
    assert.equal(resolve(dist, dirname(file), runtime, wasm), wasmPath);
    assert.match(readFileSync(resolve(dist, dirname(file), script), "utf8"), /\bbuild\(\)/, file);
    const faces = fonts.map(font => {
      const path = resolve(dist, dirname(file), runtime, "fonts", font);
      if (!fontCache.has(path)) {
        fontCache.set(path, new core.FontFace(readFileSync(path)));
      }
      return fontCache.get(path);
    });
    const packed = core.sceneResources(scene, faces);
    const header = new DataView(packed.buffer, packed.byteOffset, packed.byteLength);
    const metaLength = header.getUint32(0, true);
    const shaderLength = header.getUint32(4, true);
    const maskLength = header.getUint32(8, true);
    const meta = JSON.parse(new TextDecoder().decode(packed.subarray(12, 12 + metaLength)));
    assert.equal((12 + metaLength + shaderLength + maskLength) % 4, 0, file);
    const tableLength = meta.KARADATA[0] * meta.KARADATA[1] * 16;
    if (!shaderLength || maskLength !== meta.KARAMASK[0] * meta.KARAMASK[1] ||
        packed.length !== 12 + metaLength + shaderLength + maskLength + tableLength) {
      throw new Error(file + ": incomplete WebGL resources");
    }
    assert.equal(meta.time.start, scene.start, file);
    assert.equal(meta.time.end, scene.end, file);
  }
} finally {
  for (const face of fontCache.values()) face.close();
}

const exit = cards["exit-slide-out"];
const {scene} = JSON.parse(readFileSync(resolve(dist, exit.scene), "utf8"));
const clip = {fps: 60, duration: scene.end - scene.start, continuous: true};
const sampleCount = Math.ceil(clip.duration * 30 - 1e-9);
assert.equal(loopFrame(clip, exit.hold - 0.001, exit.hold, 30), 0);
assert.equal(loopFrame(clip, exit.hold + 0.205, exit.hold, 30), 12);
assert.equal(loopFrame(clip, exit.hold + sampleCount / 30 + 0.05, exit.hold, 30), (sampleCount - 1) * 2);
assert.equal(loopFrame(clip, 2 * exit.hold + sampleCount / 30 + 0.001, exit.hold, 30), 0);
console.log(`Compiled ${scenes.length} published scenes for ${entries.length} previews with ${fontCache.size} shared fonts`);
