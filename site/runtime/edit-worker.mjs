import {loadPyodide} from "./pyodide.mjs";
import {loadCore} from "./wrapper.mjs";

async function fetchAsset(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error(path + " HTTP " + response.status);
  return response;
}

async function initialize(wasm) {
  const [py, core, archive, fonts, script] = await Promise.all([
    loadPyodide(),
    fetchAsset(wasm)
      .then((r) => new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer())
      .then(loadCore),
    fetchAsset("kara_templater.zip").then((r) => r.arrayBuffer()),
    fetchAsset("fonts.json").then((r) => r.json()),
    fetchAsset("execute.py").then((r) => r.text()),
  ]);
  self.karaCore = core;
  py.unpackArchive(archive, "zip");
  py.runPython(script);
  const files = await Promise.all(
    fonts.files.map((name) => fetchAsset("fonts/" + name).then((r) => r.arrayBuffer())),
  );
  return {execute: py.globals.get("execute"), py, core, files, aliases: fonts.aliases};
}

let ready;
self.onmessage = async ({data: job}) => {
  try {
    const {execute, py, core, files, aliases} = await (ready ??= initialize(job.wasm).catch((error) => {
      ready = null;
      throw error;
    }));
    core.clearFonts();
    const userFamilies = new Set();
    const custom = [];
    for (const file of job.fonts) {
      for (const face of core.registerFont(await file.arrayBuffer())) {
        custom.push(face.postScriptName || face.families[0]);
        for (const name of face.families) userFamilies.add(name);
      }
    }
    for (const file of files) core.registerFont(file);
    core.setFontAliases(aliases.filter((alias) => !userFamilies.has(alias.family)));
    const path = job.song ? "song." + job.song.name.split(".").pop().toLowerCase() : "";
    if (path) py.FS.writeFile(path, new Uint8Array(await job.song.arrayBuffer()));
    const result = execute(job.source, path, job.hook, Boolean(job.layout));
    try {
      const [data, width, height, boxes] = result.toJs();
      postMessage({buffer: data.buffer, width, height, custom, boxes: JSON.parse(boxes)}, [data.buffer]);
    } finally {
      result.destroy();
    }
  } catch (error) {
    postMessage({error: String(error)});
  }
};
