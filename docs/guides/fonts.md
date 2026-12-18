# Choose and register fonts

Pick readable typefaces for main vocals, harmonies, and ruby, adjust proportional kana spacing and font sizes, pair Japanese and Chinese scripts, and register local font files for layout measurement.

Font size sets the em in canvas pixels. At size 50, a 1000-unit em scales by 0.05 pixels per font unit. Each fallback face uses its own units per em. The font’s ascender and descender set the baseline and row height, and the outlines determine the visible ink.

<!-- live-example id="type-family" -->

## Choose a typeface for lyrics

Lead and harmony tracks start at 72 script px for body text and 36 for ruby. When you change `Track.size`, ruby follows at half that size unless you set `ruby_size`.

Audition candidate fonts on real lines from your song rather than generic test words. For Japanese lyrics, include a dense kanji, a run of kana, and your longest line; if the song mixes scripts, include an English phrase and punctuation from the same line. Compare candidates at final playback size with the real outline and background.

| Lyric role | Starting point | What to check in playback |
| --- | --- | --- |
| Main vocal | Medium or bold Japanese Gothic for even strokes, or Mincho for a lighter, print-like voice. | Pause midway through a held note. Both before and after fills must stay legible; check thin horizontal strokes and tight counters inside dense kanji. |
| Harmony | Use the lead’s size. A contrasting family can distinguish the voice. | Play both voices together. Check lowercase letters at playback size and confirm the longest harmony line fits its row. |
| Ruby | Plain face with open, clear kana at the final reading size. | Check small kana (`ゃ`, `っ`) and voicing marks (`゛`, `゜`) over a busy frame with outlines enabled. |

For a fair comparison—for example, Noto Serif CJK JP versus Noto Sans CJK JP—keep size, outline, color, and timing fixed on the first pass. Then adjust weight and size for your winner, because two families at the same nominal size can occupy different widths and visual heights.

## Check lyric colours and contrast

Sample accent candidates from the song's artwork or video, then check two contrasts:

1. Both the before-fill and after-fill against the video backdrop directly behind the lyrics.
2. The before-fill against the after-fill so the karaoke wipe edge is easy to follow.

When the backdrop already carries the dominant hue, pick a secondary accent from the illustration or title card. Inspect a partially swept line—including its ruby—in both color and grayscale over bright and dark shots, and verify harmony colors while both voices are on screen together. See the WCAG guidance on [Text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) and [Use of colour](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html).

## Enable proportional kana spacing

```python
from kara_templater import Document, Track
song = Document.load("examples/karaoke.ass")
lead = Track(source=song, font="Noto Sans CJK JP", palt=True, spacing=0)
```

Compare the same kana with and without proportional alternates. A face must provide those OpenType features. Use `spacing` for additional tracking and check the last character on a long line.

## Match a Karaoke Studio font size

Compare rendered ink height at the target resolution. Start with the source size, then adjust `Track.size` until the same character has the intended height. Calibrate the reading separately with `ruby_size`. Different families use different proportions of the em.

## Pair Japanese lyrics with a Chinese translation

Start from the Japanese face and weight you chose for the song, pick a Chinese companion for the translation's script, and preview both tracks together. The table below lists starting pairs from the *中日字体匹配推荐表* workbooks. Row numbers refer to Sheet1. [Source workbooks](https://github.com/Seekladoom/Japanese-Chinese-Fonts-adaptation)

| Japanese lyric face | Simplified Chinese candidate | Traditional Chinese candidate | Workbook and row |
| --- | --- | --- | --- |
| Morisawa A-OTF A1 Mincho Std Bold | 方正标雅宋简体 | 華康中明體(P) (Taiwan) | Morisawa v1.01, row 3 |
| DynaFont DFHSMincho Std/StdN W5 | 方正准雅宋简体 | 華康中明體(P) (Taiwan) | DynaFont OpenType draft, row 7 |
| Fontworks FOT-Rodin Pro L | 思源黑体 family | 思源黑體 family | Fontworks v1.05, row 207 |

Compare a shared character such as `光` to match stroke weight and how much of the character box each face fills. Next, compare Japanese kana alongside dense characters and punctuation from the translation—distinctive kana designs (such as RodinBokutoh, Fontworks row 219) match kanji by table but need visual judgment for kana rhythm.

Give the Japanese and Chinese tracks separate styles using each installed family name, then check the rendered lines for missing glyphs at final size and outline (especially with faces marked `简繁扩充`).

### Fontworks type samples

| Original sample | Japanese face | Simplified Chinese companion | Where to try it | Rows |
| --- | --- | --- | --- | --- |
| `seurat` | FOT-Seurat Pro DB | 方正兰亭圆 GBK (matching weight) | Rounded main lyrics; demi-bold weight stays crisp over animated footage. | 359–361 |
| `telop-min` | FOT-TelopMin ProN D | 方正屏显雅宋 GBK | Ballads and held phrases; heavier horizontal strokes hold their outline on screen. | 65–69 |
| `humming` | FOT-Humming Std D | 汉仪润圆-55W | Gentler verses or answering voices; compare its kana rhythm against Seurat. | 443 |
| `pop-joy` | FOT-PopJoy Std B | 方正少儿 GBK | Playful refrains and short calls; check small voiced kana before using for dense ruby. | 477 |

![Four Fontworks faces rendering the same Japanese lyric and ruby at the same size](../examples/assets/fontworks-lyric-faces.jpg)

## Load a local font

```python
from kara_templater import load_font, resolve_font
family = load_font("lyrics.otf")
print(resolve_font(family, codepoint=ord("星")))
```

Use the returned family on the track. For a portable scene, keep the font bytes and collection index returned by `scene.export_portable()`.

## Next steps

- [Lay out vocal tracks](tracks.md)
- [Ruby readings and cues](text-and-cues.md)
