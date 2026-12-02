# Command line

Run the following commands from a checkout with the package installed. The command accepts a timed ASS file and an output path.

## Export with preset options

```sh
python -m kara_templater examples/karaoke.ass build/lead.hook \
  --font "Noto Sans CJK JP" --size 100 --before '#ffffff' --after '#ffcf78' \
  --highlight wipe --pulse zoom --fade-in-ms 180 --fade-out-ms 250
```

The CLI uses the first ASS style’s font size when supplied. With no specified size, lyrics use 100 script px and ruby uses 50. Pass `--size` to override the body size. Ruby follows at half that size.

`--highlight switch` changes the whole syllable on onset. Use `none` to show the waiting style throughout. Quote hex colours in a shell so that the hash character reaches the program.

## Build a custom Scene

```sh
python -m kara_templater examples/karaoke.ass build/custom.hook --effect examples/basic_wipe.py
```

A template exposes `build(document) -> Scene`. Configure the tracks and frame rate inside this function when supplying an effect file. The command builds the returned scene and writes the output path you selected.

## Choose output format and budgets

```sh
python -m kara_templater examples/karaoke.ass build/resources --resources
python -m kara_templater examples/karaoke.ass build/lead.hook --max-bytes 8000000
python -m kara_templater --help
```

`--resources` writes the shader, textures and metadata to a new directory. Create its parent first and choose a fresh destination for each export. `--max-bytes` sets a budget for a packed Hook. `--fps` supplies the fallback rate for hosts that use frame numbers.

## Next steps

- [Play and render a Hook](../output/hook.md)
- [Troubleshooting](../output/troubleshooting.md)
