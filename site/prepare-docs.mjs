import {rmSync} from "node:fs";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {stageArchive} from "./stage-archive.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const stage = resolve(root, "build/docs-site");
const content = resolve(stage, "content");
rmSync(content, {recursive: true, force: true});
stageArchive({
  root, content, assets: resolve(stage, "assets"),
  prefix: (process.env.DOCS_BASE || "").replace(/\/$/, ""),
  repository: "https://github.com/sitiyou/python-kara-templater",
});
