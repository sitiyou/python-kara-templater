import {compileScene} from "./preview-compiler.js";
import {compiledPreview, createContext} from "./preview-renderer.js";

const root = document.querySelector("[data-lab]");
const {items, labels, zh, base} = JSON.parse(root.dataset.lab);
const $ = selector => root.querySelector(selector);
// Retain the comparison pair so toggling a layer at a paused frame avoids relinking.
const players = new Map();
const status = $('[role="status"]');
let gl, player, activePath, request = 0;
let index = items.findIndex(item => item.id === location.hash.slice(1));
if (index < 0) index = 0;
let omit = 0, mode = 0, step = 4, variant = 1, amount = 2;
let playing = true, speed = 1, time = 0, previous;
function showTime() {
  if (!player) return;
  const t = Math.min(time, player.duration - 1/player.fps);
  player.draw(t * player.fps);
  $("#time").value = Math.round(1000*time/player.duration);
  $("#clock").textContent = t.toFixed(2) + " s";
}
function frame(now) {
  if (player && playing && previous !== undefined) {
    time = (time + Math.min(100,now-previous)*speed/1000) % player.duration;
    showTime();
  }
  previous = now;
  requestAnimationFrame(frame);
}
function play(on) {
  playing = on;
  $("#play").textContent = on ? (zh ? "暂停" : "Pause") : (zh ? "播放" : "Play");
}
function group(key, current, name) {
  for (const button of root.querySelectorAll("[data-"+key+"]")) {
    const i = Number(button.dataset[key]);
    button.setAttribute("aria-pressed",i === current);
    if (name) button.textContent = name(i);
  }
}
const describe = key => labels[key] ?? String(key).replaceAll("_"," ");
async function update(reset = false) {
  const id = ++request;
  const item = items[index];
  group("item",index);
  for (const parts of root.querySelectorAll("[data-parts]")) parts.hidden = Number(parts.dataset.parts) !== index;
  group("mode",mode);
  group("option",variant,i => item.choices[i] === 35 ? "35°" : describe(item.choices[i]));
  for (const button of root.querySelectorAll("[data-option]")) {
    button.hidden = Number(button.dataset.option) >= item.choices.length;
  }
  group("omit",omit);
  $('[data-omit="1"]').textContent = (zh ? "关闭" : "Without ") + item.title;
  $("#comparison").hidden = mode !== 3;
  group("step",step,i => (i+1)+" · "+item.steps[i].name);
  $("#params").hidden = mode !== 1;
  $("#steps").hidden = mode !== 2;
  $("#amount").value = amount;
  $("#param").textContent = describe(item.param);
  $("#option").textContent = describe(item.option);
  $("#value").textContent = item.values[amount];
  const args = mode === 1 ? ", "+amount+", "+variant : mode === 2 ? ", step="+step : "";
  $("#api").textContent = mode === 3 ? (omit ? 'caption_combination(omit="'+item.id+'")' : "caption_combination()") : "caption_study(\""+item.id+"\""+args+")";
  $("#note").textContent = item.note;
  const path = [item.single,item.variants[amount][variant].scene,item.steps[step].scene,omit ? item.comparison.scene : item.combined.scene][mode];
  const link = $("#edit-study");
  link.href = link.dataset.url + "?example=" + path.split("/").at(-1).replace(".json", "");
  if (player && activePath === path) return;
  player = null;
  status.textContent = zh ? "正在编译…" : "Compiling…";
  try {
    if (!gl) {
      const canvas = $("canvas");
      const scale = Math.min(2, Math.max(1, window.devicePixelRatio));
      canvas.width = Math.round(800*scale);
      canvas.height = Math.round(240*scale);
      gl = await createContext(canvas);
      if (id !== request) return;
      canvas.addEventListener("previewlost", () => {
        playing = false;
        status.textContent = zh ? "WebGPU 设备已断开" : "WebGPU device lost";
      });
    }
    if (!players.has(path)) {
      const {buffer} = await compileScene(base + path);
      if (id !== request) return;
      const next = await compiledPreview(gl, buffer);
      if (id !== request) {
        next.dispose();
        return;
      }
      if (players.size === 3) {
        const [old, preview] = players.entries().next().value;
        preview.dispose();
        players.delete(old);
      }
      players.set(path, next);
    }
    player = players.get(path);
    players.delete(path);
    players.set(path, player);
    activePath = path;
    if (reset) time = 0;
    time %= player.duration;
    showTime();
    status.textContent = "";
  } catch (error) {
    if (id === request) status.textContent = String(error);
  }
}
function selectStudy(next) {
  index = next;
  amount = 2;
  variant = 1;
  update(playing);
}
window.addEventListener("hashchange", () => {
  const next = items.findIndex(item => item.id === location.hash.slice(1));
  if (next >= 0 && next !== index) selectStudy(next);
});
root.addEventListener("click", event => {
  const btn = event.target.closest("button");
  if (!btn) return;
  const d = btn.dataset;
  if ("item" in d) {
    selectStudy(Number(d.item));
    history.replaceState(null,"","#"+items[index].id);
  } else if ("mode" in d) {
    mode = Number(d.mode);
    update(playing);
  } else if ("omit" in d) {
    omit = Number(d.omit);
    update();
  } else if ("option" in d) {
    variant = Number(d.option);
    update();
  } else if ("step" in d) {
    step = Number(d.step);
    update();
  } else if (btn.id === "again") {
    time = 0; play(true); showTime();
  } else if (btn.id === "play") {
    play(!playing);
  } else if (btn.id === "speed") {
    speed = speed === 0.25 ? 1 : speed/2;
    btn.textContent = speed+"×";
  }
});
$("#amount").oninput = event => {amount = Number(event.target.value); update();};
$("#time").oninput = event => {
  play(false);
  if (player) time = event.target.value/1000*player.duration;
  showTime();
};
play(true);
update();
requestAnimationFrame(frame);
