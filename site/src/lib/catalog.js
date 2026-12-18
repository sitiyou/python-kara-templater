function setup(root) {
  const $ = (selector) => root.querySelector(selector);
  const grid = $("kara-gallery");
  const stage = $("[data-stage]");
  const groups = [...root.querySelectorAll("[data-group]")];
  const search = $("input[type=search]");
  const gallery = !search;
  const motion = $("[data-motion]");
  const preference = matchMedia("(prefers-reduced-motion: reduce)");
  const key = "kara-catalog-motion";
  function applyMotion(value) {
    root.dataset.playing = String(value === null ? !preference.matches : value === "play");
    root.dispatchEvent(new Event("catalog-motion"));
  }
  function readMotion() {
    try {
      return localStorage.getItem(key);
    } catch (error) {
      console.error(error);
      return null;
    }
  }
  applyMotion(readMotion());
  motion.hidden = false;
  motion.onclick = () => {
    const value = root.dataset.playing === "true" ? "pause" : "play";
    applyMotion(value);
    localStorage.setItem(key, value);
  };
  preference.addEventListener("change", () => applyMotion(readMotion()));
  window.addEventListener("storage", (event) => {
    if (event.key === key || event.key === null) applyMotion(event.newValue);
  });
  const drafts = new Map();
  const tiles = [...grid.querySelectorAll(".tile")].sort((a, b) => a.style.order - b.style.order);
  const initial = document.getElementById(root.dataset.default);
  const category = (tile) =>
    tile.dataset.collection ?? tile.closest("section").getAttribute("aria-labelledby");
  let group = gallery ? "" : category(initial);
  let current, visible;
  const count = (n) => String(n).padStart(2, "0");

  function select(tile, scroll = false) {
    if (!tile) return;
    const index = visible.indexOf(tile);
    if (gallery) $("[data-position]").textContent = count(index + 1) + " / " + count(visible.length);
    if (tile !== current) {
      current?.classList.remove("active");
      current?.querySelector("button").setAttribute("aria-pressed", "false");
      current = tile;
      tile.classList.add("active");
      tile.querySelector("button").setAttribute("aria-pressed", "true");
      const {scene, still, width, height, animated} = tile.querySelector(".card-preview").dataset;
      const player = $("template").content.querySelector("kara-preview").cloneNode(true);
      Object.assign(player.dataset, {resources: scene, still, animated, open: "true"});
      player.drafts = drafts;
      stage.style.setProperty("--bg", tile.style.getPropertyValue("--bg"));
      const canvas = player.querySelector("canvas");
      Object.assign(canvas, {width, height});
      canvas.setAttribute("aria-label", tile.querySelector(".label").textContent);
      const info = tile.querySelector("[data-info]").cloneNode(true);
      info.hidden = false;
      if (gallery) {
        $("[data-description]").replaceChildren(info);
        $("[data-detail]").href = info.querySelector("a").href;
        const edit = $("[data-expand]");
        edit.disabled = true;
        player.addEventListener("editor-ready", () => {
          edit.disabled = false;
          edit.onclick = () => player.querySelector("[data-wide]").click();
        });
      } else {
        player.querySelector(".edit-tools").before(info);
        player.append(info.querySelector(".related"));
      }
      stage.replaceChildren(player);
    }
    if (scroll) (gallery ? $(".feature") : stage).scrollIntoView({block: "nearest"});
  }

  function filter(preferred) {
    const query = search?.value.trim().toLowerCase();
    for (const btn of groups) {
      const on = !query && group === btn.dataset.group;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
      if (on && search)
        $("[data-group-name]").textContent =
          btn.querySelector(".side-label")?.textContent ?? btn.firstChild.textContent;
    }
    if (query) $("[data-group-name]").textContent = $("[data-group-name]").dataset.results;
    visible = tiles.filter((tile) => {
      tile.hidden = query
        ? !tile.dataset.search.toLowerCase().includes(query)
        : !!group && category(tile) !== group;
      return !tile.hidden;
    });
    for (const section of grid.querySelectorAll(".component-section"))
      section.hidden = !section.querySelector(".tile:not([hidden])");
    $("[data-total]").textContent =
      visible.length + (document.documentElement.lang.startsWith("zh") ? " 项" : " items");
    if (search) {
      $("[data-empty]").hidden = !!visible.length;
      stage.hidden = !visible.length;
    }
    select(preferred ?? visible[0]);
    grid.dispatchEvent(new Event("catalog-change"));
  }

  let searchTimer;
  function route() {
    clearTimeout(searchTimer);
    const id = location.hash.slice(1);
    const target = tiles.find((t) => t.id === id);
    const categoryLink = groups.find((b) => id && b.dataset.group === id);
    if (search) search.value = "";
    group = categoryLink?.dataset.group ?? (gallery ? "" : category(target ?? initial));
    filter(categoryLink ? undefined : (target ?? initial));
  }
  function saveHash(id) {
    history.replaceState(null, "", id ? "#" + id : location.pathname + location.search);
  }
  for (const btn of groups)
    btn.onclick = () => {
      clearTimeout(searchTimer);
      group = btn.dataset.group;
      if (search) search.value = "";
      filter();
      saveHash(current.id);
      root.scrollIntoView({block: "start"});
    };
  search?.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      filter();
      saveHash(visible[0]?.id);
    }, 140);
  });
  grid.onclick = (e) => {
    const tile = e.target.closest(".tile");
    if (!tile) return;
    select(tile, gallery || matchMedia("(max-width:720px)").matches);
    saveHash(tile.id);
  };
  function move(step, focus, from = current) {
    const next = visible[(visible.indexOf(from) + step + visible.length) % visible.length];
    select(next);
    saveHash(next.id);
    if (focus) next.querySelector("button").focus();
  }
  for (const btn of root.querySelectorAll("[data-step]")) btn.onclick = () => move(Number(btn.dataset.step));
  grid.onkeydown = (e) => {
    const columns = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
    const step = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns}[e.key];
    if (step) {
      e.preventDefault();
      move(step, true, e.target.closest(".tile"));
    }
  };
  window.addEventListener("hashchange", route);
  route();
}
document.querySelectorAll(".catalog").forEach(setup);
