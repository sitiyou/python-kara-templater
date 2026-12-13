export type Locale = "en" | "zh-cn";

export function detectLocale(routeLocale?: string): Locale {
  return routeLocale === "zh-cn" ? "zh-cn" : "en";
}

export function baseUrl(): string {
  return import.meta.env.BASE_URL.replace(/\/$/, "");
}

export function url(path: string, locale: Locale = "en"): string {
  const clean = path.replace(/^\/+/, "");
  const prefix = locale === "zh-cn" ? "/zh-cn" : "";
  if (!clean) return `${baseUrl()}${prefix}/`;
  return `${baseUrl()}${prefix}/${clean}`;
}

export function assetUrl(path: string): string {
  return `${baseUrl()}/${path.replace(/^\/+/, "")}`;
}

export interface UiStrings {
  nav: Array<{label: string; href: string; match: string}>;
  hero: {
    eyebrow: string;
    titlePrefix: string;
    titleSweep: string;
    titleSuffix: string;
    tagline: string;
    primaryCta: string;
    secondaryCta: string;
    cliLabel: string;
    stageOpen: string;
    stageSwitchLabel: string;
    liveTag: string;
  };
  home: {
    pipelineEyebrow: string;
    pipelineTitle: string;
    pipelineSteps: Array<{step: string; symbol: string; title: string; body: string; href: string}>;
    codeEyebrow: string;
    codeTitle: string;
    codeBody: string;
    codeAction: string;
    codeFeatures: Array<{label: string; detail: string}>;
    pathsEyebrow: string;
    pathsTitle: string;
    paths: Array<{title: string; body: string; href: string; badge: string}>;
  };
  gallery: {
    title: string;
    description: string;
    eyebrow: string;
    lede: string;
    moreLink: string;
    breadcrumbHome: string;
    adaptTitle: string;
    readGuide: string;
    viewSource: string;
    runTitle: string;
    runIntro: string;
    runInput: string;
    rubyFontNote: string;
    downloadLabel: string;
    sourceTitle: string;
    relatedTitle: string;
  };
  components: {
    title: string;
    description: string;
    navigation: string;
    groups: Record<string, string>;
    groupHints: Record<string, string>;
    groupDetails: Record<string, string>;
    search: string;
    matches: string;
    noMatches: string;
    sampled: string;
    reference: string;
    componentSource: string;
    galleryExample: string;
    badgeStatic: string;
    inspectLabel: string;
    closeInspect: string;
  };
  preview: {
    play: string;
    pause: string;
    loading: string;
    noscript: string;
    unavailable: string;
    seekLabel: string;
    secondsUnit: string;
    adjustTitle: string;
    reset: string;
    playCard: string;
    pauseCard: string;
    autoPlay: string;
    autoPause: string;
  };
  notFound: {
    title: string;
    lede: string;
    start: string;
    gallery: string;
    api: string;
  };
}

