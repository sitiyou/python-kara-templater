import {compileScene} from "./preview-compiler";
import {compiledPreview, createContext, loopFrame, observePreviewPixelRatio, previewPixelRatio} from "./preview-renderer";

const bandControls = {
  width: {bounds: [1, 100], step: 1}, softness: {bounds: [0, 50], step: 1},
  strength: {bounds: [0, 1], step: 0.01}, color: {},
};

async function loadPreview(gl, base, signal, report, showAdvisory, tunable) {
  let latest = 0, queued = false, lastFrame = 0, disposed = false;
  const values = {};
  const first = await compileScene(base);
  signal.throwIfAborted();
  let current = await compiledPreview(gl, first.buffer, signal);
  showAdvisory(first.advisory);
  if (!first.band || !tunable) return current;
  const parameters = Object.entries(bandControls).map(([key, control]) => {
    const isColor = key === "color", value = first.band[key];
    return {name: "scanline_" + key, key, kind: isColor ? "color" : "float", control,
      defaults: isColor ? [24,16,8].map(shift => ((value >>> shift) & 255) / 255) : [value]};
  });
  async function update() {
    if (queued) return;
    queued = true;
    try {
      let version;
      do {
        version = latest;
        const data = await compileScene(base, values);
        if (signal.aborted || disposed) return;
        if (version === latest) {
          const next = await compiledPreview(gl, data.buffer, signal);
          if (disposed || signal.aborted || version !== latest) {
            next.dispose();
            continue;
          }
          current.dispose();
          current = next;
          current.draw(lastFrame);
          showAdvisory(data.advisory);
        }
      } while (version !== latest);
    } catch (error) { report(error); }
    finally { queued = false; }
  }
  return {...current, parameters, dispose() { disposed = true; current.dispose(); },
    draw(frame) { lastFrame = frame; current.draw(frame); },
    setParameter(slot, channels) {
      const value = slot.kind === "color" ? channels.reduce((n,c) => n * 256 + Math.round(c * 255), 0) * 256 : channels[0];
      if (value === (values[slot.key] ?? first.band[slot.key])) return;
      values[slot.key] = value;
      latest++;
      update();
    }};
}

function rgbToHex(rgb) {
  return "#" + rgb.map((n) => Math.round(n * 255).toString(16).padStart(2, "0")).join("");
}

function hexToRgb(hex) {
  return hex.slice(1).match(/../g).map((channel) => parseInt(channel, 16) / 255);
}

class LivePreview extends HTMLElement {
  connectedCallback() {
    this.gl = null;
    this.startSession();
  }

  disconnectedCallback() {
    this.lifecycle?.abort();
    this.gl?.destroy();
    this.gl = null;
  }

  reloadDemo({resources, still, width, height, accent, title}) {
    this.dataset.resources = resources;
    this.dataset.still = String(still);
    if (accent) this.style.setProperty("--sample-accent", accent);
    const canvas = this.querySelector("canvas");
    if (canvas) {
      if (width) canvas.width = width;
      if (height) canvas.height = height;
      if (title) canvas.setAttribute("aria-label", title);
    }
    this.startSession();
  }

  startSession() {
    this.lifecycle?.abort();
    this.lifecycle = new AbortController();
    this.initialize(this.lifecycle.signal);
  }

