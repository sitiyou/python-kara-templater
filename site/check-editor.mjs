// Exercise the built site with no network or persistent browser permissions.
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {readFile, stat} from "node:fs/promises";
import {resolve, extname} from "node:path";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright-core";

const dist = fileURLToPath(new URL("../build/docs-site/dist/", import.meta.url));
const base = (process.env.DOCS_BASE || "/").replace(/\/$/, "") + "/";
const types = {
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".html": "text/html; charset=utf-8",
  ".css": "text/css",
  ".wasm": "application/wasm",
};
const server = createServer(async (req, res) => {
  try {
    const path = decodeURIComponent(new URL(req.url, "http://localhost").pathname);
    if (!path.startsWith(base)) throw Error();
    let file = resolve(dist, path.slice(base.length));
    if (file !== resolve(dist) && !file.startsWith(dist)) throw Error();
    if ((await stat(file)).isDirectory()) file = resolve(file, "index.html");
    res.setHeader("content-type", types[extname(file)] || "application/octet-stream");
    res.end(await readFile(file));
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const origin = "http://127.0.0.1:" + server.address().port;
const root = origin + base;
const local = process.env.LOCAL_FONTS === "1";
let browser;
try {
  browser = await chromium.launch({
    headless: process.env.HEADED !== "1",
    executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
    args: ["--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({reducedMotion: "reduce", viewport: {width: 960, height: 720}});
  page.setDefaultTimeout(20000);
  const errors = [],
    requests = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.context().route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      errors.push(url.href);
      return route.abort();
    }
    requests.push(url.pathname);
    return route.continue();
  });
  async function ready() {
    await page.waitForFunction(
      () =>
        document.querySelector(".edit-status")?.textContent.match(/^(Ready|已更新)/) ||
        document.querySelector(".edit-status.failure"),
    );
    const status = await page.locator(".edit-status").textContent();
    assert.match(status, /^(Ready|已更新)/);
  }
  const press = (name) => page.getByRole("button", {name, exact: true}).click();
  await page.goto(root + "zh-cn/tutorials/lyric-highlights/");
  await page.locator("kara-example .preview-controls").waitFor();
  assert(!requests.some((url) => url.includes("pyodide")));
  await press("编辑 Python");
  await ready();
  assert.equal(await page.locator(".comparison").count(), 1);
  const before = await page.locator(".preview-screen canvas").first().screenshot();
  await page.locator(".editor-panel input[type=color]").first().fill("#ff0000");
  await page.locator(".editor-panel input[type=range]").first().fill("0.35");
  await ready();
  assert.notDeepEqual(await page.locator(".preview-screen canvas").first().screenshot(), before);
  assert.match(await page.locator(".preview-position").innerText(), /^2.35 /);
  await press("音节边界");
  await ready();
  assert.equal(await page.locator(".layout-overlay polygon").count(), 3);
  const download = async (name) => {
    const waiting = page.waitForEvent("download");
    await press(name);
    return readFile(await (await waiting).path());
  };
  const source = (await download("↓ .py")).toString();
  assert.match(source, /band_width = 0.35/);
  assert.match(source, /#ff0000/);
  const hook = await download("↓ Hook");
  assert(hook.includes("//!HOOK MAIN"));
  await ready();
  await page.locator(".cm-content").click();
  await page.keyboard.press("Control+Home");
  await page.keyboard.insertText("invalid !\n");
  await page.locator(".edit-status.failure").waitFor();
  assert.match(await page.locator(".edit-status").innerText(), /SyntaxError/);
  assert(await page.getByRole("button", {name: "↓ Hook"}).isDisabled());
  await page.keyboard.press("Control+z");
  await ready();
  if (local) {
    const cdp = await page.context().newCDPSession(page);
    const {targetInfo} = await cdp.send("Target.getTargetInfo");
    assert(targetInfo.browserContextId);
    await cdp.send("Browser.grantPermissions", {
      browserContextId: targetInfo.browserContextId,
      origin,
      permissions: ["localFonts"],
    });
    assert.equal(
      await page.evaluate(async () => (await navigator.permissions.query({name: "local-fonts"})).state),
      "granted",
    );
    await press("本机字体");
    await page.locator(".editor-panel select").selectOption("DejaVuSans");
    await page.locator(".edit-status").filter({hasText: "DejaVuSans"}).waitFor();
    await ready();
  }
  await press("保存草稿");
  await press("重置");
  await ready();
  page.once("dialog", (dialog) => dialog.accept());
  await press("读取草稿");
  await ready();
  assert.equal((await download("↓ .py")).toString(), source);
  await page.setViewportSize({width: 390, height: 844});
  await page.goto(root + "playground/?example=wave-sparks");
  await ready();
  assert.match(await page.locator(".cm-content").innerText(), /ShaderMotion/);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({width: 960, height: 720});
  await page.goto(root + "gallery/oblique-fold/");
  await press("Edit Python");
  await ready();
  const picker = page.waitForEvent("filechooser");
  await press("Lyrics");
  const lyrics = {
    name: "sample.json",
    mimeType: "application/json",
    buffer: Buffer.from(
      JSON.stringify({
        width: 640,
        height: 360,
        lines: [
          {
            id: "a",
            text: "星",
            start: 1,
            end: 3,
            units: [{start: 0, end: 1, segments: [{start: 1, end: 3}]}],
          },
        ],
      }),
    ),
  };
  await (await picker).setFiles(lyrics);
  await ready();
  await page.goto(root + "components/#entry-fade");
  await page.locator('[data-inspect="entry-fade"]').click();
  await press("Edit Python");
  await ready();
  await page.locator(".lookup input").fill("sweep-width");
  await page.locator(".active#sweep-width").waitFor();
  const widthField = page.locator(".fields label").filter({hasText: "Width"}).locator("input");
  await widthField.fill("48");
  await ready();
  assert(await page.locator(".cm-editor").isHidden());
  await press("Compare original");
  await page.locator(".comparison").waitFor();
  await press("Playground ↗");
  assert.match((await download("↓ .py")).toString(), /demo_width = 48/);
  await press("Collapse");
  await press("Pin");
  await page.locator(".lookup input").fill("entry-fade");
  await page.locator(".active#entry-fade").waitFor();
  await page.locator(".comparison").waitFor();
  await press("Unpin");
  assert.equal(await page.locator(".comparison").count(), 0);
  await page.locator(".lookup input").fill("sweep-width");
  await ready();
  assert.equal(await widthField.inputValue(), "48");
  await page.setViewportSize({width: 390, height: 844});
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.goto(root + "zh-cn/gallery/");
  await page.locator(".active#oblique-fold").waitFor({state: "attached"});
  await press("明快");
  await page.locator(".active#lollipop").waitFor({state: "attached"});
  assert.equal(await page.locator(".tile:visible").count(), 5);
  await press("下一个");
  await press("编辑模板");
  await ready();
  assert(await page.locator(".expanded .cm-editor").isVisible());
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const galleryPicker = page.waitForEvent("filechooser");
  await press("歌词");
  await (await galleryPicker).setFiles(lyrics);
  await ready();
  await press("收起");
  await press("下一个");
  await ready();
  assert.match(await page.locator("[data-song]").innerText(), /sample.json/);
  await page.locator("[data-song]").click();
  await ready();
  assert(await page.locator("[data-song]").isHidden());
  await page.setViewportSize({width: 960, height: 720});
  await page.goto(root + "caption-lab/");
  await page.locator("#edit-study").click();
  await ready();
  await page.goto(root + "playground/?example=contour-highlight");
  await ready();
  await page.goto(root + "examples/");
  await page.locator("details").filter({hasText: "slit-reveal"}).locator("summary").click();
  await page.locator('kara-example[data-example="slit-reveal"] .preview-controls').waitFor();
  const count = await page.evaluate(async (root) => {
    const entries = await (await fetch(root + "examples.json")).json();
    let worker;
    const seen = new Set();
    for (const [key, {scene}] of Object.entries(entries)) {
      if (seen.has(scene)) continue;
      seen.add(scene);
      const url = root + scene;
      const {wasm, script, runtime} = await (await fetch(url)).json();
      worker ??= new Worker(new URL("edit-worker.mjs", new URL(runtime, url)), {type: "module"});
      const source = await (await fetch(new URL(script, url))).text();
      const result = await new Promise((ok, fail) => {
        const timer = setTimeout(() => fail(Error("Timeout: " + key)), 15000);
        worker.onmessage = (e) => {
          clearTimeout(timer);
          ok(e.data);
        };
        worker.onerror = (e) => fail(Error(e.message));
        worker.postMessage({source, wasm, fonts: [], hook: false});
      });
      if (!result.buffer?.byteLength) throw Error(key + " " + result.error);
    }
    worker.terminate();
    return seen.size;
  }, root);
  assert.deepEqual(errors, []);
  console.log(
    count + " Python previews, source controls, layout, comparison, recovery and Hook export passed",
  );
} finally {
  await browser?.close();
  server.close();
}
