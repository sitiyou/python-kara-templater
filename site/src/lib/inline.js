import "./player.js";
import {assetUrl} from "./i18n";

const slots = document.querySelectorAll("kara-example");
if (slots.length) {
  const catalog = fetch(assetUrl("examples.json")).then((response) => response.json());
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        mount(entry.target).catch((error) => {
          entry.target.textContent = String(error);
        });
      }
    },
    {rootMargin: "250px"},
  );
  for (const slot of slots) observer.observe(slot);

  async function mount(slot) {
    const examples = await catalog;
    const playground = slot.hasAttribute("data-playground");
    const key = (playground && new URLSearchParams(location.search).get("example")) || slot.dataset.example;
    if (!Object.hasOwn(examples, key)) throw Error("Unknown example: " + key);
    const demo = examples[key];
    const template = document.getElementById("inline-player");
    const fragment = template.content.cloneNode(true);
    const player = fragment.querySelector("kara-preview");
    player.dataset.resources = assetUrl(demo.scene);
    player.dataset.still = demo.still;
    if (demo.paper) player.dataset.paper = "light";
    if (playground) player.dataset.open = "true";
    if (slot.dataset.compare) player.dataset.compare = assetUrl(examples[slot.dataset.compare].scene);
    const canvas = player.querySelector("canvas");
    canvas.width = demo.width;
    canvas.height = demo.height;
    canvas.setAttribute("aria-label", key);
    slot.replaceChildren(fragment);
  }
}