export function getUi(locale: Locale): UiStrings {
  if (locale === "zh-cn") {
    return {
      nav: [
        {label: "快速上手", href: url("getting-started/", locale), match: "/zh-cn/getting-started"},
        {label: "特效画廊", href: url("gallery/", locale), match: "/zh-cn/gallery"},
        {label: "组件库", href: url("components/", locale), match: "/zh-cn/components"},
        {label: "教程", href: url("tutorials/", locale), match: "/zh-cn/tutorials"},
        {label: "指南", href: url("guides/", locale), match: "/zh-cn/guides"},
        {label: "API", href: url("reference/", locale), match: "/zh-cn/reference"},
      ],
      hero: {
        eyebrow: "WGSL · Python 3.12+",
        titlePrefix: "用 Python 编排",
        titleSweep: "舞台级卡拉 OK",
        titleSuffix: "字幕特效",
        tagline: "用 Python 编排带时间轴的歌词，组合走字、注音和粒子，用 WGSL 编写自定义材质。在浏览器里实时预览，也可导出着色器用于视频播放和压制。",
        primaryCta: "快速上手",
        secondaryCta: "特效画廊",
        cliLabel: "一行命令试跑预设",
        stageOpen: "查看参数与源码",
        stageSwitchLabel: "切换预览特效",
        liveTag: "WebGL 2",
      },
      home: {
        pipelineEyebrow: "核心工作流",
        pipelineTitle: "四个清晰步骤，从时间轴直达画面",
        pipelineSteps: [
          {
            step: "01",
            symbol: "Document",
            title: "导入带时间轴的歌词",
            body: "读取含 \\k 计时与注音标记的 ASS 文件，按字幕中的时长安排音节。",
            href: url("guides/documents/", locale),
          },
          {
            step: "02",
            symbol: "Track",
            title: "编排声部与排版",
            body: "分别放置主唱与和声，再用轨道字体度量对齐注音和倒数提示。",
            href: url("guides/tracks/", locale),
          },
          {
            step: "03",
            symbol: "Scene",
            title: "组合走字、动效与材质",
            body: "叠加柔边扫色、双色辉光、粒子发射、曲线动画与自定义 WGSL 着色器。",
            href: url("guides/karaoke-effects/", locale),
          },
          {
            step: "04",
            symbol: "Naga",
            title: "实时预览与导出",
            body: "Naga 将 WGSL 材质转译为 GLSL，供浏览器实时预览或打包到播放文件。",
            href: url("output/", locale),
          },
        ],
        codeEyebrow: "极简模板",
        codeTitle: "带注音的双色走字",
        codeBody: "走字使用歌词文件中的音节时间。排版器测量正文和注音的宽度，让两者按同一段时间扫色。",
        codeAction: "查看完整快速上手",
        codeFeatures: [
          {label: "自动度量", detail: "原生文本整形计算每个音节与振假名的准确像素范围。"},
          {label: "浏览器实时预览", detail: "在画廊中播放场景，拖动时间轴比较每一帧。"},
          {label: "按时间定位", detail: "拖到指定时间，对照同一音节的扫色进度。"},
        ],
        pathsEyebrow: "按目标阅读",
        pathsTitle: "接下来你想做什么？",
        paths: [
          {
            badge: "教程",
            title: "从零设计整曲模板",
            body: "一步步搭建主唱、和声、振假名与倒数提示，在画廊对照动效配方。",
            href: url("tutorials/", locale),
          },
          {
            badge: "指南",
            title: "深入歌词、动效与材质",
            body: "按主题查阅轨道布局、字体选择、动画时钟、粒子与 WGSL 材质。",
            href: url("guides/", locale),
          },
          {
            badge: "输出",
            title: "播放、渲染与故障排查",
            body: "在浏览器中预览，或使用 mpv 播放 Hook、用 FFmpeg 合成视频。",
            href: url("output/", locale),
          },
          {
            badge: "参考",
            title: "查阅 Python API 签名",
            body: "按主题查看公开 API 的构造参数、方法签名和默认值（英文参考）。",
            href: url("reference/", locale),
          },
        ],
      },
      gallery: {
        title: "特效画廊",
        description: "可直接用于卡拉 OK 歌词的字体风格与特效组合。",
        eyebrow: "WebGL 2",
        lede: "浏览字体、扫色、阴影和动效搭配出的歌词风格。打开喜欢的示例，下载 Python 源码用于自己的计时歌词。",
        moreLink: "更多示例与长篇动效研究",
        breadcrumbHome: "特效画廊",
        adaptTitle: "怎样改用",
        readGuide: "指南",
        viewSource: "源码",
        runTitle: "本地导出",
        runIntro: "下载并运行脚本，即可导出供 mpv 和 FFmpeg 使用的 .hook 文件。",
        runInput: "用自己的计时 ASS 字幕",
        rubyFontNote: "建议安装 Noto Sans CJK JP 以完整匹配日文字形。",
        downloadLabel: "下载",
        sourceTitle: "源码",
        relatedTitle: "更多效果搭配",
      },
      components: {
        title: "组件库",
        description: "按类别预览内置预设和可组合的 Python 组件。同一组入退场预设复用计时歌词，方便对比动作。",
        navigation: "选择组件类别",
        groups: {
          entry: "入场",
          highlight: "走字与高亮",
          sweep: "走字前沿与扫描线",
          post: "扫后效果",
          exit: "退场",
          particles: "粒子与残影",
          cues: "倒数提示",
          typography: "字体与字形样式",
          paint: "色彩与材质",
          layout: "歌词排版",
          motion: "动画与轨迹",
          geometry: "路径与遮罩",
        },
        groupHints: {
          entry: "滑入 · 波浪 · 聚合",
          exit: "淡出 · 散开 · 消散",
          highlight: "扫色 · 切色 · 弹动",
          sweep: "色带 · 羽化 · 倾角",
          post: "擦除 · 翻转 · 消散",
          particles: "星光 · 花瓣 · 回声",
          cues: "倒数条 · 指示灯 · 图标",
          typography: "字体 · 描边 · 阴影",
          paint: "渐变 · 辉光 · WGSL",
          layout: "双行 · 变形 · 重排",
          motion: "支点 · 曲线 · 补间",
          geometry: "遮罩 · 切分 · 路径",
        },
        groupDetails: {
          entry: "在相同多音节歌词上对比开唱前的入场动作，点击卡片右上角「放大」可暂停逐帧查看。",
          exit: "展示歌词唱完后的离场方式，包括逐字淡出、径向散开、粒子消散与唱完即退。",
          highlight: "控制每个音节被唱到时的色彩变化与节拍反馈，涵盖连续扫色、起音切色、缩放弹动与描边闪光。",
          sweep: "扫描线是在走字前沿移动的一条光带，羽化则让唱前与唱后色在前沿柔和过渡，每张卡片直接呈现对应参数的实际视觉效果。",
          post: "比较本字扫完和多留一字两种退场时机。整字退场每字用 0.6 秒，注音随正文一起离开。点彩消散则沿笔画逐点开始。",
          particles: "包含起音触发的内置粒子（涟漪、星光、音符、花瓣、雪花）以及文字回声、延时残影与轨迹跟随。",
          cues: "在开唱前提示节拍的导唱组件，支持阶梯条、音量条、倒数灯、文字倒数与自定义摆位。",
          typography: "直接展示明朝体、字号、粗体、斜体、字距、描边、模糊、阴影与缩放等字形样式的独立渲染效果。",
          paint: "控制歌词与图形的填充色彩、多段渐变、双层描边、辉光、立体挤出以及自定义 WGSL 着色器。",
          layout: "控制多行交替排布、同槽歌词变形、换字重排、自定义矢量符号与分组联动。",
          motion: "通用对象关键帧与路径动画，画面中以琥珀色十字标出支点、青色参考线标出路径与起始位置灰影。",
          geometry: "矢量轮廓变形、字形碎片切分、逐笔书写与 WGSL 遮罩裁剪，画布内置参考轮廓便于观察裁剪边界。",
        },
        search: "搜名称或参数，例如 blur",
        matches: "找到 {count} 个组件",
        noMatches: "没有找到匹配的组件。",
        sampled: "逐帧求值预览",
        reference: "API 参考",
        componentSource: "下载预设与组件示例",
        galleryExample: "运行示例",
        badgeStatic: "静图",
        inspectLabel: "放大细看",
        closeInspect: "关闭大图",
      },
      preview: {
        play: "播放",
        pause: "暂停",
        loading: "加载中…",
        noscript: "启用 JavaScript 即可播放实时预览。",
        unavailable: "当前环境不支持 WebGL 2 预览，仍可查看或下载源码。",
        seekLabel: "播放时间",
        secondsUnit: "s",
        adjustTitle: "参数",
        reset: "重置参数",
        playCard: "播放「{title}」",
        pauseCard: "暂停「{title}」",
        autoPlay: "开启自动播放",
        autoPause: "暂停全部预览",
      },
      notFound: {
        title: "页面未找到",
        lede: "你访问的文档页面可能已经移动或更名，可以从下方入口重新开始。",
        start: "快速上手",
        gallery: "特效画廊",
        api: "Python API",
      },
    };
  }

  return {
    nav: [
      {label: "Quickstart", href: url("getting-started/", locale), match: "/getting-started"},
      {label: "Gallery", href: url("gallery/", locale), match: "/gallery"},
      {label: "Components", href: url("components/", locale), match: "/components"},
      {label: "Tutorials", href: url("tutorials/", locale), match: "/tutorials"},
      {label: "Guides", href: url("guides/", locale), match: "/guides"},
      {label: "API", href: url("reference/", locale), match: "/reference"},
    ],
    hero: {
      eyebrow: "WGSL · Python 3.12+",
      titlePrefix: "Stage-grade",
      titleSweep: "karaoke effects",
      titleSuffix: "in Python",
      tagline: "Turn timed lyrics into karaoke effects in Python. Compose wipes, ruby readings, and particles, or write custom materials in WGSL. Preview live in your browser and export a shader for video playback or rendering.",
      primaryCta: "Get started",
      secondaryCta: "Explore gallery",
      cliLabel: "Try a preset in one command",
      stageOpen: "Inspect parameters & source",
      stageSwitchLabel: "Switch featured preview",
      liveTag: "Live WebGL 2 preview",
    },
    home: {
      pipelineEyebrow: "How it works",
      pipelineTitle: "Four stages from timed lyrics to screen",
      pipelineSteps: [
        {
          step: "01",
          symbol: "Document",
          title: "Import timed lyrics",
          body: "Load ASS files with \\k timing and ruby markers while preserving exact syllable ranges.",
          href: url("guides/documents/", locale),
        },
        {
          step: "02",
          symbol: "Track",
          title: "Lay out vocal streams",
          body: "Place lead, harmony, ruby readings, and count-ins with native font metrics.",
          href: url("guides/tracks/", locale),
        },
        {
          step: "03",
          symbol: "Scene",
          title: "Compose motion & paint",
          body: "Layer soft wipes, blended halos, particles, custom curves, and WGSL shaders.",
          href: url("guides/karaoke-effects/", locale),
        },
        {
          step: "04",
          symbol: "Naga",
          title: "Preview live and export",
          body: "Naga translates WGSL materials to GLSL for browser preview and playback exports.",
          href: url("output/", locale),
        },
      ],
      codeEyebrow: "Minimal template",
      codeTitle: "Ruby-synced two-colour sweep",
      codeBody: "Common karaoke behaviour lives in library defaults. Native text shaping measures every syllable and ruby reading automatically, so your script stays focused on colour, rhythm, and layout.",
      codeAction: "Follow the quickstart",
      codeFeatures: [
        {label: "Native glyph metrics", detail: "Measures real shaped advances for CJK, Latin, and ruby readings."},
        {label: "Live browser preview", detail: "Play and scrub a gallery scene directly in your browser."},
        {label: "Seek-safe evaluation", detail: "Seek to a timestamp to inspect the wipe on a particular syllable."},
      ],
      pathsEyebrow: "Explore the docs",
      pathsTitle: "Pick where to start",
      paths: [
        {
          badge: "Tutorials",
          title: "Design a song template",
          body: "Build lead, harmony, ruby, and count-ins step by step, then browse reusable effect recipes.",
          href: url("tutorials/", locale),
        },
        {
          badge: "Guides",
          title: "Master layout, motion & shaders",
          body: "Deep dives on Tracks, fonts, built-in effects, materials, particles, and the CLI.",
          href: url("guides/", locale),
        },
        {
          badge: "Output",
          title: "Play, render & troubleshoot",
          body: "Preview in your browser, play a Hook with mpv, or render a video with FFmpeg.",
          href: url("output/", locale),
        },
        {
          badge: "Reference",
          title: "Look up the Python API",
          body: "Browse public constructors, method signatures and defaults by topic.",
          href: url("reference/", locale),
        },
      ],
    },
    gallery: {
      title: "Effect gallery",
      description: "Reusable type styles and effects for karaoke lyrics.",
      eyebrow: "WebGL 2",
      lede: "Browse lyric styles made from type, colour sweeps, shadows and motion. Download the Python source for a style you like and try it on your own timed lyrics.",
      moreLink: "More examples & motion studies",
      breadcrumbHome: "Gallery",
      adaptTitle: "Adapt this example",
      readGuide: "Guide",
      viewSource: "Source",
      runTitle: "Export locally",
      runIntro: "Download the script and run this command to export a .hook file for mpv or FFmpeg.",
      runInput: "Use your own timed ASS lyrics",
      rubyFontNote: "Install Noto Sans CJK JP to match the Japanese preview glyphs.",
      downloadLabel: "Download",
      sourceTitle: "Source",
      relatedTitle: "More effect combinations",
    },
    components: {
      title: "Component library",
      description: "Browse built-in presets and reusable Python components. Compare entrance and exit presets on a shared timed lyric.",
      navigation: "Choose a component category",
      groups: {
        entry: "Entrances",
        highlight: "Wipes and highlights",
        sweep: "Sweep fronts and scanlines",
        post: "Post-sweep effects",
        exit: "Exits",
        particles: "Particles and echoes",
        cues: "Countdown cues",
        typography: "Typography",
        paint: "Colour and materials",
        layout: "Lyric layout",
        motion: "Animation and paths",
        geometry: "Paths and masks",
      },
      groupHints: {
        entry: "Slide · Wave · Assemble",
        exit: "Fade · Scatter · Dissolve",
        highlight: "Wipes · Switches · Pulses",
        sweep: "Scanlines · Feather · Angle",
        post: "Erase · Flip · Dissolve",
        particles: "Stars · Petals · Echoes",
        cues: "Bars · Lamps · Icons",
        typography: "Face · Outline · Shadow",
        paint: "Gradients · Glow · WGSL",
        layout: "Rows · Morph · Reflow",
        motion: "Pivots · Curves · Tweens",
        geometry: "Masks · Fragments · Paths",
      },
      groupDetails: {
        entry: "Compare entrance presets on the same multi-syllable lyric. Open Inspect on any card to pause and scrub frame by frame.",
        exit: "How finished lines leave the screen, from staggered fades and radial scatters to particle dissolves and per-syllable exits.",
        highlight: "Control how sung syllables light up—continuous colour wipes, onset switches, scale pulses, duotone outlines, and stroke flashes.",
        sweep: "A scanline adds a moving band at the wipe front while feathering blends waiting and sung colours smoothly across the boundary.",
        post: "Compare immediate exits with exits delayed by one glyph. Each whole glyph takes 0.6 seconds to leave with its ruby. Stipple can peel away stroke by stroke.",
        particles: "Note-onset particle presets (ripples, stars, notes, petals, snow) alongside lyric echoes, trailing copies, and path followers.",
        cues: "Lead-in count-ins before a lyric begins, including stepped bars, volume meters, lamps, text countdowns, and icon shapes.",
        typography: "Full-frame previews of font families, sizing, weight, italics, tracking, outlines, blur, shadows, and scaling.",
        paint: "Fill gradients, halos, dual outlines, 3D extrusion, and custom WGSL materials.",
        layout: "Multi-row lyric placement, same-row morphing, word replacement reflow, custom vector symbols, and grouped transforms.",
        motion: "Keyframe and path-driven motion with amber pivot crosshairs, cyan trajectory guides, and faint baseline ghosts.",
        geometry: "Vector morphs, clipped lyric fragments, stroke-by-stroke reveals, and WGSL masks with visible reference outlines.",
      },
      search: "Search names or parameters, e.g. blur",
      matches: "{count} matching components",
      noMatches: "No matching components.",
      sampled: "Frame-sampled preview",
      reference: "API reference",
      componentSource: "Download presets and component examples",
      galleryExample: "Runnable example",
      badgeStatic: "Static",
      inspectLabel: "Inspect",
      closeInspect: "Close preview",
    },
    preview: {
      play: "Play",
      pause: "Pause",
      loading: "Loading…",
      noscript: "Enable JavaScript to play the live preview.",
      unavailable: "WebGL 2 preview is unavailable. You can still read or download the example.",
      seekLabel: "Playback time",
      secondsUnit: "s",
      adjustTitle: "Controls",
      reset: "Reset parameters",
      playCard: "Play {title}",
      pauseCard: "Pause {title}",
      autoPlay: "Enable autoplay",
      autoPause: "Pause all previews",
    },
    notFound: {
      title: "Page not found",
      lede: "The page you looked for may have moved during the documentation reorganization.",
      start: "Quickstart",
      gallery: "Effect gallery",
      api: "Python API",
    },
  };
}

export function sectionEyebrow(id: string, locale: Locale): string {
  const clean = id.replace(/^zh-cn\//, "");
  const zh = locale === "zh-cn";
  if (clean.startsWith("tutorials")) return zh ? "实战教程" : "Tutorial";
  if (clean.startsWith("guides/documents") || clean.startsWith("guides/tracks") || clean.startsWith("guides/text-and-cues") || clean.startsWith("guides/fonts")) {
    return zh ? "指南 · 歌词与排版" : "Guide · Lyrics & Layout";
  }
  if (clean.startsWith("guides/cli")) return zh ? "指南 · 工具" : "Guide · Tools";
  if (clean.startsWith("guides")) return zh ? "指南 · 特效与图形" : "Guide · Effects";
  if (clean.startsWith("output")) return zh ? "输出与播放" : "Output & Playback";
  if (clean.startsWith("reference")) return zh ? "Python API 参考" : "Python API Reference";
  if (clean.startsWith("contributing")) return zh ? "开发文档" : "Development";
  if (clean.startsWith("examples")) return zh ? "示例脚本" : "Examples";
  return zh ? "快速开始" : "Start Here";
}
