import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { loadCore } from "./wrapper.mjs";

const wasmPath = process.argv[2] || path.resolve("build/wasm/kara_core.wasm");
const wasmBytes = fs.readFileSync(wasmPath);
const advisories = [];
const core = await loadCore(wasmBytes, {onWarning: message => advisories.push(message)});

const fontBytes = fs.readFileSync(path.resolve("tests/fonts/DejaVuSans.ttf"));
const face = new core.FontFace(fontBytes, 0);

try {
  assert.deepEqual(face.missing("ABC歌歌"), [0x6b4c]);
  const run = face.shapedOutlines("ABC", 64);
  assert.deepEqual(run.glyphs.map(g => g.cluster), [0, 1, 2]);
  assert.ok(run.baseline > 0 && run.glyphs.every(g => g.id && g.advance && g.contours.length));
  assert.ok(face.textOutline("ABC", 64).length);
  assert.throws(() => face.shapedOutlines("歌", 64), /cover/);
  assert.throws(() => new core.FontFace(fontBytes, -1), /index/);
  assert.throws(() => new core.FontFace(new Uint8Array(10)), /OpenType/);
  const closed = new core.FontFace(fontBytes);
  closed.close();
  assert.throws(() => closed.missing("A"), /closed/);
  assert.throws(() => closed.textOutline("A", 64), /open FontFace/);

  // 1. ASS document parsing
  const ass = `[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\\k50}Hel{\\k50}lo {\\k100}World
`;
  const doc = core.parseAssDocument(ass);
  assert.equal(doc.meta.res_x, 1280);
  const columns = core.parseAssDocument(
    "[Events]\nFormat: Start, End, 2, 1, Text\nDialogue: 0:00:01.00,0:00:02.00,A,B,Hello\n"
  ).records.find(record => Array.isArray(record));
  assert.deepEqual(columns[1].map(([name]) => name), ["Start", "End", "2", "1", "Text"]);

  // 2. Inspect and compile the same scene, with its end inferred from the lyrics.
  const grouped = {
    schemaVersion: 1,
    width: 1280,
    height: 720,
    draws: [{ group: { draws: [{ track: { id: "vocals", source: ass, layout: { size: 48, border: 2 }, fonts: [0] } }] } }],
  };
  const layout = core.layoutScene(grouped, [face]);
  const named = structuredClone(grouped);
  const track = named.draws[0].group.draws[0].track;
  delete track.fonts;
  track.font = "DejaVu Sans";
  track.rubyFont = "DejaVu Sans";
  assert.throws(() => core.layoutScene(named), /unregistered font/);
  const [info] = core.registerFont(fontBytes);
  assert.ok(info.families.includes(track.font));
  assert.equal(info.index, 0);
  assert.deepEqual(core.layoutScene(named), layout);
  const portable = core.portableFonts(JSON.stringify(named), 1);
  assert.equal(portable.fonts.length, 1);
  assert.deepEqual(portable.bindings[0].fonts, [1]);
  assert.deepEqual(portable.bindings[0].ruby, [1]);
  assert.deepEqual(core.exportDraws(named), core.exportDraws(grouped, [face]));
  assert.equal(core.resolveFont(track.font).family, track.font);
  assert.equal(core.resolveFont(track.font).match, "family");
  const alias = {family: "Example", bold: true, italic: false, postScriptName:"DejaVuSans"};
  core.setFontAliases([alias]);
  assert.equal(core.resolveFont("Example",true).match, "alias");
  assert.throws(() => core.resolveFont("Example"), /unregistered/);
  assert.throws(() => core.setFontAliases([alias,alias]), /duplicate/);
  assert.throws(() => core.setFontAliases([{...alias,postScriptName:"Absent"}]), /PostScript/);
  core.setFontAliases([]);
  assert.throws(() => core.resolveFont(track.font, false, false, 0x6642), /U\+6642/);
  const cjk = fs.readFileSync("tests/fonts/KaraTestCJK.ttf");
  core.registerFont(cjk);
  core.setFallbacks(["Kara Test CJK"]);
  assert.equal(core.resolveFont(track.font, false, false, 0x6642).match, "fallback");
  assert.equal(core.resolveFont(track.font, false, false, 0x6642).family, "Kara Test CJK");
  assert.throws(() => core.setFallbacks(["Absent"]), /unregistered/);
  const bilingual = structuredClone(named);
  bilingual.draws[0].group.draws[0].track.source = ass.replace("World", "時");
  assert.ok(core.exportDraws(bilingual).length);
  core.clearFonts();

  // Assemble a TTC with absolute table offsets from the two checked-in faces.
  const header = Buffer.alloc(20);
  header.write("ttcf");
  header.writeUInt32BE(0x10000, 4);
  header.writeUInt32BE(2, 8);
  let offset = header.length;
  const parts = [fontBytes, cjk].map((source, index) => {
    const copy = Buffer.from(source);
    header.writeUInt32BE(offset, 12 + index * 4);
    for (let t = 0; t < copy.readUInt16BE(4); t++) {
      const pos = 20 + 16 * t;
      copy.writeUInt32BE(copy.readUInt32BE(pos) + offset, pos);
    }
    offset += copy.length;
    return copy;
  });
  const collection = Buffer.concat([header, ...parts]);
  assert.equal(core.registerFont(collection).length, 2);
  assert.equal(core.resolveFont("Kara Test CJK").index, 1);
  const second = new core.FontFace(collection, 1);
  assert.deepEqual(second.missing("時"), []);
  second.close();
  assert.throws(() => new core.FontFace(collection, 2), /OpenType/);
  core.clearFonts();
  assert.throws(() => core.layoutScene(named), /unregistered font/);
  assert.deepEqual(layout.tracks[0].path, [0, 0]);
  assert.equal(layout.tracks[0].id, "vocals");
  assert.ok(layout.tracks[0].bodySizeHint > 0);
  assert.equal(layout.tracks.length, 1);
  assert.equal(layout.tracks[0].lines.length, 1);
  assert.equal(layout.conflicts.length, 0);
  assert.equal(layout.tracks[0].lines[0].syllables, undefined);
  assert.deepEqual(core.layoutScene(grouped, [face], {request: {type: "layout"}}), layout);
  const [measured] = core.layoutScene(grouped, [face], { includeSyllables: true }).tracks[0].lines;
  assert.deepEqual(measured.syllables.map(syllable => syllable.segments), [
    [[1, 1.5]], [[1.5, 2]], [[2, 3]],
  ]);
  const duplicate = { ...grouped, draws: [...grouped.draws, ...grouped.draws] };
  assert.throws(() => core.layoutScene(duplicate, [face]), /duplicate track ID: "vocals"/);
  assert.throws(() => core.exportDraws(duplicate, [face]), /duplicate track ID: "vocals"/);
  const echo = { ...grouped.draws[0].group.draws[0].track, id: "echo" };
  const crossGroup = {
    ...grouped,
    draws: [
      { group: { stop: 2.25, draws: grouped.draws[0].group.draws } },
      { group: { first: 1.5, draws: [{ group: { draws: [{ track: echo }] } }] } },
    ],
  };
  const [conflict] = core.layoutScene(crossGroup, [face]).conflicts;
  assert.deepEqual(conflict.window, [1.5, 2.25]);
  assert.deepEqual(conflict.previous.trackPath, [0, 0]);
  assert.deepEqual(conflict.next.trackPath, [1, 0, 0]);
  assert.throws(() => core.exportDraws(crossGroup, [face]), /mandatory lyrics overlap/);
  echo.layoutRole = "overlay";
  assert.deepEqual(core.layoutScene(crossGroup, [face]).conflicts, []);
  assert.ok(core.exportDraws(crossGroup, [face]).length > 0);
  assert.throws(
    () => core.layoutScene({ ...grouped, reconcileTracks: false }, [face]),
    /unknown field `reconcileTracks`/,
  );
  assert.throws(
    () => core.layoutScene({ ...grouped, schemaVersion: undefined }, [face]),
    /missing field `schemaVersion`/,
  );
  assert.throws(
    () => core.exportDraws({ ...grouped, schemaVersion: 2 }, [face]),
    /unsupported scene schemaVersion 2; expected 1/,
  );

  const scene = {
    schemaVersion: 1,
    width: 1280,
    height: 720,
    start: 0.0,
    sourceFps: 60.0,
    paths: {
      star: [
        {
          start: [0, -20],
          segments: [
            [6, -6], [20, 0], [6, 6], [0, 20], [-6, 6], [-20, 0], [-6, -6],
          ],
          closed: true,
        },
      ],
    },
    draws: [
      {
        track: {
          source: ass,
          layout: { size: 48, border: 2 },
          output: { color: 0xffffff00, highlight: { type: "switch", color: 0x00ffcc00 } },
          fonts: [0],
        },
      },
      {
        first: 0.5,
        stop: 2.5,
        transform: [1, 0, 0, 1, 200, 200],
        path: { shape: "star", color: 0xff668800, border: 2, outlineColor: 0x00000000 },
      },
    ],
  };
  const sceneHook = core.exportDraws(scene, [face]);
  assert.ok(new TextDecoder().decode(sceneHook).includes("//!HOOK MAIN"));

  const costly = {
    schemaVersion: 1,
    width: 64, height: 64, end: 2,
    paths: { square: [{start: [0, 0], segments: [[64, 0], [64, 64], [0, 64]], closed: true}] },
    draws: Array.from({length: 129}, () => ({
      first: 1, stop: 2, path: {shape: "square", color: 0xffffffff},
    })),
  };
  const costlyHook = core.exportDraws(costly);
  assert.ok(new TextDecoder().decode(costlyHook).includes("//!HOOK MAIN"));
  assert.equal(costlyHook.byteOffset, 0);
  assert.equal(costlyHook.byteLength, costlyHook.buffer.byteLength);
  assert.equal(advisories.length, 1);
  assert.match(advisories[0], /Estimated frame work peaks at 1\.000s/);

  const duet = structuredClone(scene);
  const duetTrack = duet.draws[0].track;
  const id = layout.tracks[0].lines[0].id;
  duetTrack.layout.track = {linePlacements: {[id]: {kind: "solo", align: "center", anchor: "center"}}};
  duetTrack.output.highlight = {type: "wipe", color: 0xffcc0000};
  duetTrack.output.wipes = [
    {span: {line: id, phrase: "Hello"}, time: [1.2, 2.2], color: 0x00ffcc00, target: "outline"},
  ];
  const [centered] = core.layoutScene(duet, [face]).tracks[0].lines;
  assert.equal(centered.row, null);
  const [x, y, w, h] = centered.bounds;
  assert.equal(x + w / 2, 640);
  assert.equal(y + h / 2, 360);
  assert.ok(new TextDecoder().decode(core.exportDraws(duet, [face])).includes("//!HOOK MAIN"));

  const chapter = structuredClone(scene);
  chapter.draws[0].track.layout.track = {
    chapterCue: {preset: {type: "wipe", steps: 3, stepDurationHint: 0.2}, placement: "inline"},
  };
  const [chapterCue] = core.layoutScene(chapter, [face]).tracks[0].lines[0].cues;
  assert.equal(chapterCue.id, "chapter");
  assert.equal(chapterCue.inline, true);
  assert.equal(chapterCue.lifetime[1], 1);
  assert.ok(new TextDecoder().decode(core.exportDraws(chapter, [face])).includes("//!HOOK MAIN"));

  const clockScene = structuredClone(chapter);
  clockScene.draws[0].track.layout.track.chapterCue = {
    preset: {type: "clock", steps: 3, stepDurationHint: 0.25}, placement: "independent",
  };
  const [clock] = core.layoutScene(clockScene, [face]).tracks[0].lines[0].countIns;
  assert.deepEqual(clock, {id: "chapter", boundaries: [0.25, 0.5, 0.75, 1]});
  assert.deepEqual(core.exportDraws(clockScene, [face]), sceneHook);
  clockScene.draws[0].track.layout.track.chapterCue.preset.step_duration_hint = 0.25;
  assert.throws(() => core.layoutScene(clockScene, [face]), /unknown field `step_duration_hint`/);

  chapter.paths.stamp = [{start: [0.2, 0.1], segments: [[0.8, 0.1], [0.5, 0.9]], closed: true}];
  Object.assign(chapter.draws[0].track.layout.track.chapterCue.preset, {
    shape: "custom", path: "stamp", endOffset: 0.125,
  });
  const [custom] = core.layoutScene(chapter, [face]).tracks[0].lines[0].cues;
  assert.equal(custom.lifetime[1], 1.125);
  assert.equal(custom.parts.length, 6);
  assert.ok(custom.parts.every(part => part.symbol.path === "stamp" && part.clip.length === 2));
  assert.ok(new TextDecoder().decode(core.exportDraws(chapter, [face])).includes("//!HOOK MAIN"));

  const misspelledScanline = structuredClone(scene);
  misspelledScanline.draws[0].track.output.highlight = {
    type: "wipe", color: 0xffcc0000, scanline: {color: 0xffffff00, reading_only: true},
  };
  assert.throws(() => core.exportDraws(misspelledScanline, [face]), /unknown field `reading_only`/);
  assert.throws(() => core.exportDraws({
    ...scene, draws: [{lyricTransform: {source: {line: "a"}, target: {line: "b"}, duraton: 1}}],
  }, [face]), /unknown field `duraton`/);

  // Prepared portable tracks resolve the same phrase and registered shader as desktop.
  const selected = structuredClone(scene);
  selected.materials = {wash: {wgsl: `
    fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
      return vec4<f32>(ink.rgb * (1.0 - 0.5 * ctx.progress), ink.a);
    }`}};
  const span = {line: layout.tracks[0].lines[0].id, phrase: "Hello"};
  selected.draws[0].track.output.effects = [{span, material: {program: "wash"}, clock: "span"}];
  // One shared definition, two independently timed instances on the first syllable.
  const shared = structuredClone(selected);
  const output = shared.draws[0].track.output;
  const record = layout.tracks[0].lines[0].sourceRecord;
  delete output.effects;
  output.animations = {
    definitions: [{material: {program: "wash"}}],
    instances: [[record, 0, 1, 1, 0], [record, 1, 2, 1.25, 0]],
  };
  const expanded = structuredClone(selected);
  expanded.draws[0].track.output.effects = [0, 1].map(i => ({
    span: {line: span.line, bounds: [i, i + 1]}, target: "body",
    material: {program: "wash"}, clockOffset: i * 0.25,
  }));
  assert.deepEqual(core.exportDraws(shared, [face]), core.exportDraws(expanded, [face]));

  const painted = new core.PreparedScene(selected, [face]);
  try {
    const bytes = painted.compile({start: 1.25, end: 1.75}, false);
    assert.ok(new TextDecoder().decode(bytes).includes("kara_effect_wash"));
  } finally {
    painted.close();
  }
  selected.draws[0].track.output.effects[0].material.wipe_mix = 0.5;
  assert.throws(() => new core.PreparedScene(selected, [face]), /unknown field `wipe_mix`/);

  // 5. PreparedScene multi-window compilation
  const prepared = new core.PreparedScene(scene, [face]);
  try {
    const w1 = prepared.compile({ start: 0.0, end: 2.0 }, false);
    const w2 = prepared.compile({ start: 2.0, end: 4.0 }, false);
    const res = prepared.compile({ start: 0.0, end: 2.0 }, true);
    assert.ok(new TextDecoder().decode(w1).includes("//!HOOK MAIN"));
    assert.ok(new TextDecoder().decode(w2).includes("//!HOOK MAIN"));
    assert.ok(res.length > 0);
    assert.equal(res.byteOffset, 0);
    assert.equal(res.byteLength, res.buffer.byteLength);
    const header = new DataView(res.buffer);
    const dataAt = 12 + header.getUint32(0, true) + header.getUint32(4, true) + header.getUint32(8, true);
    assert.equal(dataAt % 4, 0);
    assert.equal(new Float32Array(res.buffer, dataAt)[0], 1);
  } finally {
    prepared.close();
  }
  assert.throws(() => prepared.compile(), /prepared scene is closed/);
  const closedFace = new core.FontFace(fontBytes, 0);
  closedFace.close();
  assert.throws(() => core.layoutScene(scene, [closedFace]), /expected an open FontFace/);

  // 6. Custom WGSL ShaderPaint (with arguments) + WGSL ShaderMotion end-to-end in Wasm!
  const wgslScene = {
    schemaVersion: 1,
    width: 1280,
    height: 720,
    start: 0.0,
    end: 2.0,
    sourceFps: 60.0,
    materials: {
      tint: {
        wgsl: `
fn shade(base: vec4<f32>, ctx: KaraPaintContext, boost: f32) -> vec4<f32> {
    return vec4<f32>(clamp(base.r * boost, 0.0, 1.0), ctx.progress, base.b, base.a);
}
`,
        entry: "shade",
      },
    },
    motions: {
      bob: {
        wgsl: `
fn offset(p: f32, amp: f32) -> vec2<f32> {
    return vec2<f32>(0.0, sin(p * 6.2831853) * amp);
}
`,
        entry: "offset",
        arity: 1,
      },
    },
    draws: [
      {
        first: 0.0,
        stop: 2.0,
        transform: [1, 0, 0, 1, 640, 360],
        motion: { type: "glyph", effect: "bob", start: 0.0, duration: 2.0, parameters: [12.0] },
        materials: [{ program: "tint", start: 0.0, duration: 2.0, arguments: [0.8] }],
        text: { value: "WGSL", size: 48, fonts: [0] },
      },
    ],
  };
  const wgslHook = new TextDecoder().decode(core.exportDraws(wgslScene, [face]));
  assert.ok(wgslHook.includes("//!HOOK MAIN"));
  assert.ok(wgslHook.includes("kara_compile_offset"));

  console.log("Wasm single-path tests passed!");
} finally {
  face.close();
}
