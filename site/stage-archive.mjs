// Preserve the original tutorials, screenshots and examples at versioned URLs.
import {execFileSync} from "node:child_process";
import {mkdirSync, writeFileSync} from "node:fs";
import {dirname, posix, resolve} from "node:path";

const revision = "2037ce8233033b34632d112a744975f607002a9e"; // v1.2.2
export function stageArchive({root, assets, content, prefix, repository}) {
  const git = (...args) => execFileSync("git", args, {cwd: root, maxBuffer: 16 << 20});
  const files = git("ls-tree", "-r", "--name-only", revision, "docs").toString().trim().split("\n");
  const archived = new Set(files);
  function route(file) {
    const path = file.replace(/^docs\//, "");
    const lang = path.startsWith("zh-cn/") ? "zh-cn/" : "";
    return lang + "v1/" + path.slice(lang.length).replace(/(^|\/)README\.md$/, "$1").replace(/\.md$/, "/");
  }
  for (const file of files) {
    const bytes = git("show", revision + ":" + file);
    if (file.startsWith("docs/examples/assets/")) {
      const dest = resolve(assets, "v1-media", posix.basename(file));
      mkdirSync(dirname(dest), {recursive: true});
      writeFileSync(dest, bytes);
    }
    if (!file.endsWith(".md")) continue;
    const slug = route(file);
    const dest = resolve(content, slug, "index.md");
    mkdirSync(dirname(dest), {recursive: true});
    const [, title, body] = /^# ([^\n]+)\n([\s\S]*)$/.exec(bytes.toString());
    const rewritten = body.replace(/(\]\()([^\s)#]+)(#[^)]*)?\)/g, (match, opening, href, fragment = "") => {
      if (/^(\/|\w+:)/.test(href)) return match;
      const path = posix.normalize(posix.join(posix.dirname(file), href));
      let url;
      if (archived.has(path) && path.endsWith(".md")) url = prefix + "/" + route(path);
      else if (path.startsWith("docs/examples/assets/")) url = prefix + "/v1-media/" + posix.basename(path);
      else url = repository + "/blob/" + revision + "/" + path;
      return opening + url + fragment + ")";
    });
    const zh = slug.startsWith("zh-cn/");
    const note = zh ? "本文归档自 v1.2.2，示例使用该版本的 API。" : "Archived from v1.2.2. Examples use that version of the API.";
    writeFileSync(dest, `---\ntitle: ${JSON.stringify(title)}\npagefind: false\n---\n> ${note}\n\n${rewritten}`);
  }
}
