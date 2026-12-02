// Exercise the packaged compiler and fonts directly from the published static tree.
import {globSync, readFileSync} from "node:fs";
import {dirname, resolve} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";

const dist = fileURLToPath(new URL("../build/docs-site/dist/", import.meta.url));
const {loadCore} = await import(pathToFileURL(resolve(dist, "runtime/wrapper.mjs")));
const core = await loadCore(readFileSync(resolve(dist, "runtime/kara_core.wasm")));
const scenes = globSync("**/scene.json", {cwd: dist});
if (!scenes.length) throw new Error("Missing interactive examples");
for (const file of scenes) {
  const {scene, runtime, fonts} = JSON.parse(readFileSync(resolve(dist, file), "utf8"));
  const faces = [];
  try {
    for (const font of fonts) {
      faces.push(new core.FontFace(readFileSync(resolve(dist, dirname(file), runtime, "fonts", font))));
    }
    const packed = core.sceneResources(scene, faces);
    const header = new DataView(packed.buffer, packed.byteOffset, packed.byteLength);
    const metaLength = header.getUint32(0, true);
    const shaderLength = header.getUint32(4, true);
    const maskLength = header.getUint32(8, true);
    const meta = JSON.parse(new TextDecoder().decode(packed.subarray(12, 12 + metaLength)));
    const tableLength = meta.KARADATA[0] * meta.KARADATA[1] * 16;
    if (!shaderLength || maskLength !== meta.KARAMASK[0] * meta.KARAMASK[1] ||
        packed.length !== 12 + metaLength + shaderLength + maskLength + tableLength) {
      throw new Error(file + ": incomplete WebGL resources");
    }
  } finally {
    for (const face of faces) face.close();
  }
}
console.log(`Compiled ${scenes.length} static examples with the published Wasm bundle`);
