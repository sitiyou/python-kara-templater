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
  assert.ok(doc && typeof doc === "object");

  // 2. Track layout
  const layout = core.layoutTracks(
    [{ source: ass, layout: { size: 48, border: 2 }, fonts: [0] }],
    [face]
  );
  assert.equal(layout.tracks.length, 1);
  assert.equal(layout.tracks[0].lines.length, 1);
  assert.equal(layout.conflicts.length, 0);

  // 3. Direct exportTrack -> Hook bytes
  const trackHook = core.exportTrack(
    {
      source: ass,
      layout: { size: 48, border: 2 },
      output: {
        color: 0xffffff00,
        outlineColor: 0x00000000,
        highlight: { type: "wipe", color: 0xffcc0000, reverse: true },
      },
    },
    [face]
  );
  assert.ok(new TextDecoder().decode(trackHook).includes("//!HOOK MAIN"));

  // 4. Unified exportDraws with omitted end (auto-inferred from expanded tracks!)
  const scene = {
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

  // Prepared portable tracks resolve the same phrase and registered shader as desktop.
  const selected = structuredClone(scene);
  selected.materials = {wash: {wgsl: `
    fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
      return vec4<f32>(ink.rgb * (1.0 - 0.5 * ctx.progress), ink.a);
    }`}};
  const span = {line: layout.tracks[0].lines[0].id, phrase: "Hello"};
  selected.draws[0].track.output.effects = [{span, material: {program: "wash"}, clock: "span"}];
  const painted = new core.PreparedScene(selected, [face]);
  try {
    const bytes = painted.compile({start: 1.25, end: 1.75}, false);
    assert.ok(new TextDecoder().decode(bytes).includes("kara_effect_wash"));
  } finally {
    painted.close();
  }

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

  // 6. Custom WGSL ShaderPaint (with arguments) + WGSL ShaderMotion end-to-end in Wasm!
  const wgslScene = {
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
