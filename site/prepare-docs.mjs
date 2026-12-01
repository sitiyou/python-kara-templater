import {copyFileSync, existsSync, globSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync} from "node:fs";
import {dirname, relative, resolve, sep} from "node:path";
import {fileURLToPath} from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const docs = resolve(root, "docs");
const stage = resolve(root, "build/docs-site");
const content = resolve(stage, "content");
const assets = resolve(stage, "assets");
const base = (process.env.DOCS_BASE || "/").replace(/^\/?|\/$/g, "");
const prefix = base ? `/${base}` : "";
const repository = "https://github.com/sitiyou/python-kara-templater";

function route(file) {
  return file.replace(/(^|\/)README\.md$/, "$1").replace(/\.md$/, "/");
}

function rewriteLinks(markdown, source) {
  return markdown.replace(/(\[[^\]\n]+\]\()([^\s)#]+)(#[^)]*)?\)/g,
    (match, opening, target, fragment = "") => {
      if (target.startsWith("/") || /^[a-z][a-z0-9+.-]*:/i.test(target)) return match;
      const path = resolve(dirname(source), target);
      if (!existsSync(path)) throw new Error(`Broken link in ${relative(root, source)}: ${target}`);
      const projectPath = relative(root, path).split(sep).join("/");
      if (projectPath.startsWith("docs/") && projectPath.endsWith(".md")) {
        return `${opening}${prefix}/${route(projectPath.slice(5))}${fragment})`;
      }
      const type = statSync(path).isDirectory() ? "tree" : "blob";
      return `${opening}${repository}/${type}/main/${projectPath}${fragment})`;
    });
}

rmSync(content, {recursive: true, force: true});
mkdirSync(assets, {recursive: true});
copyFileSync(resolve(root, "site/favicon.png"), resolve(assets, "favicon.png"));

for (const file of globSync("**/*.md", {cwd: docs})) {
  const source = resolve(docs, file);
  const destination = resolve(content, file.replace(/README\.md$/, "index.md"));
  const markdown = readFileSync(source, "utf8");
  const heading = /^# (.+)\r?\n/.exec(markdown);
  if (!heading) throw new Error(`Expected a level-one title in ${relative(root, source)}`);

  mkdirSync(dirname(destination), {recursive: true});
  const body = rewriteLinks(markdown.slice(heading[0].length), source);
  writeFileSync(destination, `---\ntitle: ${JSON.stringify(heading[1])}\n---\n${body}`);
}
