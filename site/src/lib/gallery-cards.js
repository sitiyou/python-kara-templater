import {compileScene} from "./preview-compiler";
import {compiledPreview, createContext, loopFrame, observePreviewPixelRatio, previewPixelRatio} from "./preview-renderer";

function setupComponentNavigation(grid, signal, onFilter) {
  const nav = grid.querySelector(".component-index");
  if (!nav) return;

  const toolbar = grid.querySelector(".gallery-toolbar");
  const picker = grid.querySelector("kara-dropdown");
  const pickerMenu = picker.querySelector(".site-dropdown-menu");
  const searchLabel = grid.querySelector(".component-search");
  const search = searchLabel.querySelector("input");
  const status = grid.querySelector(".component-results");
  const motion = toolbar.querySelector("[data-motion]");
  const links = nav.querySelectorAll("a");
  const groups = [...grid.querySelectorAll(".component-section")].map((section) => {
    const id = section.getAttribute("aria-labelledby");
    const category = document.getElementById(id).textContent;
    const cards = [...section.querySelectorAll(".gallery-card")].map((card) => ({
      card,
      terms: `${category} ${card.id} ${card.dataset.search}`.toLowerCase(),
      animated: Boolean(card.querySelector(".card-play")),
    }));
    return {id, section, cards};
  });

  function update(scroll = false) {
    const target = document.getElementById(location.hash.slice(1));
    const match = target?.closest(".component-section");
    const selected = match ?? groups[0].section;
    const category = selected.getAttribute("aria-labelledby");
    const query = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const searching = query.length > 0;
    let count = 0;
    let canPlay = false;
    for (const {section, cards} of groups) {
      const inCategory = section === selected;
      let matches = 0;
      for (const {card, terms, animated} of cards) {
        const visible = searching ? query.every((term) => terms.includes(term)) : inCategory;
        card.hidden = !visible;
        matches += Number(visible);
        canPlay ||= visible && animated;
      }
      section.hidden = matches === 0;
      section.querySelector(".component-section-count").textContent = matches;
      count += matches;
    }
    for (const link of links) {
      if (!searching && link.hash === `#${category}`) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    picker.dataset.value = category;
    status.textContent = !searching ? "" :
      count ? status.dataset.matches.replace("{count}", count) : status.dataset.empty;
    motion.hidden = !canPlay;
    onFilter();
    if (scroll && match) target.scrollIntoView();
  }

  searchLabel.hidden = false;
  picker.hidden = false;
  function measureToolbar() {
    grid.style.setProperty("--component-toolbar-height", `${toolbar.offsetHeight}px`);
  }
  measureToolbar();
  const resize = new ResizeObserver(measureToolbar);
  resize.observe(toolbar);
  signal.addEventListener("abort", () => resize.disconnect(), {once: true});
  search.addEventListener("input", () => update(), {signal});
  grid.addEventListener("click", (event) => {
    if (event.target.closest(".component-index a, .pieces a") && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      search.value = "";
      update();
    }
  }, {signal});
  pickerMenu.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    search.value = "";
    if (location.hash === link.hash) update(true);
    else location.hash = link.hash;
  }, {signal});
  window.addEventListener("hashchange", () => {
    picker.close?.();
    search.value = "";
    update(true);
  }, {signal});
  update(true);
}

const maxLoading = 2;

