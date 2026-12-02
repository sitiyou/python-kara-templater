# Deliver timed ASS alongside a Hook

Read the lyrics and timing from an ASS file and export the composed effects as a Hook. Keep the ASS file alongside it for an editable or selectable subtitle track.

## Choose what to deliver

For selectable subtitles, distribute the timed ASS and the fonts it references. For the composed effects, distribute the Hook or encode it into the video. When comparing, enable one subtitle layer at a time. A selectable subtitle is convenient for translation and for editing the timing later.

## Fonts and playback settings

Install or attach the exact font files referenced by the ASS. Different font versions can change glyph widths, line breaks and outlines. Keep PlayRes, video dimensions, timestamp and colour matrix fixed when comparing two renders. YUV420 chroma subsampling can introduce fringes around sharp coloured edges.

## Renderer differences and mpv flags

Standard ASS syntax does not guarantee identical pixels across renderers. The [libass differences guide](https://github.com/libass/libass/wiki/Differences-between-Libass-and-VSFilters) documents differences from VSFilter-family renderers in outlines, transforms, fractional font sizes, border styles, font selection, and color handling.

When playing an RGB-authored script in mpv, disable user style overrides and VSFilter color remapping using the [ASS override option](https://mpv.io/manual/stable/#options-sub-ass-override) and [VSFilter color compatibility option](https://mpv.io/manual/stable/#options-sub-ass-vsfilter-color-compat):

```sh
mpv video.mkv --sub-file=effect.ass --sub-ass-override=no --sub-ass-vsfilter-color-compat=no
```

Test font discovery, scaling, entry and exit, repeated highlights, continuous playback, and seeking in your target delivery player.

## Next steps

- [Preview and export](README.md)
- [Play and render a Hook](hook.md)
