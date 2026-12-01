# 卡拉 OK 特效指南

所有内置卡拉 OK 特效统一在 Rust `portable_scene` 引擎内单路径编译，不再存在双路径回退。

## 高亮与扫描线

- `SwitchHighlight(color=...)`：在音节起始时刻切换填充色。
- `WipeHighlight(color=..., feather=em(0.18), angle=10.0, reverse=False, pulse="utopia", scanline=Scanline(...))`：沿整形后的字形边界平滑扫色，支持注音同步（`reading_units=True`）与音节脉冲（`utopia` / `zoom`）。
- `Scanline(color=..., width=em(0.16), softness=em(0.08), strength=0.85, reading_only=False)`：在扫色前沿叠加发光扫描带。

## 材质层级与排版

- `Gradient(stops=((0.0, top), (1.0, bottom)), axis="vertical", target="fill")`：在轨道字形上应用 `[0, 1]` 归一化线性渐变。
- `Glow(color=..., border=5.0, blur=8.0, opacity=0.65)` 与 `SecondaryOutline(width=3.0, color=...)`：叠加外发光与双描边。
- `ruby_size`、`ruby_border`、`ruby_bold`、`ruby_italic` 与 `ruby_font` 可独立定制注音样式。
- `vertical=True` 支持竖排，`right_to_left=True` 支持从右到左排版。

## 入退场与多轨协调

- `TransitionPreset(enter="char_fade", exit="fade", ...)` 支持 `fade`、`rise`、`slide_in`、`slide_out`、`wave_in`、`tracking_in`、`stretch_in`、`stretch_out`、`glow_in`、`glow_out`、`utopia`、`char_fade`、`char_drip`、`tilt_pop`、`spin_flip`、`scatter_out`、`converge_out`。
- 向 `Scene(reconcile_tracks=True)` 添加多条 `Track` 会自动协调显示交接；调用 `scene.layout()` 可获取精确的歌词行位置与冲突信息。