class GalleryCards extends HTMLElement {
  connectedCallback() {
    this.lifecycle = new AbortController();
    const {signal} = this.lifecycle;
    const motion = this.querySelector("[data-motion]");
    const preference = matchMedia("(prefers-reduced-motion: reduce)");
    const previews = new Map();
    const playing = new Set();
    const shown = new Set();
    const grid = this;
    const surface = this.querySelector(".gallery-surface");
    let autoplay = !preference.matches;
    let animation = 0;
    let loading = 0;
    let gl;
    let contextLost = false;
    let dirty = true;
    let targetScale = previewPixelRatio();
    let scale = targetScale;
    let lastTick = 0;
    let slowFrames = 0;
    let fastFrames = 0;

    function updateButton(preview, active) {
      const {button} = preview;
      if (!button) return;
      const label = active ? button.dataset.pause : button.dataset.play;
      button.setAttribute("aria-label", label);
      button.setAttribute("aria-pressed", String(active));
      button.title = label;
    }

    function requestTick() {
      if (gl && !signal.aborted && !animation && !document.hidden) animation = requestAnimationFrame(tick);
    }

    function invalidate() {
      dirty = true;
      requestTick();
    }

    function layout() {
      // The layer scrolls with its cards. Resize it to the visible slice of the
      // gallery so neither the drawing buffer nor its CSS box spans the page.
      const bounds = grid.getBoundingClientRect();
      const offset = Math.max(0, Math.floor(-bounds.top));
      const bottom = Math.min(grid.clientHeight, Math.ceil(innerHeight - bounds.top));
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
        const px = Math.round(x * scale);
        const py = Math.round(bottom * scale);
        preview.viewport = [px, pixelHeight - py,
          Math.round(right * scale) - px, py - Math.round(y * scale)];
        clipping.push(`M ${x} ${bottom} V ${y + radius} Q ${x} ${y} ${x + radius} ${y} `
          + `H ${right - radius} Q ${right} ${y} ${right} ${y + radius} V ${bottom} Z`);
      }
      surface.style.clipPath = clipping.length ? `path("${clipping.join(" ")}")` : "";
      gl.clear(gl.COLOR_BUFFER_BIT);
    }

    function adjustResolution(now) {
      // Use frame delivery as feedback, including on software WebGL. Leave
      // playback clocks and the set of playing cards alone.
      const delta = now - lastTick;
      const steady = lastTick && !dirty && !loading && playing.size;
      slowFrames = steady && delta > 45 ? slowFrames + 1 : 0;
      fastFrames = steady && delta < 35 ? fastFrames + 1 : 0;
      lastTick = playing.size ? now : 0;
      if (slowFrames >= 4 && scale > 1) {
        scale = Math.max(1, scale - 0.25);
        dirty = true;
      } else if ((!playing.size || fastFrames >= 120) && scale < targetScale) {
        scale = playing.size ? Math.min(targetScale, scale + 0.25) : targetScale;
        dirty = true;
      }
    }

    function tick(now) {
      animation = 0;
      if (document.hidden || !gl) return;
      adjustResolution(now);
      if (dirty) layout();
      for (const preview of shown) {
        if (playing.has(preview)) preview.elapsed = Math.max(0, (now - preview.started) / 1000);
        const {scene} = preview;
        const frame = preview.startedOnce ? loopFrame(scene, preview.elapsed, preview.hold, 30)
          : Math.min(scene.frames - 1, Math.round(preview.still * scene.fps));
        if (dirty || frame !== preview.frame) {
          scene.draw(frame, ...preview.viewport);
          preview.frame = frame;
        }
      }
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
      updateButton(preview, active);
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
      return preview.button && !document.hidden && !preview.failed
        && (preview.intent ?? autoplay) && (preview.visible || preview.manual)
        && !preview.element.closest("[hidden]");
    }

    function sync(preview) {
      if (!inView(preview) && !preview.manual) release(preview);
      if (!preview.scene) return;
      const active = Boolean(wantsPlayback(preview));
      if (active) preview.startedOnce = true;
      setPlaying(preview, active);
    }

    function showAvailability(preview) {
      const unavailable = preview.failed || contextLost;
      preview.status.hidden = !unavailable;
      if (preview.button) preview.button.hidden = Boolean(unavailable);
    }

    function report(preview, error) {
      release(preview);
      preview.failed = true;
      showAvailability(preview);
      console.warn(error);
    }

    surface.addEventListener("webglcontextlost", event => {
      event.preventDefault();
      contextLost = true;
      gl = null;
      for (const preview of previews.values()) {
        release(preview);
        showAvailability(preview);
      }
      console.warn("Card preview WebGL context lost.");
    }, {signal});
    surface.addEventListener("webglcontextrestored", () => {
      contextLost = false;
      for (const preview of previews.values()) showAvailability(preview);
      pump();
    }, {signal});

