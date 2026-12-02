# 命令行

从已安装项目的仓库根目录运行以下命令。命令接受计时 ASS 文件和输出路径。

## 使用预设选项导出

```sh
python -m kara_templater examples/karaoke.ass build/lead.hook \
  --font "Noto Sans CJK JP" --size 100 --before '#ffffff' --after '#ffcf78' \
  --highlight wipe --pulse zoom --fade-in-ms 180 --fade-out-ms 250
```

CLI 优先使用第一条 ASS 样式指定的字号。省略字号时，正文为 100 脚本像素，注音为 50 脚本像素。用 `--size` 可覆盖正文字号，注音随之取一半。

`--highlight switch` 在起音时一次切换整个音节的颜色；选 `none` 则一直显示唱前样式。终端里的十六进制色值要加引号，避免井号被解释为注释。

## 构建自定义 Scene

```sh
python -m kara_templater examples/karaoke.ass build/custom.hook --effect examples/basic_wipe.py
```

模板提供 `build(document) -> Scene`。使用效果文件时，在函数里配置轨道和帧率；CLI 导出返回的场景，并写到命令指定的位置。

## 选择输出格式与预算上限

```sh
python -m kara_templater examples/karaoke.ass build/resources --resources
python -m kara_templater examples/karaoke.ass build/lead.hook --max-bytes 8000000
python -m kara_templater --help
```

`--resources` 将着色器、纹理和元数据写入新目录。先创建父目录，每次导出都使用新的目标路径。`--max-bytes` 限制打包后的 Hook 字节数。对于使用帧号的宿主，`--fps` 提供换算时间所需的帧率。

## 下一步

- [播放与渲染 Hook](../output/hook.md)
- [故障排查](../output/troubleshooting.md)
