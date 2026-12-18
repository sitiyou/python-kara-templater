import {compileScene} from "./preview-compiler";
import {
  compiledPreview,
  createContext,
  loopFrame,
  observePreviewPixelRatio,
  previewPixelRatio,
} from "./preview-renderer";

class GalleryCards extends HTMLElement {
  connectedCallback() {
    this.lifecycle = new AbortController();
    const {signal} = this.lifecycle;

    const catalog = this.closest(".catalog");
    const previews = new Map();
    const playing = new Set();
    const shown = new Set();
    const grid = this;
    const surface = this.querySelector(".gallery-surface");

    let covered = false;
    let animation = 0;
    let loading = false;
    let scrollTimer = 0;
    let gl;
    let contextLost = false;
    let dirty = true;
    // Bound extra high-DPI work across the entire grid. Use the viewport,
    // not the changing set of visible rows, to keep scale stable when scrolling.
    function gridScale() {
      const area = Math.max(1, grid.clientWidth * innerHeight);
      const budgetScale = Math.floor(Math.sqrt(1_500_000 / area) * 4) / 4;
      return Math.min(previewPixelRatio(), Math.max(1, budgetScale));
    }
    let targetScale = gridScale();
    let scale = targetScale;
    let lastTick = 0;
    let slowFrames = 0;
    let fastFrames = 0;
    let rate = 24;

    function requestTick() {
      if (gl && !signal.aborted && !animation && !document.hidden) animation = requestAnimationFrame(tick);
    }

    function invalidate() {
      dirty = true;
      requestTick();
    }

    function layout() {
      // Anchor to complete visible rows. The canvas scrolls with the grid,
      // so a wheel event alone never reallocates the buffer or redraws stills.
      const bounds = grid.getBoundingClientRect();
      let offset = grid.clientHeight;
      let bottom = 0;
      for (const {element} of shown) {
        const rect = element.getBoundingClientRect();
        offset = Math.min(offset, Math.floor(rect.top - bounds.top));
        bottom = Math.max(bottom, Math.ceil(rect.bottom - bounds.top));
      }
      const width = shown.size ? Math.max(1, grid.clientWidth) : 1;
      const height = shown.size ? Math.max(1, bottom - offset) : 1;
      const pixelWidth = Math.max(1, Math.round(width * scale));
      const pixelHeight = Math.max(1, Math.round(height * scale));
      if (surface.width !== pixelWidth) surface.width = pixelWidth;
      if (surface.height !== pixelHeight) surface.height = pixelHeight;
      surface.style.width = `${width}px`;
      surface.style.height = `${height}px`;
      surface.style.top = `${offset}px`;
      const {left, top} = surface.getBoundingClientRect();
      const clipping = [];
      for (const preview of shown) {
        const rect = preview.element.getBoundingClientRect();
        const x = Math.round(rect.left - left);
        const y = Math.round(rect.top - top);
        const right = Math.round(rect.right - left);
        const bottom = Math.round(rect.top - top + preview.element.clientHeight);
        const radius = preview.radius;
        const {width: sceneWidth, height: sceneHeight} = preview.element.dataset;
        const fit = Math.min(rect.width / sceneWidth, rect.height / sceneHeight) * scale;
        const w = Math.round(sceneWidth * fit),
          h = Math.round(sceneHeight * fit);
        preview.viewport = [
          Math.round(((x + right) * scale - w) / 2),
          pixelHeight - Math.round(((y + bottom) * scale + h) / 2),
          w,
          h,
        ];
        clipping.push(
          `M ${x} ${bottom} V ${y + radius} Q ${x} ${y} ${x + radius} ${y} ` +
            `H ${right - radius} Q ${right} ${y} ${right} ${y + radius} V ${bottom} Z`,
        );
      }
      surface.style.clipPath = clipping.length ? `path("${clipping.join(" ")}")` : "";
      gl.clear();
    }

    function adjustResolution(now) {
      // Use frame delivery as feedback, including on software WebGL. Leave
      // playback clocks and the set of playing cards alone.
      const delta = now - lastTick;
      const steady = lastTick && !dirty && !loading && playing.size;
      slowFrames = steady && delta > 45 ? slowFrames + 1 : 0;
      fastFrames = steady && delta < 35 ? fastFrames + 1 : 0;
      lastTick = playing.size ? now : 0;
      if (slowFrames >= 4 && scale === 1) {
        rate = 15;
      } else if (fastFrames >= 120 && rate === 15) {
        rate = 24;
        fastFrames = 0;
      } else if (slowFrames >= 4 && scale > 1) {
        scale = Math.max(1, scale - 0.25);
        slowFrames = 0;
        dirty = true;
      } else if ((!playing.size || fastFrames >= 120) && scale < targetScale) {
        scale = playing.size ? Math.min(targetScale, scale + 0.25) : targetScale;
        fastFrames = 0;
        dirty = true;
      }
    }

    function tick(now) {
      animation = 0;
      if (document.hidden || !gl) return;
      // Never queue more grid submissions while the GPU is still drawing.
      if (gl.busy) {
        requestTick();
        return;
      }
      adjustResolution(now);
      if (dirty) layout();
      for (const preview of shown) {
        if (playing.has(preview)) {
          // Batch the grid on one clock. Changing the sampling rate must not
          // restart the loop or change the duration of the endpoint holds.
          const fps = preview.hovered && rate === 24 ? 30 : rate;
          const sample = Math.floor(now * fps / 1000);
          if (!dirty && sample === preview.sample && fps === preview.rate) continue;
          preview.sample = sample;
          preview.rate = fps;
          preview.elapsed = Math.max(0, (now - preview.started) / 1000);
        }
        const {scene} = preview;
        const frame = preview.startedOnce
          ? loopFrame(scene, preview.elapsed, preview.hold)
          : Math.min(scene.frames - 1, Math.round(preview.still * scene.fps));
        if (dirty || frame !== preview.frame) {
          scene.draw(frame, ...preview.viewport);
          preview.frame = frame;
        }
      }
      gl.present();
      dirty = false;
      if (playing.size) requestTick();
    }

    function setPlaying(preview, active) {
      if (playing.has(preview) === active) return;
      if (active) {
        preview.started = performance.now() - preview.elapsed * 1000;
        playing.add(preview);
        requestTick();
      } else {
        playing.delete(preview);
      }
    }

    function release(preview) {
      setPlaying(preview, false);
      if (!preview.scene) return;
      shown.delete(preview);
      preview.scene.dispose();
      preview.scene = null;
      preview.frame = undefined;
      invalidate();
    }

    function inView(preview) {
      return preview.intersecting && !preview.element.closest("[hidden]");
    }

    function wantsPlayback(preview) {
      return (
        preview.animated &&
        !covered &&
        !document.hidden &&
        !preview.failed &&
        catalog.dataset.playing === "true" &&
        preview.visible &&
        !preview.element.closest("[hidden]")
      );
    }

    function sync(preview) {
      if (!inView(preview)) release(preview);
      if (!preview.scene) return;
      const active = Boolean(wantsPlayback(preview));
      if (active && !preview.startedOnce) {
        preview.elapsed = preview.offset * preview.scene.duration;
        preview.startedOnce = true;
      }
      setPlaying(preview, active);
    }

    function showAvailability(preview) {
      const unavailable = preview.failed || contextLost;
      preview.status.hidden = !unavailable;
    }

    function report(preview, error) {
      release(preview);
      preview.failed = true;
      showAvailability(preview);
      console.warn(error);
    }

    surface.addEventListener("previewlost", () => {
      contextLost = true;
      for (const preview of previews.values()) {
        release(preview);
        showAvailability(preview);
      }
      gl = null;
    }, {signal});
    surface.addEventListener(
      "webglcontextlost",
      (event) => {
        event.preventDefault();
        contextLost = true;
        gl = null;
        for (const preview of previews.values()) {
          release(preview);
          showAvailability(preview);
        }
        console.warn("Card preview WebGL context lost.");
      },
      {signal},
    );
    surface.addEventListener(
      "webglcontextrestored",
      () => {
        contextLost = false;
        for (const preview of previews.values()) showAvailability(preview);
        pump();
      },
      {signal},
    );

    async function load(preview) {
      try {
        const {buffer} = await compileScene(preview.element.dataset.scene);
        if (signal.aborted || !gl || gl.isContextLost() || document.hidden || !inView(preview)) return;
        const scene = await compiledPreview(gl, buffer, signal);
        if (signal.aborted || !gl || gl.isContextLost() || document.hidden || !inView(preview)) {
          scene.dispose();
          return;
        }
        preview.linked = true;
        preview.scene = scene;
        preview.radius = Math.max(0, parseFloat(getComputedStyle(preview.element).borderTopLeftRadius) - 1);
        shown.add(preview);
        invalidate();
        sync(preview);
      } catch (error) {
        if (!signal.aborted && gl && !gl.isContextLost()) report(preview, error);
      } finally {
        loading = false;
        pump();
      }
    }

    async function pump() {
      if (covered || signal.aborted || contextLost || document.hidden || loading) return;
      const ready = [...previews.values()].filter(
        (preview) => !preview.scene && !preview.failed && (!scrollTimer || preview.linked) && inView(preview),
      );
      if (!ready.length) return;
      try {
        loading = true;
        gl ??= await createContext(surface, true, signal);
      } catch (error) {
        for (const preview of previews.values()) {
          preview.failed = true;
          showAvailability(preview);
        }
        console.warn(error);
        return;
      }
      // Prioritize playback over stills while leaving all visible cards eligible.
      ready.sort((a, b) => Number(Boolean(wantsPlayback(b))) - Number(Boolean(wantsPlayback(a))));
      // A second link can block even the first card's texture upload checks.
      load(ready[0]);
    }

    function update() {
      for (const preview of previews.values()) sync(preview);
      pump();
    }

    catalog.addEventListener("catalog-motion", update, {signal});
    this.addEventListener(
      "catalog-change",
      () => {
        covered = !!catalog.querySelector(".expanded");
        update();
        invalidate();
      },
      {signal},
    );
    document.addEventListener(
      "visibilitychange",
      () => {
        if (document.hidden) {
          cancelAnimationFrame(animation);
          animation = 0;
          lastTick = 0;
        }
        update();
        if (shown.size) invalidate();
      },
      {signal},
    );
    // Defer cold driver work until scrolling settles. Previously linked
    // cards can re-enter immediately without retaining offscreen textures.
    window.addEventListener("scroll", () => {
      clearTimeout(scrollTimer);
      scrollTimer = setTimeout(() => {
        scrollTimer = 0;
        pump();
      }, 110);
    }, {signal, passive: true});
    function resizeGrid() {
      const next = gridScale();
      if (next !== targetScale) scale = targetScale = next;
      invalidate();
    }
    window.addEventListener("resize", resizeGrid, {signal});
    const resize = new ResizeObserver(resizeGrid);
    resize.observe(grid);
    observePreviewPixelRatio(resizeGrid, signal);

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const preview = previews.get(entry.target);
          preview.intersecting = entry.isIntersecting;
          preview.visible = entry.isIntersecting && entry.intersectionRatio >= 0.4;

          sync(preview);
        }
        pump();
      },
      {threshold: [0, 0.4]},
    );

    for (const element of this.querySelectorAll(".card-preview")) {
      const animated = element.dataset.animated === "true";
      const preview = {
        element,
        animated,
        status: element.querySelector(".card-status"),
        hold: Number(element.dataset.hold),
        still: Number(element.dataset.still),
        elapsed: 0,
        offset: (previews.size * 0.382) % 1,
      };
      previews.set(element, preview);
      if (animated) {
        const tile = element.closest(".tile");
        const hover = (event) => {
          preview.hovered = event.type === "pointerenter" && event.pointerType === "mouse";
        };
        tile.addEventListener("pointerenter", hover, {signal});
        tile.addEventListener("pointerleave", hover, {signal});
      }
      observer.observe(element);
    }

    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(scrollTimer);
        observer.disconnect();
        resize.disconnect();
        cancelAnimationFrame(animation);
        for (const preview of previews.values()) release(preview);
        gl?.destroy();
        surface.width = surface.height = 1;
      },
      {once: true},
    );
  }

  disconnectedCallback() {
    this.lifecycle?.abort();
  }
}

customElements.define("kara-gallery", GalleryCards);