    async function load(preview) {
      preview.loading = true;
      loading++;
      try {
        const {buffer} = await compileScene(preview.element.dataset.scene);
        if (signal.aborted || !gl || gl.isContextLost() || document.hidden
            || (!inView(preview) && !preview.manual)) return;
        preview.scene = compiledPreview(gl, buffer);
        preview.radius = Math.max(0, parseFloat(getComputedStyle(preview.element.closest(".gallery-card")).borderTopLeftRadius) - 1);
        shown.add(preview);
        invalidate();
        sync(preview);
      } catch (error) {
        if (!signal.aborted && gl && !gl.isContextLost()) report(preview, error);
      } finally {
        preview.loading = false;
        loading--;
        pump();
      }
    }

    function pump() {
      if (signal.aborted || contextLost || document.hidden || loading >= maxLoading) return;
      const ready = [...previews.values()].filter(preview =>
        !preview.scene && !preview.loading && !preview.failed && (inView(preview) || preview.manual));
      if (!ready.length) return;
      try {
        gl ??= createContext(surface, true);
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
      for (const preview of ready.slice(0, maxLoading - loading)) load(preview);
    }

    function update() {
      for (const preview of previews.values()) sync(preview);
      pump();
    }

    function setAutoplay(active) {
      autoplay = active;
      motion.textContent = active ? motion.dataset.pause : motion.dataset.play;
      for (const preview of previews.values()) {
        preview.intent = undefined;
        preview.manual = false;
      }
      update();
    }

    motion.hidden = false;
    motion.addEventListener("click", () => setAutoplay(!autoplay), {signal});
    preference.addEventListener("change", () => setAutoplay(!preference.matches), {signal});
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        cancelAnimationFrame(animation);
        animation = 0;
        lastTick = 0;
      }
      update();
      if (shown.size) invalidate();
    }, {signal});
    window.addEventListener("scroll", invalidate, {signal, passive: true});
    window.addEventListener("resize", invalidate, {signal});
    const resize = new ResizeObserver(invalidate);
    resize.observe(grid);
    observePreviewPixelRatio(() => {
      const next = previewPixelRatio();
      if (next === targetScale) return;
      targetScale = next;
      scale = targetScale;
      invalidate();
    }, signal);

    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        const preview = previews.get(entry.target);
        preview.intersecting = entry.isIntersecting;
        preview.visible = entry.isIntersecting && entry.intersectionRatio >= 0.4;
        preview.manual = false;
        sync(preview);
      }
      pump();
    }, {threshold: [0, 0.4]});

    for (const element of this.querySelectorAll(".card-preview")) {
      const button = element.querySelector(".card-play");
      const preview = {element, button,
        status: element.querySelector(".card-status"), hold: Number(element.dataset.hold),
        still: Number(element.dataset.still), elapsed: 0};
      previews.set(element, preview);
      if (button) {
        updateButton(preview, false);
        button.hidden = false;
        button.addEventListener("click", () => {
          preview.intent = !(playing.has(preview) || (preview.loading && wantsPlayback(preview)));
          preview.manual = preview.intent;
          sync(preview);
          pump();
        }, {signal});
      }
      observer.observe(element);
    }
    setupComponentNavigation(this, signal, () => {
      for (const preview of previews.values()) {
        if (preview.element.closest("[hidden]")) preview.manual = false;
      }
      update();
    });
    setAutoplay(autoplay);

    signal.addEventListener("abort", () => {
      observer.disconnect();
      resize.disconnect();
      cancelAnimationFrame(animation);
      for (const preview of previews.values()) release(preview);
      surface.width = surface.height = 1;
    }, {once: true});
  }

  disconnectedCallback() {
    this.lifecycle?.abort();
  }
}

customElements.define("kara-gallery", GalleryCards);
