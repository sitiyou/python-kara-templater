# 选择与注册字体

为主唱、和声与注音挑选易读的字体，启用假名比例间距、换算 Karaoke Studio 字号、搭配中日文字体，并注册本地字体文件用于排版测量。

字号指定 1 em 在画布上占多少像素。字号 50、每 em 为 1000 设计单位时，每单位对应 0.05 像素。补字字体按自己的 em 换算。基线和行高由字体的升部、降部决定，可见字高由轮廓决定。

<!-- live-example id="type-family" -->

## 为歌词挑选字体

主唱与和声默认使用正文 72 脚本像素、注音 36 脚本像素。调整 `Track.size` 时，注音默认取正文的一半，也可以通过 `ruby_size` 单独设置。

试字体时请直接用目标歌曲里的真实歌词行，而不是泛泛的样例词。日语歌词建议至少挑出三个样本：一个笔画密集的汉字、一串假名，以及全曲最长的一行；如果歌词混排英文或标点，也放在同一行里一起看。务必在最终播放字号、实际描边和真实画面背景下对比候选字体。

| 歌词角色 | 选型起点 | 播放时重点检查 |
| --- | --- | --- |
| 主唱 | 笔画均匀的中粗或粗体日文黑体（Gothic），或更具印刷质感与细腻气息的明朝体（Mincho）。 | 在长音走字到一半时暂停画面。唱前与唱后填充都必须清晰可辨；留意细横笔和繁复汉字内部空隙是否糊成一团。 |
| 和声 | 沿用主唱字号，可用不同字族区分声部。 | 同时播放主唱与和声。检查英文小写字母在播放时是否清晰，并确认最长的和声行仍能完整放进轨道。 |
| 注音（振假名） | 优先选笔画舒展、在最终小字号下假名清晰可辨的平实字体。 | 在复杂画面并开启描边时，检查小假名（`ゃ`、`っ`）与浊音、半浊音符号（`゛`、`゜`）是否容易分辨。 |

例如在同一句日语歌词上对比 Noto Serif CJK JP 与 Noto Sans CJK JP 时，第一轮请先固定字号、描边、颜色和计时，选出合适字族后再微调字重与字号——不同字体在相同标称 `fontsize` 下的实际宽度和视觉高度往往不同。按轨道的 `font` 和 `ruby_font` 分别指定正文和注音。

## 检查歌词配色与对比度

从歌曲封面或视频画面中提取候选强调色后，分别核对两组对比度：

1. 唱前填充、唱后填充各自与字幕背后画面的对比度。
2. 唱前填充与唱后填充彼此之间的对比度，确保走字边界一眼可辨。

如果画面背景已经占用了主色调，可以改取插画或标题字里的次要强调色。检查部分走字状态的歌词行（含注音），分别在彩色与灰度下对照亮暗不同镜头，并在双声部同时出现时核对和声配色。可参考 WCAG 的[文本对比度](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)与[色彩使用](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html)指南。

## 启用假名比例间距

```python
from kara_templater import Document, Track
song = Document.load("examples/karaoke.ass")
lead = Track(source=song, font="Noto Sans CJK JP", palt=True, spacing=0)
```

在同一行假名上切换比例字宽。所选字体需要提供对应的 OpenType 特性。使用 `spacing` 设置额外字距，注意长行最后一个字的位置。

## 换算 Karaoke Studio 字号

在目标分辨率比较实际字面高度。先采用原字号，再调 `Track.size`，直到同一个字的可见高度一致。注音用 `ruby_size` 单独校准。不同字体对字框的利用率不同。

## 为日语歌词搭配中文翻译字体

先确定日语歌词所用的字体与字重，再按翻译使用的简繁体挑选中文搭档，并将两行放在一起预览。下表摘录了《中日字体匹配推荐表》中的几组起始搭配，行号对应各工作簿的 Sheet1。[匹配表原件](https://github.com/Seekladoom/Japanese-Chinese-Fonts-adaptation)

| 日语歌词字体 | 简体中文候选 | 繁体中文候选 | 来源表格与行号 |
| --- | --- | --- | --- |
| Morisawa A-OTF A1 Mincho Std Bold | 方正标雅宋简体 | 華康中明體(P)（台湾） | Morisawa v1.01，第 3 行 |
| DynaFont DFHSMincho Std/StdN W5 | 方正准雅宋简体 | 華康中明體(P)（台湾） | DynaFont OpenType 初稿，第 7 行 |
| Fontworks FOT-Rodin Pro L | 思源黑体字族 | 思源黑體字族 | Fontworks v1.05，第 207 行 |

先对比共有汉字（例如“光”）的笔画粗细与字面率，再把日语假名与翻译里的繁复汉字、标点放在一起看节奏是否协调。第二项核对对特色假名字体尤为关键——例如 Fontworks 表中的 RodinBokutoh（第 219 行）虽然给出了汉字配对，但极具个性的假名风格仍需肉眼把关。

为日语轨道与中文翻译轨道分别定义样式，字体名填系统实际安装的字族名称，并在最终字号与描边下通查整曲翻译是否有缺字（遇到标注“简繁扩充”的字体时更要留意）。

### Fontworks 字体对照

| 对照样本 | 日语字体 | 简体中文搭档 | 适用场景 | 行号 |
| --- | --- | --- | --- | --- |
| `seurat` | FOT-Seurat Pro DB | 方正兰亭圆 GBK（同字重） | 圆润风格的主唱歌词；中粗字重在动态画面上依然清楚。 | 359–361 |
| `telop-min` | FOT-TelopMin ProN D | 方正屏显雅宋 GBK | 抒情曲与长音段落；加粗的横笔在屏幕上更容易撑住描边。 | 65–69 |
| `humming` | FOT-Humming Std D | 汉仪润圆-55W | 柔和的主歌或应答声部；建议与 Seurat 同句对比假名节奏。 | 443 |
| `pop-joy` | FOT-PopJoy Std B | 方正少儿 GBK | 活泼的副歌或短促呼喊；用作密集注音前请检查小号浊音假名。 | 477 |

![四款 Fontworks 字体在相同字号下渲染同一句日语歌词与注音的效果对比](../../examples/assets/fontworks-lyric-faces.jpg)

## 加载本地字体

```python
from kara_templater import load_font, resolve_font
family = load_font("lyrics.otf")
print(resolve_font(family, codepoint=ord("星")))
```

将返回的字体家族名传给轨道。导出便携场景时，同时保存 `scene.export_portable()` 返回的字体字节与集合索引。

## 下一步

- [布置声部轨道](tracks.md)
- [编排注音与倒数提示](text-and-cues.md)