  async initialize(signal) {
    const status = this.querySelector(".preview-status");
    const canvas = this.querySelector("canvas");
    let sceneWidth = canvas.width;
    let sceneHeight = canvas.height;
    canvas.style.aspectRatio = `${sceneWidth} / ${sceneHeight}`;
    const controls = this.querySelector(".preview-controls");
    const button = this.querySelector(".preview-play");
    const seek = this.querySelector(".preview-time");
    const position = this.querySelector(".preview-position");
    const parameters = this.querySelector(".preview-parameters");
    const resetButton = this.querySelector(".preview-reset");

    const playText = this.dataset.play || "Play";
    const pauseText = this.dataset.pause || "Pause";
    const unavailableText =
      this.dataset.unavailable ||
      "The live preview is unavailable. You can still read or download the example.";
    const secondsUnit = this.dataset.seconds || "s";

    status.textContent = this.dataset.loading || "Loading preview…";
    status.hidden = false;
    let scene;
    let frame = 0;
    let animation = 0;
    let elapsed = 0;
    const hold = Number(this.dataset.hold ?? 0);

    function setPlaying(active) {
      const label = active ? pauseText : playText;
      button.setAttribute("aria-pressed", String(active));
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
    }

    function pause() {
      cancelAnimationFrame(animation);
      animation = 0;
      setPlaying(false);
    }

    function report(error) {
      if (signal.aborted) return;
      pause();
      console.warn(error);
      status.textContent = unavailableText;
      status.hidden = false;
      controls.hidden = true;
      if (parameters) parameters.hidden = true;
    }

    function showAdvisory(message) {
      status.textContent = message || "";
      status.hidden = !message;
    }

    signal.addEventListener(
      "abort",
      () => {
        pause();
        scene?.dispose();
      },
      {once: true},
    );
    canvas.addEventListener("previewlost", () => report(Error("WebGPU device lost")), {signal});
    canvas.addEventListener(
      "webglcontextlost",
      () => {
        this.gl = null;
        report(new Error("Preview WebGL context lost."));
      },
      {signal},
    );

    try {
      this.gl ??= await createContext(canvas, false, signal);
      scene = await loadPreview(this.gl, this.dataset.resources, signal, report, showAdvisory, Boolean(parameters));
      signal.throwIfAborted();
      let {fps, frames, continuous, duration} = scene;

      function sizeCanvas() {
        const width = Math.max(sceneWidth, Math.round(canvas.getBoundingClientRect().width * previewPixelRatio()));
        const height = Math.round(width * sceneHeight / sceneWidth);
        if (width === canvas.width && height === canvas.height) return false;
        canvas.width = width;
        canvas.height = height;
        return true;
      }

      function resizeCanvas() {
        if (sizeCanvas()) scene.draw(frame);
      }

      const resize = new ResizeObserver(resizeCanvas);
      resize.observe(canvas);
      signal.addEventListener("abort", () => resize.disconnect(), {once: true});
      observePreviewPixelRatio(resizeCanvas, signal);

      const thisPlayer = this;
      function draw(next) {
        frame = next;
        scene.draw(frame);
        seek.value = String(Math.min(Math.floor(frame), frames - 1));
        const pct = continuous ? (frame / fps / duration) * 100
          : frames > 1 ? (frame / (frames - 1)) * 100 : 0;
        seek.style.setProperty("--progress", `${pct.toFixed(2)}%`);
        const absolute = scene.start + frame / fps;
        const time = absolute.toFixed(2);
        thisPlayer.onFrame?.(absolute);
        seek.setAttribute("aria-valuetext", `${time}${secondsUnit}`);
        position.textContent = `${time} / ${(scene.start + duration).toFixed(2)}${secondsUnit}`;
      }

      const catalog = this.closest(".catalog");
      const autoplay = () => catalog?.dataset.playing === "true" && this.dataset.animated === "true";
      let wanted = autoplay();
      let visible = false;
      function syncPlayback() {
        if (signal.aborted) return;
        if (!catalog && (!visible || document.hidden)) wanted = false;
        if (wanted && visible && !document.hidden) {
          if (!animation) play();
        } else if (animation) pause();
      }
      function manualPause() {
        wanted = false;
        pause();
      }
      let speed = 1;
      function play() {
        const start = performance.now() - (hold ? elapsed : frame / fps) * 1000 / speed;
        setPlaying(true);
        function tick(now) {
          elapsed = Math.max(0, (now - start) * speed / 1000);
          const next = hold ? loopFrame(scene, elapsed, hold, 30)
            : continuous ? (elapsed % duration) * fps : Math.floor(elapsed * fps) % frames;
          if (next !== frame) draw(next);
          animation = requestAnimationFrame(tick);
        }
        animation = requestAnimationFrame(tick);
      }

      const still = Math.min(frames - 1, Math.round(Number(this.dataset.still ?? 0) * fps));
      const edit = this.querySelector("[data-edit]");
      if (edit) {
        const transport = {
          step: delta => {manualPause(); draw(Math.max(0, Math.min(frames - 1, frame + delta)));},
          speed: value => {
            speed = value;
            if (animation) {pause(); play();}
          },
          get progress(){return frame/Math.max(1,frames-1);},
          get time() {return scene.start + frame / fps;},
          replace: async ({buffer, width, height}, isCurrent) => {
            const next = await compiledPreview(this.gl, buffer, signal);
            if (signal.aborted || !isCurrent()) {
              next.dispose();
              return;
            }
            const playing = Boolean(animation);
            const time = transport.time;
            pause();
            scene.dispose();
            scene = next;
            ({fps, frames, continuous, duration} = next);
            sceneWidth = width;
            sceneHeight = height;
            canvas.style.aspectRatio = width + " / " + height;
            sizeCanvas();
            seek.max = String(frames - 1);
            const target = Math.round((time - scene.start) * fps);
            draw(Math.min(frames - 1, Math.max(0, target)));
            elapsed = frame / fps + hold;
            showAdvisory(null);
            if (playing) play();
            return target < 0 || target >= frames;
          },
        };
        edit.disabled = false;
        edit.addEventListener("click", async () => {
          if (resetButton && !resetButton.hidden && !confirm(
            document.documentElement.lang.toLowerCase().startsWith("zh")
              ? "编辑器将从示例原始代码开始。放弃当前预览调参？"
              : "The editor starts from the original script. Discard preview adjustments?"
          )) return;
          edit.disabled = true;
          try {
            const {openEditor} = await import("./editor.js");
            if (!signal.aborted) await openEditor(this, transport, signal);
          } catch (error) {
            edit.disabled = false;
            showAdvisory(String(error));
          }
        }, {signal});
        if (this.dataset.open === "true") edit.click();
      }
      const visibility = new IntersectionObserver(([entry]) => {
        visible = entry.isIntersecting;
        syncPlayback();
      });
      visibility.observe(catalog ? canvas : this);
      signal.addEventListener("abort", () => visibility.disconnect(), {once:true});
      const toggle = () => {
        wanted = !animation;
        syncPlayback();
      };
      button.addEventListener("click", toggle, {signal});
      canvas.addEventListener("click", toggle, {signal});
      catalog?.addEventListener("catalog-motion", () => {
        wanted = autoplay();
        syncPlayback();
      }, {signal});
      document.addEventListener("visibilitychange", syncPlayback, {signal});
      seek.addEventListener(
        "input",
        () => {
          manualPause();
          draw(seek.valueAsNumber);
          elapsed = frame / fps + hold;
        },
        {signal},
      );

      if (parameters && scene.parameters.length) {
        const fields = parameters.querySelector(".preview-fields");
        fields.replaceChildren();
        const labels = JSON.parse(this.dataset.labels || "{}");
        const updaters = [];

        const slots = [...scene.parameters].sort((a, b) =>
          (a.control.group || "").localeCompare(b.control.group || "")
          || (a.control.order ?? 0) - (b.control.order ?? 0));
        let currentGroup;
        for (const slot of slots) {
          if (slot.control.group && slot.control.group !== currentGroup) {
            currentGroup = slot.control.group;
            const heading = document.createElement("h3");
            heading.className = "preview-field-group";
            heading.textContent = currentGroup;
            fields.append(heading);
          }
          const label = labels[slot.name] ?? (slot.control.label || slot.name);
          const {bounds, step, unit} = slot.control;
          const readNumber = (value) => `${Number(value.toFixed(4))}${unit ? ` ${unit}` : ""}`;
          if (slot.kind === "vec2") {
            const field = document.createElement("fieldset");
            field.className = "preview-field";
            const legend = document.createElement("legend");
            legend.textContent = label;
            field.append(legend);
            const inputs = ["X", "Y"].map((axis) => {
              const axisLabel = document.createElement("label");
              axisLabel.textContent = axis;
              const input = document.createElement("input");
              input.type = "number";
              input.step = String(step ?? "any");
              if (bounds) [input.min, input.max] = bounds.map(String);
              input.setAttribute("aria-label", `${label} ${axis}`);
              axisLabel.append(input);
              field.append(axisLabel);
              return input;
            });
            const setDefault = () => {
              inputs.forEach((input, index) => (input.value = String(slot.defaults[index])));
              scene.setParameter(slot, slot.defaults);
            };
            setDefault();
            field.addEventListener("input", () => {
              const values = inputs.map((input) => input.valueAsNumber);
              if (inputs.some((input) => !input.validity.valid) || !values.every(Number.isFinite)) return;
              scene.setParameter(slot, values);
              draw(frame);
              if (resetButton) resetButton.hidden = false;
            }, {signal});
            updaters.push(setDefault);
            fields.append(field);
            continue;
          }
          const field = document.createElement("label");
          field.className = "preview-field";
          const head = document.createElement("span");
          head.className = "preview-field-head";
          const name = document.createElement("span");
          name.className = "preview-field-name";
          name.textContent = label;
          const readout = document.createElement("span");
          readout.className = "preview-field-value";
          head.append(name, readout);

          const input = document.createElement("input");
          input.setAttribute("aria-label", label);
          const setDefault = () => {
            if (slot.kind === "color") {
              const hex = rgbToHex(slot.defaults);
              input.value = hex;
              readout.textContent = hex.toUpperCase();
            } else {
              input.value = String(slot.defaults[0]);
              readout.textContent = readNumber(slot.defaults[0]);
            }
            scene.setParameter(slot, slot.defaults);
          };

          if (slot.kind === "color") {
            input.type = "color";
          } else {
            input.type = "range";
            input.min = String(bounds?.[0] ?? Math.min(0, slot.defaults[0]));
            input.max = String(bounds?.[1] ?? Math.max(1, slot.defaults[0]));
            input.step = String(step ?? "0.01");
          }
          setDefault();

          input.addEventListener(
            "input",
            () => {
              const value =
                slot.kind === "color" ? hexToRgb(input.value) : [input.valueAsNumber];
              readout.textContent =
                slot.kind === "color"
                  ? input.value.toUpperCase()
                  : readNumber(input.valueAsNumber);
              scene.setParameter(slot, value);
              draw(frame);
              if (resetButton) resetButton.hidden = false;
            },
            {signal},
          );
          updaters.push(setDefault);
          field.append(head, input);
          fields.append(field);
        }

        if (resetButton) {
          resetButton.hidden = true;
          resetButton.addEventListener(
            "click",
            () => {
              for (const fn of updaters) fn();
              draw(frame);
              resetButton.hidden = true;
            },
            {signal},
          );
        }
        parameters.hidden = false;
      } else if (parameters) {
        parameters.hidden = true;
      }

      seek.max = String(frames - 1);
      frame = still;
      sizeCanvas();
      draw(frame);
      controls.hidden = false;
    } catch (error) {
      report(error);
    }
  }
}

customElements.define("kara-preview", LivePreview);
