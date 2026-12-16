import entries from "../../../build/docs-site/gallery.json";
import {assetUrl, type Locale, url} from "./i18n";

export interface DemoTranslation {
  title?: string;
  short?: string;
  summary?: string;
  details?: string;
  labels?: Record<string, string>;
}

export interface Demo {
  id: string;
  components?: string[];
  related: string[];
  title: string;
  short?: string;
  summary: string;
  details: string;
  source: string;
  scene: string;
  guide: string;
  accent: string;
  still: number;
  width: number;
  height: number;
  code: string;
  command: string;
  inputCommand?: string;
  labels?: Record<string, string>;
  "zh-cn"?: DemoTranslation;
}

export interface LocalizedDemo extends Demo {
  shortTitle: string;
}

export const demos: Demo[] = entries;
export const recipes = demos.filter((demo) => demo.components?.length);

export function selectRecipes(ids: string[], locale: Locale): LocalizedDemo[] {
  return ids.map((id) => {
    const recipe = recipes.find((demo) => demo.id === id);
    if (!recipe) throw new Error(`Unknown gallery recipe: ${id}`);
    return localizeDemo(recipe, locale);
  });
}

export function localizeDemo(demo: Demo, locale: Locale): LocalizedDemo {
  const tr = locale === "zh-cn" ? demo["zh-cn"] : undefined;
  const labels = tr?.labels ?? demo.labels;
  const title = tr?.title ?? demo.title;
  return {
    ...demo,
    title,
    shortTitle: tr?.short ?? demo.short ?? title,
    summary: tr?.summary ?? demo.summary,
    details: tr?.details ?? demo.details,
    labels,
  };
}

export function previewUrl(demo: Pick<Demo, "id">): string {
  return assetUrl(`previews/${demo.id}/`);
}

export {url};
