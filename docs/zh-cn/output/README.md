# 预览与导出

按观看方式选择输出。Hook 可以叠加在视频上播放；文档画廊播放器从静态资源加载，在浏览器内完成编译和渲染。

## 着色器如何生成

Naga 校验 WGSL 材质与动作。共用的 Rust 编译器将转译后的着色器、字形遮罩、资源表和计时打包。静态网站可以附带 Wasm 版编译器，再用 WebGL 2 绘制预览。

| 目标 | 入口 |
| --- | --- |
| 在视频上叠加或压制 | `scene.export("build/song.hook")` |
| 取得着色器和独立纹理 | `scene.export_resources("build/resources")` |
| 在浏览器宿主中编辑 | `scene.export_portable()` 配合 Wasm 编译器 |
| 连续预览多个片段 | `with scene.prepare() as prepared:` |

## 在浏览器里实时预览

在画廊中打开效果，暂停在一个音节上，再拖动进度条观察起音。可编辑的色带示例提供命名的材质控件。自己编译场景和加载字体的完整步骤见[播放与渲染 Hook](hook.md)。

## 立即播放或渲染

```sh
python -m kara_templater examples/karaoke.ass build/song.hook
mpv --vo=gpu-next --sid=no --glsl-shader=build/song.hook video.mp4
```

使用 FFmpeg 可生成普通视频文件，方便在其他播放器中观看。需要另存可选择的文本时，可将计时源 ASS 保留为独立字幕轨。

## 下一步

- [播放与渲染 Hook](hook.md)
- [交付计时 ASS](ass.md)
- [故障排查](troubleshooting.md)
