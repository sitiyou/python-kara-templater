"""Prepare a Scene once and export multiple time windows rapidly."""

from pathlib import Path

from kara_templater import Color, Document, Scene, Track, WipeHighlight


def export_windows(ass_path: Path, out_dir: Path) -> list[Path]:
    """Snapshot a song once and export two independent Hook windows."""
    doc = Document.load(ass_path)
    scene = Scene(width=doc.width, height=doc.height).add(
        Track(
            source=doc,
            font="sans-serif",
            size=48.0,
            highlight=WipeHighlight(color=Color.hex("#38bdf8")),
        )
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with scene.prepare() as prepared:
        for idx, (start, end) in enumerate(((0.0, 2.0), (2.0, 4.0))):
            dest = out_dir / f"window_{idx}.hook"
            dest.write_bytes(prepared.export_hook(start=start, end=end))
            written.append(dest)
    return written


if __name__ == "__main__":
    export_windows(Path(__file__).with_name("karaoke.ass"), Path("build/prepared_preview"))
