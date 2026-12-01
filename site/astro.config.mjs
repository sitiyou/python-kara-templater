import {defineConfig} from "astro/config";
import starlight from "@astrojs/starlight";

export default defineConfig({
  output: "static",
  site: process.env.DOCS_SITE || "https://sitiyou.github.io",
  base: process.env.DOCS_BASE || "/",
  publicDir: "../build/docs-site/assets",
  outDir: "../build/docs-site/dist",
  integrations: [
    starlight({
      title: "kara-templater",
      description: "Compile timed lyrics and WGSL effects into standalone libplacebo Hooks.",
      favicon: "/favicon.png",
      logo: {src: "./favicon.png"},
      disable404Route: true,
      defaultLocale: "root",
      locales: {
        root: {label: "English", lang: "en"},
        "zh-cn": {label: "简体中文", lang: "zh-CN"},
      },
      social: [
        {
          icon: "github",
          label: "GitHub",
          href: "https://github.com/sitiyou/python-kara-templater",
        },
      ],
      customCss: [
        "@fontsource-variable/space-grotesk",
        "@fontsource-variable/plus-jakarta-sans",
        "@fontsource-variable/jetbrains-mono",
        "./src/styles/site.css",
      ],
      sidebar: [
        {label: "Getting started", translations: {"zh-CN": "快速上手"}, slug: "getting-started"},
        {
          label: "Guides",
          translations: {"zh-CN": "指南"},
          items: [
            {label: "Karaoke effects", translations: {"zh-CN": "卡拉 OK 特效"}, slug: "guides/effects"},
            {label: "WGSL and extensions", translations: {"zh-CN": "WGSL 与自定义扩展"}, slug: "guides/wgsl-and-extensions"},
          ],
        },
        {
          label: "Python API",
          collapsed: true,
          items: [
            {label: "API reference", translations: {"zh-CN": "API 参考"}, slug: "reference"},
            "reference/documents",
            "reference/tracks",
            "reference/scenes",
            "reference/fonts",
            "reference/paint",
            "reference/motion",
            "reference/geometry",
            "reference/types",
          ],
        },
        {
          label: "Contributing",
          translations: {"zh-CN": "参与贡献"},
          collapsed: true,
          items: [
            {label: "Overview", translations: {"zh-CN": "贡献导览"}, slug: "contributing"},
            {label: "Development setup", translations: {"zh-CN": "搭建开发环境"}, slug: "contributing/setup"},
            {label: "Architecture", translations: {"zh-CN": "项目架构"}, slug: "contributing/architecture"},
            {label: "Checks and documentation", translations: {"zh-CN": "检查与文档维护"}, slug: "contributing/checks"},
            {label: "Releases", translations: {"zh-CN": "构建与验证发行包"}, slug: "contributing/releasing"},
          ],
        },
      ],
    }),
  ],
});
