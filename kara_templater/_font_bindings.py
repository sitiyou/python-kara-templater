from typing import Any, Literal, TypedDict, cast


class _ShapeFontBinding(TypedDict):
    kind: Literal["shape"]
    index: int
    fonts: list[int]


class _TextFontBinding(TypedDict):
    kind: Literal["text"]
    indices: list[int]
    fonts: list[int]


class _TrackFontBinding(TypedDict):
    kind: Literal["track"]
    indices: list[int]
    fonts: list[int] | None
    ruby: list[int]


def _apply_font_bindings(
    scene: dict[str, object],
    bindings: list[_ShapeFontBinding | _TextFontBinding | _TrackFontBinding],
) -> None:
    for binding in bindings:
        if binding["kind"] == "shape":
            definitions = cast(dict[str, Any], scene["definitions"])
            definitions["shapes"][binding["index"]]["fonts"] = binding["fonts"]
            continue
        draws = cast(list[dict[str, Any]], scene["draws"])
        *groups, leaf = binding["indices"]
        for index in groups:
            draws = draws[index]["group"]["draws"]
        draw = draws[leaf]
        if binding["kind"] == "text":
            shape = draw["text"] if "text" in draw else draw["path"]
            shape["fonts"] = binding["fonts"]
        else:
            track = draw["track"]
            if binding["fonts"] is not None:
                track["fonts"] = binding["fonts"]
            if binding["ruby"]:
                track["rubyFonts"] = binding["ruby"]
