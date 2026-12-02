# 随 Hook 交付计时 ASS

v2 从 ASS 读取计时，将制作完成的效果导出为 Hook。需要可编辑或可选的字幕轨时，请保留原始 ASS。旧编译器的用法见 [v1.2.2 场景导出指南](https://github.com/sitiyou/python-kara-templater/blob/v1.2.2/docs/zh-cn/output/ass.md)。

## 选择交付内容

可切换的字幕可交付原始 ASS 与它引用的字体。完整特效可交付 Hook，或直接压入视频。对照效果时每次只打开一层字幕。独立字幕轨也方便后续翻译或校时。

## 字体与播放环境

安装 ASS 引用的确切字体文件，或将字体作为容器附件。仅字体版本不同就可能改变字宽、换行和描边。对照渲染时固定 PlayRes、视频尺寸、时间戳和色彩矩阵。YUV420 的色度抽样可能在锐利彩边处产生细小色晕。

## 渲染器差异与 mpv 参数

符合标准 ASS 语法并不意味着所有渲染器都会画出完全相同的像素。[libass 与 VSFilter 差异指南](https://github.com/libass/libass/wiki/Differences-between-Libass-and-VSFilters)详细列出了两者在描边、变换、小数点字号、边框样式、字体查找与色彩处理上的差异。

在 mpv 中播放按 RGB 编写的脚本时，可结合 [ASS 样式覆盖选项](https://mpv.io/manual/stable/#options-sub-ass-override)与 [VSFilter 色彩兼容选项](https://mpv.io/manual/stable/#options-sub-ass-vsfilter-color-compat)，避免用户样式覆盖或兼容色彩矩阵偏移：

```sh
mpv video.mkv --sub-file=effect.ass --sub-ass-override=no --sub-ass-vsfilter-color-compat=no
```

交付前，请在目标播放器中完整测试字体加载、缩放、入场退场、重复高亮、连续播放以及拖动进度条跳转。

## 下一步

- [预览与导出](README.md)
- [播放与渲染 Hook](hook.md)
