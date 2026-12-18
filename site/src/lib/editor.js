import {oneDark} from "@codemirror/theme-one-dark";
import {syntaxTree} from "@codemirror/language";
import {basicSetup} from "codemirror";
import {python} from "@codemirror/lang-python";
import {EditorView} from "@codemirror/view";
import {compile, release} from "./edit-runtime.js";
import {compiledPreview, createContext} from "./preview-renderer.js";
import {compileScene} from "./preview-compiler.js";

async function asset(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error(url + " HTTP " + response.status);
  return response;
}

function download(name, data) {
  const a = document.createElement("a");
  a.download = name;
  a.href = URL.createObjectURL(new Blob([data]));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

export async function openEditor(player, transport, signal) {
  const zh = document.documentElement.lang.toLowerCase().startsWith("zh");
  const t = (en, cn) => (zh ? cn : en);
  const url = new URL(player.dataset.resources, document.baseURI);
  const manifest = await (await asset(url)).json();
  const original = await (await asset(new URL(manifest.script, url))).text();
  const worker = new URL("edit-worker.mjs", new URL(manifest.runtime, url));
  signal.throwIfAborted();
  const catalog = player.closest(".catalog");
  const draft = player.drafts?.get(url.href);
  const tools = player.querySelector(".edit-tools");
  const panel = document.createElement("section");
  panel.className = "editor-panel not-content";
  const fields = player.querySelector(".preview-parameters");
  if (fields) fields.hidden = true;
  tools.replaceChildren();
  player.append(panel);
  player.classList.add("editing");
  function button(parent, label, action) {
    const el = document.createElement("button");
    el.type = "button";
    el.textContent = label;
    el.onclick = async () => {
      try {
        await action(el);
      } catch (error) {
        message(String(error), true);
      }
    };
    parent.append(el);
    return el;
  }
  const status = document.createElement("output");
  status.className = "edit-status";
  status.setAttribute("role", "status");
  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle("failure", error);
  }
  const controls = document.createElement("div");
  controls.className = "edit-tools";
  const actions = controls.cloneNode();
  controls.classList.add("fields");
  actions.classList.add("actions");
  panel.append(controls);
  let revision = 0,
    timer,
    song = manifest.acceptsLyrics ? catalog?.song : null,
    media,
    comparison,
    layout = false,
    drawBoxes;
  const fonts = [];
  const view = new EditorView({
    doc: draft ?? original,
    parent: panel,
    extensions: [
      basicSetup,
      oneDark,
      python(),
      EditorView.lineWrapping,
      EditorView.contentAttributes.of({"aria-label": "Python"}),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) {
          player.drafts?.set(url.href, update.state.doc.toString());
          syncFields();
          schedule();
        }
      }),
    ],
  });
  const source = () => view.state.doc.toString();
  const replace = (text) => view.dispatch({changes: {from: 0, to: view.state.doc.length, insert: text}});
  const names = {
    demo_density: t("Density", "粒子密度"),
    demo_lifetime: t("Lifetime", "持续时间"),
    demo_spread: t("Spread", "扩散幅度"),
    demo_width: t("Width", "宽度"),
    demo_softness: t("Softness", "柔边"),
    demo_size: t("Size", "字号"),
    demo_blur: t("Blur", "模糊"),
    demo_border: t("Outline", "描边"),
    demo_seed: t("Seed", "随机种子"),
    demo_angle: t("Angle", "倾角"),
    demo_strength: t("Strength", "强度"),
    demo_spacing: t("Spacing", "间距"),
    demo_opacity: t("Opacity", "不透明度"),
    demo_rotation: t("Rotation", "旋转"),
    demo_feather: t("Feather", "羽化"),
    demo_finish: t("Finish", "结束时间"),
    demo_enter_duration: t("Entrance", "入场时长"),
    demo_exit_duration: t("Exit", "退场时长"),
    sung_color: t("Sung", "唱后颜色"),
    reading_color: t("Ruby", "注音颜色"),
    band_width: t("Width", "扫描线宽度"),
    band_softness: t("Softness", "边缘柔和度"),
  };
  const fieldsByName = new Map();
  for (const spec of manifest.controls) {
    const {key, min, max, step, unit} = spec;
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = key.endsWith("_color") || key.startsWith("demo_tone_") ? "color" : "range";
    if (input.type === "range") Object.assign(input, {min, max, step});
    const value = document.createElement("output");
    label.append(names[key] ?? t("Color ", "颜色 ") + key.split("_").at(-1), input, value);
    controls.append(label);
    fieldsByName.set(key, {input, value, unit});
  }
  function syncFields() {
    if (!fieldsByName.size) return;
    const found = new Map();
    const {state} = view;
    syntaxTree(state).iterate({
      enter({node}) {
        if (node.name !== "AssignStatement") return;
        const name = node.firstChild;
        if (name?.name !== "VariableName") return;
        const key = state.sliceDoc(name.from, name.to);
        const literal = name.nextSibling?.nextSibling;
        if (!literal || literal.nextSibling || found.has(key)) found.set(key, null);
        else found.set(key, literal);
      },
    });
    for (const [key, {input, value, unit}] of fieldsByName) {
      const literal = found.get(key);
      const raw = literal && state.sliceDoc(literal.from, literal.to);
      const color = input.type === "color";
      const valid =
        raw &&
        (color
          ? literal.name === "String" && /^['"]#[0-9a-f]{6}['"]$/i.test(raw)
          : literal.name === "Number" &&
            Number(raw) >= Number(input.min) &&
            Number(raw) <= Number(input.max));
      input.disabled = !valid;
      if (!valid) {
        value.textContent = t("Edit in Python", "请在源码中修改");
        continue;
      }
      input.value = color ? raw.slice(1, -1) : raw;
      value.textContent = color ? input.value : raw + " " + unit;
      input.oninput = () =>
        view.dispatch({
          changes: {
            from: literal.from,
            to: literal.to,
            insert: color ? JSON.stringify(input.value) : input.value,
          },
        });
    }
  }
  syncFields();
  panel.append(actions, status);
  const warning = document.createElement("small");
  warning.textContent = t(
    "Runs Python locally. Only paste code you trust. Edits run automatically.",
    "仅粘贴可信代码。修改后会在本机自动执行 Python。",
  );
  panel.append(warning);

  function schedule() {
    if (signal.aborted) return;
    revision++;
    clearTimeout(timer);
    hook.disabled = true;
    message(t("Pending changes…", "等待更新…"));
    timer = setTimeout(() => run(false), 250);
  }

  async function run(exporting) {
    clearTimeout(timer);
    const id = ++revision;
    const started = performance.now();
    hook.disabled = true;
    message(t("Compiling…", "编译中…"));
    try {
      const result = await compile(player, worker, {
        wasm: manifest.wasm,
        source: source(),
        hook: exporting,
        fonts,
        song,
        layout,
      });
      if (!result || signal.aborted || id !== revision) return;
      let clipped = false;
      if (exporting) download("example.hook", result.buffer);
      else {
        clipped = await transport.replace(result, () => id === revision);
        if (signal.aborted || id !== revision) return;
        rendered = result.buffer;
        displayLayout(result);
      }
      hook.disabled = false;
      message(
        [
          t("Ready", "已更新") + " · " + Math.round(performance.now() - started) + " ms",
          ...result.custom,
          clipped && t("Time adjusted to the new range", "时间已调整到新范围"),
        ]
          .filter(Boolean)
          .join(" · "),
      );
    } catch (error) {
      if (id === revision)
        message(t("Previous preview retained. ", "保留上次成功的画面。") + String(error), true);
    }
  }

  button(tools, t("Previous frame", "上一帧"), () => transport.step(-1));
  button(tools, t("Next frame", "下一帧"), () => transport.step(1));
  let speed = 1;
  const rate = button(tools, "1×", (b) => {
    speed = speed === 0.25 ? 1 : speed / 2;
    b.textContent = speed + "×";
    transport.speed(speed);
  });
  const screen = player.querySelector(".preview-screen");
  function displayLayout({width, height, boxes}) {
    screen.querySelector("svg")?.remove();
    drawBoxes = null;
    if (!boxes.length) return;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    svg.classList.add("layout-overlay");
    const polygons = boxes.map(([window, segments, points]) => {
      const poly = document.createElementNS(ns, "polygon");
      poly.setAttribute("points", points.join(" "));
      svg.append(poly);
      return (time) => {
        poly.style.display = time >= window[0] && time < window[1] ? "" : "none";
        poly.classList.toggle(
          "sung",
          segments.some(([start, end]) => start <= time && time < end),
        );
      };
    });
    screen.append(svg);
    drawBoxes = (time) => polygons.forEach((draw) => draw(time));
    drawBoxes(transport.time);
  }
  if (/\bTrack\b/.test(original))
    button(tools, t("Syllables", "音节边界"), (b) => {
      layout = !layout;
      b.setAttribute("aria-pressed", String(layout));
      schedule();
    });
  let drawComparison, rendered, comparisonContext;
  player.onFrame = (time) => {
    drawBoxes?.(time);
    drawComparison?.(time);
    if (media && Math.abs(media.currentTime - time) > 0.06) media.currentTime = time;
  };
  function removeComparison() {
    drawComparison = null;
    comparison?.dispose();
    comparison = null;
    const canvas = screen.querySelector(".comparison");
    comparisonContext?.destroy();
    comparisonContext = null;
    canvas?.remove();
    screen.classList.remove("comparing");
  }
  const compare = button(
    tools,
    player.dataset.compare ? t("Compare dust", "对比点彩") : t("Compare original", "对比原版"),
    async (b) => {
      if (comparison) {
        removeComparison();
        b.setAttribute("aria-pressed", "false");
        return;
      }
      b.disabled = true;
      try {
        const pinned = catalog?.pinned;
        const {buffer} = pinned ?? (await compileScene(player.dataset.compare || url.href));
        signal.throwIfAborted();
        const canvas = document.createElement("canvas");
        canvas.className = "comparison";
        canvas.width = pinned?.width ?? player.querySelector("canvas").width;
        canvas.height = pinned?.height ?? player.querySelector("canvas").height;
        comparisonContext = await createContext(canvas, false, signal);
        comparison = await compiledPreview(comparisonContext, buffer, signal);
        screen.append(canvas);
        screen.classList.add("comparing");
        screen.dataset.comparison = pinned ? "B · " + pinned.title : b.textContent;
        b.setAttribute("aria-pressed", "true");
        drawComparison = (time) => {
          const frame = pinned
            ? transport.progress * (comparison.frames - 1)
            : (time - comparison.start) * comparison.fps;
          canvas.style.visibility = frame < 0 || frame >= comparison.frames ? "hidden" : "";
          if (frame >= 0 && frame < comparison.frames) comparison.draw(frame);
        };
        player.onFrame(transport.time);
      } catch (error) {
        removeComparison();
        throw error;
      } finally {
        b.disabled = false;
      }
    },
  );
  const wideButton = button(tools, t("Playground", "工作台"), (b) => {
    const wide = player.classList.toggle("expanded");
    b.textContent = wide ? t("Collapse", "收起") : t("Playground", "工作台");
    if (catalog) {
      b.setAttribute("aria-label", b.textContent);
      catalog.querySelector("kara-gallery").dispatchEvent(new Event("catalog-change"));
      if (wide) {
        wideButton.focus();
        if (!revision) run(false);
      } else {
        const opener =
          catalog.querySelector("[data-expand]") ?? player.querySelector(".options button:last-child");
        opener.focus({preventScroll: true});
      }
    }
    view.requestMeasure();
    if (!wide) player.scrollIntoView({block: "nearest"});
  });
  button(actions, t("Run", "运行"), () => run(false));
  const reset = button(actions, t("Reset", "重置"), () => {
    release(player);
    fonts.length = 0;
    if (media) {
      URL.revokeObjectURL(media.src);
      media.remove();
      media = null;
    }
    actions.querySelector("select")?.remove();
    setSong(null);
    replace(original);
    schedule();
  });
  button(actions, t("Copy", "复制"), async () => {
    await navigator.clipboard.writeText(source());
    message(t("Copied", "已复制"));
  });
  button(actions, "↓ .py", () => download("example.py", source()));
  const draftKey = "kara-draft:" + manifest.script;
  button(actions, t("Save draft", "保存草稿"), () => {
    localStorage.setItem(draftKey, source());
    restore.hidden = false;
    message(t("Python saved locally. Files are not stored.", "已在本机保存 Python 源码。未保存导入的文件。"));
  });
  const restore = button(actions, t("Restore draft", "读取草稿"), () => {
    const text = localStorage.getItem(draftKey);
    if (text === null) throw Error(t("Draft unavailable", "草稿已不存在"));
    if (confirm(t("Replace current code and run this local draft?", "替换当前源码并运行本机保存的草稿？")))
      replace(text);
  });
  try {
    restore.hidden = localStorage.getItem(draftKey) === null;
  } catch {
    restore.hidden = true;
  }
  const hook = button(actions, "↓ Hook", () => run(true));
  hook.disabled = true;
  function file(label, accept, use) {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = accept;
    input.onchange = () => {
      if (input.files.length) {
        use(input.files[0]);
        input.value = "";
        schedule();
      }
    };
    button(actions, label, () => input.click());
  }
  file(t("Font", "字体文件"), ".ttf,.otf,.ttc", (f) => fonts.push(f));
  if (window.queryLocalFonts)
    button(actions, t("Local fonts", "本机字体"), async () => {
      const faces = await window.queryLocalFonts();
      if (!faces.length)
        throw Error(t("No fonts available. Check site permissions.", "没有可用字体，请检查站点权限。"));
      const select = document.createElement("select");
      select.add(new Option(t("Select font", "选择字体"), ""));
      for (const face of faces) select.add(new Option(face.fullName, face.postscriptName));
      select.onchange = async () => {
        try {
          if (!select.value) return;
          fonts.push(await faces[select.selectedIndex - 1].blob());
          select.remove();
          schedule();
        } catch (error) {
          message(String(error), true);
        }
      };
      actions.querySelector("select")?.remove();
      actions.append(select);
    });
  file(t("Background", "背景视频"), "video/*", (f) => {
    if (media) URL.revokeObjectURL(media.src);
    else {
      media = document.createElement("video");
      media.muted = true;
      media.playsInline = true;
      media.className = "editor-video";
      screen.prepend(media);
    }
    media.src = URL.createObjectURL(f);
    media.onloadedmetadata = () => {
      media.currentTime = transport.time;
    };
    media.onerror = () => message(t("Cannot decode video", "视频解码失败"), true);
  });
  function setSong(file) {
    song = file;
    const indicator = catalog?.querySelector("[data-song]");
    if (indicator) {
      catalog.song = file;
      indicator.hidden = !file;
      indicator.textContent = file ? t("Lyrics · ", "歌词 · ") + file.name + " ×" : "";
      indicator.onclick = () => {
        setSong(null);
        schedule();
      };
    }
  }
  if (manifest.acceptsLyrics) {
    setSong(song);
    file(t("Lyrics", "歌词"), ".ass,.json", (f) => {
      setSong(f);
    });
  }
  signal.addEventListener(
    "abort",
    () => {
      clearTimeout(timer);
      if (media) URL.revokeObjectURL(media.src);
      release(player);
      removeComparison();
      player.onFrame = null;
      view.destroy();
    },
    {once: true},
  );
  if (player.dataset.compare) compare.click();
  if (catalog) {
    wideButton.dataset.wide = "";
    const heading = document.createElement("div");
    heading.className = "workspace-title";
    const title = document.createElement("strong");
    title.textContent =
      catalog.querySelector("h1").firstChild.textContent.trim() +
      "　/　" +
      catalog.querySelector(".tile.active [data-info] h2").textContent.trim();
    heading.append(title, wideButton);
    player.prepend(heading);
    document.addEventListener(
      "keydown",
      (e) => {
        if (e.key === "Escape" && player.classList.contains("expanded") && !e.defaultPrevented)
          wideButton.click();
      },
      {signal},
    );
    player.querySelector(".preview-controls").append(rate);
    const tabs = document.createElement("div");
    tabs.className = "options";
    const params = button(tabs, t("Parameters", "参数"), () => tab(false));
    const code = button(tabs, t("Edit Python", "源码"), () => tab(true));
    function tab(open) {
      player.classList.toggle("source", open);
      params.setAttribute("aria-pressed", String(!open));
      code.setAttribute("aria-pressed", String(open));
      view.requestMeasure();
      if (open && !revision) run(false);
    }
    const originalButton = button(tabs, compare.textContent, () => compare.click());
    originalButton.className = "compare-tab";
    if (catalog.classList.contains("library")) {
      const head = player.querySelector(".smallhead");
      const pin = button(head, "", async () => {
        if (catalog.pinned) catalog.pinned = null;
        else {
          const canvas = screen.querySelector("canvas");
          const buffer = rendered ?? (await compileScene(url.href)).buffer;
          signal.throwIfAborted();
          catalog.pinned = {
            buffer,
            width: canvas.width,
            height: canvas.height,
            title: head.querySelector("h2").textContent,
          };
        }
        removeComparison();
        compare.setAttribute("aria-pressed", "false");
        pinLabel();
      });
      function pinLabel() {
        const title = catalog.pinned?.title;
        pin.textContent = title ? t("Unpin", "取消固定") : t("Pin", "固定");
        pin.title = title ?? t("Pin the current preview for comparison", "固定当前预览以便跨组件对比");
        compare.textContent = originalButton.textContent = title
          ? t("Compare pin", "对比固定项")
          : t("Compare original", "对比原版");
        originalButton.title = title ?? "";
      }
      pinLabel();
      if (catalog.pinned) compare.click();
    }
    button(tabs, reset.textContent, () => reset.click()).className = "end";
    button(tabs, wideButton.textContent + " ↗", () => wideButton.click());
    tools.before(tabs);
    panel.after(...player.querySelectorAll(":scope > .related"));
    tab(false);
    player.dispatchEvent(new Event("editor-ready"));
    if (song || (draft !== undefined && draft !== original)) await run(false);
  } else await run(false);
}
