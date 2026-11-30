"""Typed lyric projections enter the same pipeline without an ASS round trip."""

from dataclasses import replace
from pathlib import Path

import pytest

from kara_templater import (
    BLUE,
    RED,
    WHITE,
    BarsCue,
    CueMarker,
    CuePreset,
    Document,
    FadeIn,
    KaraokeEffects,
    KaraokeRows,
    Layout,
    Lifetime,
    Line,
    LyricRule,
    LyricSource,
    Style,
    TextAppearance,
    TextRun,
    Track,
    build_lyric_scene,
    compile_scene_hook,
    compile_track_hook,
    layout_tracks,
)
from kara_templater.document_lyrics import (
    DocumentLyrics,
    LyricMapping,
    LyricSegment,
    LyricUnit,
    RubyText,
)
from kara_templater.document_text import DocumentText, TimedTextSpan
from kara_templater.lyrics.layout import layout_lyrics


def structured():
    appearance = TextAppearance(
        "Default", RED, WHITE, BLUE, BLUE, frozenset(("primary",))
    )
    body = DocumentText(None, (), (TextRun("A|#", 0, 3, appearance),), (), (), ())
    reading = replace(body, runs=(TextRun("ei", 0, 2, appearance),))
    ruby = RubyText(reading, (LyricMapping(0, 2, 0, 2),))
    segments = tuple(
        LyricSegment(TimedTextSpan(0, 3, start, end, "k"), 0, 3, ruby)
        for start, end in ((1.0003, 1.4456), (2.0007, 2.2234))
    )
    lyrics = DocumentLyrics(
        body, body, (LyricMapping(0, 3, 0, 3),), (LyricUnit(0, 3, segments),)
    )
    return LyricSource.from_lyrics(
        "structured:verse", lyrics, display=Lifetime(0.5, 2.5)
    )


@pytest.mark.parametrize("gap", [0, 0.02, 0.1])
def test_one_reading_holds_body_progress_across_a_rest(gap):
    (unit,) = structured().lyrics.units
    first, second = unit.segments
    second = replace(second, timing=replace(second.timing, start=first.timing.end + gap))
    unit = replace(unit, segments=(first, second))
    assert unit._body_parts() == ((first.timing, 0, 0.5), (second.timing, 0.5, 1))
    assert replace(unit, repeat=True)._body_parts() == ((first.timing, 0, 1), (second.timing, 0, 1))


def document():
    return Document.create(
        width=320,
        height=180,
        styles=(Style(fontname="DejaVu Sans", fontsize=30, shadow=0, outline=0),),
    )


@pytest.mark.parametrize("layout", [None, Layout(rows=2, alignment="alternating")])
def test_chapter_restarts_rotation_without_a_cue(layout):
    doc = document()
    for start in (6000, 8000, 10000, 12000, 14000):
        doc.records.append(Line(start_time=start, end_time=start + 500, text=r"{\k50}A"))
    inputs = tuple(
        LyricSource.from_lyrics(str(i), plan.source.lyrics, display=plan.source.display,
                                chapter="verse" if i < 3 else "chorus")
        for i, plan in enumerate(build_lyric_scene(doc, tracks=(Track(id="base"),)).plans)
    )
    def rows(allocator):
        scene = build_lyric_scene(document(), inputs=inputs, tracks=(Track(id="main", layout=allocator),))
        return [plan.placement.row for plan in scene.plans]
    assert rows(layout) == [0, 1, 0, 0, 1]
    assert rows(replace(layout or KaraokeRows(), reset_on_lead=False)) == [0, 1, 0, 1, 0]


@pytest.mark.parametrize("stored_in_document", [False, True])
def test_structured_literal_text_repeats_ruby_and_precision_survive_without_records(stored_in_document):
    source = structured()
    canvas = document()
    doc = Document.create(
        width=canvas.meta.res_x,
        height=canvas.meta.res_y,
        styles=tuple(canvas.styles.values()),
        lyric_sources=(source,) if stored_in_document else (),
    )
    inputs = () if stored_in_document else (source,)
    original = doc.dumps()
    scene = build_lyric_scene(
        doc,
        inputs=inputs,
        tracks=(
            Track(
                id="main",
                effects=(LyricRule("line", "enter", FadeIn(), duration=0.1),),
            ),
        ),
    )
    line = scene.lines[0]
    assert line.layout.body.record_index is None
    assert line.layout.body.source.text == "A|#"
    assert len(line.query("segment")) == 2
    assert line.query("segment")[0].timing[0].start == 1.0003
    assert line.query("segment")[1].timing[0].end == 2.2234
    assert len(line.layout.ruby) == 2
    assert all(
        character.object.state.fill == RED for character in line.layout.body.characters
    )
    assert not scene.replace_records
    assert doc.dumps() == original
    result = scene.ass.compile()
    assert not any(
        record.effect.startswith("kara:source") for record in result.document.lines
    )
    for report in result.objects:
        assert report.origin is not None
        assert all(ref.source_id == source.id for ref in report.origin.sources)
    regenerated = build_lyric_scene(
        result.document,
        inputs=inputs,
        tracks=(
            Track(
                id="main",
                effects=(LyricRule("line", "enter", FadeIn(), duration=0.1),),
            ),
        ),
    ).ass.compile()
    assert regenerated.document.dumps() == result.document.dumps()


def test_same_structured_source_has_independent_views_and_only_ass_sources_are_replaced():
    source = structured()
    doc = document()
    doc.records.append(
        Line(start_time=3000, end_time=4000, text=r"{\k100}ASS", actor="parsed")
    )
    index = len(doc.records) - 1
    scene = build_lyric_scene(
        doc,
        inputs=(source,),
        tracks=(
            Track(id="main"),
            Track(id="copy", source=lambda item: item.record_index is None),
        ),
    )
    assert [plan.source.id for plan in scene.plans].count(source.id) == 2
    assert len({line.id for line in scene.lines}) == 3
    assert scene.replace_records == {index}
    assert scene.plans[-1].source.record_index is None
    assert scene.ass.compile().event_count > 0
    with pytest.raises(ValueError, match="duplicate lyric source"):
        build_lyric_scene(doc, inputs=(source, source), tracks=(Track(id="main"),))
    with pytest.raises(ValueError, match="without ASS record ownership"):
        build_lyric_scene(doc, inputs=(replace(source, record_index=index),), tracks=())


def test_structured_cue_uses_same_measurement_and_occupancy():
    source = structured()
    projection = source.lyrics
    body = replace(projection.body, cues=(CueMarker("lead", "bars"),))
    projection = replace(projection, body=body)
    source = LyricSource.from_lyrics(source.id, projection, display=source.display)
    scene = build_lyric_scene(
        document(),
        inputs=(source,),
        tracks=(
            Track(
                id="main",
                layout=Layout(rows=3),
                cues={"bars": CuePreset(factory=BarsCue())},
            ),
        ),
    )
    assert scene.plans[0].layout_request.lead
    assert len(scene.lines[0].query("cue")) == 1
    assert scene.plans[0].placement.display.start <= scene.lines[0].lifetime.start


def test_projection_measurement_does_not_dereference_provenance_indices():
    source = structured()
    lyrics = replace(
        source.lyrics, source=replace(source.lyrics.source, record_index=999)
    )
    measured = layout_lyrics(document(), lyrics, id="external", display=source.display)
    assert measured.body.record_index == 999
    assert measured.body.source.text == "A|#"


def test_invalid_projection_ranges_fail_before_measurement():
    source = structured()
    lyrics = source.lyrics
    malformed = replace(lyrics, units=(replace(lyrics.units[0], start=1),))
    with pytest.raises(ValueError, match="contiguous body"):
        layout_lyrics(document(), malformed, id="invalid", display=source.display)
    body = replace(lyrics.body, runs=(replace(lyrics.body.runs[0], end=4),))
    with pytest.raises(ValueError, match="contiguous decoded"):
        layout_lyrics(
            document(), replace(lyrics, body=body), id="invalid", display=source.display
        )


def test_feathered_wipe_requires_hook(tmp_path) -> None:
    from kara_templater import LyricHighlights, SceneCompileError, StatePatch

    source = structured()
    first = source.lyrics.units[0].segments[0]
    unit = replace(source.lyrics.units[0], segments=(first,))
    projection = replace(source.lyrics, units=(unit,))
    source = LyricSource.from_lyrics("ink", projection, display=source.display)
    recipe = LyricHighlights.from_timing(
        StatePatch(fill=RED), base_paint=StatePatch(fill=BLUE),
        hook_feather=12, edge_duration=0,
    )
    scene = build_lyric_scene(document(), inputs=(source,), tracks=(Track(id="ink", effects=(recipe,)),))
    original = scene.objects.copy()
    with pytest.raises(SceneCompileError, match="feathered wipes"):
        scene.ass.compile()
    scene.export(tmp_path / "sweep.hook", fps=24)
    assert all(a is b for a, b in zip(scene.objects, original, strict=True))


@pytest.mark.parametrize(("timing", "exit_effect", "exit_duration"), (
    ("zoom_pulse", "fade", 0.3),
    ("utopia", "utopia", 0.45),
))
def test_strict_preview_keeps_absolute_indices_and_neighbor_placement(
    timing, exit_effect, exit_duration,
):
    doc = document()
    for i in range(32):
        start = 1000 + i * 1500
        doc.records.append(Line(start_time=start, end_time=start + 700, text=r"{\k70}A|a" if i % 3 else r"{\k70}W"))
    inputs = tuple(
        LyricSource.from_lyrics(str(i), plan.source.lyrics, display=plan.source.display, chapter=str(i // 7))
        for i, plan in enumerate(build_lyric_scene(doc, tracks=(Track(id="base"),)).plans)
    )
    track = Track(id="indexed", layout=Layout(rows=3), effects=(
        KaraokeEffects(highlight=timing, exit=exit_effect, exit_duration=exit_duration),
    ))
    def build(window):
        return build_lyric_scene(document(), inputs=inputs, tracks=(track,), preview_interval=window)
    whole = build(None)
    for start in (40.5, 9.5, 22.0, 60.0):
        subset = build((start, start + 2))
        expected = [p for p in whole.plans if p.placement.display.start < start + 2
                    and p.placement.display.end > start]
        assert [(p.line.track_index, p.placement) for p in subset.plans] == [
            (p.line.track_index, p.placement) for p in expected]


def test_portable_track_preserves_structured_notes_alongside_timed_ass():
    src = structured()
    doc = Document.create(width=640, height=360, lyric_sources=(src,))
    doc.records.append(Line(start_time=5000, end_time=6000, text=r"{\k30}B"))
    font = Path(__file__).with_name("fonts").joinpath("DejaVuSans.ttf").read_bytes()
    options = {"size": 40, "bold": True, "track": {"transitions": {"entry": "tilt_pop", "exit": "fade"}}}
    output = {"end": 7, "sourceFps": 24, "highlight": {"type": "wipe", "color": 0xa8fe0000}}
    lines = [
        {"id": "structured:verse", "display": [0.5, 2.5], "text": "A|#", "units": [
            {"range": [0, 3], "segments": [
                {"time": [1.0003, 1.4456], "reading": "ei"}, {"time": [2.0007, 2.2234], "reading": "ei"},
            ]},
        ]},
        {"id": "ass-line", "display": [5, 6], "text": "B",
         "units": [{"range": [0, 1], "segments": [{"time": [5, 5.3]}]}]},
    ]
    from_doc = compile_track_hook(doc, options, output, fonts=(font,))
    assert from_doc == compile_track_hook({"width": 640, "height": 360, "lines": lines},
                                          options, output, fonts=((font, 0),), ruby_fonts=(font,))
    track = {"track": {"source": doc, "layout": options, "output": {"highlight": output["highlight"]}}}
    scene = {"width": 640, "height": 360, "end": 7, "sourceFps": 24}
    assert compile_scene_hook({**scene, "draws": [track]}, fonts=(font,)) == from_doc
    stamp = {"first": 1, "stop": 2, "text": {"size": 40, "value": "A"}, "transform": [1, 0, 0, 1, 300, 200]}
    assert compile_scene_hook({**scene, "draws": [track, stamp]}, fonts=(font,)) != compile_scene_hook(
        {**scene, "draws": [stamp, track]}, fonts=(font,))
    assert from_doc != compile_track_hook(doc.dumps(), options, output, fonts=(font,))
    with pytest.raises(ValueError, match="budget"):
        compile_track_hook(doc, options, {"maxBytes": 1}, fonts=(font,))
    with pytest.raises(ValueError, match="font stack"):
        compile_track_hook(doc, options, fonts=())


def test_document_tempo_drives_portable_count_in_and_allows_track_override():
    doc = Document.create(width=320, height=180, bpm=120)
    marker = CueMarker("count", "intro").markup()
    doc.records.append(Line(start_time=5500, end_time=6500, text=marker + r"{\k50}A"))
    cue_track = {"cues": {"intro": {"type": "bars"}}}
    options = {"size": 40, "track": cue_track}
    font = Path(__file__).with_name("fonts").joinpath("DejaVuSans.ttf").read_bytes()
    output = {"end": 7}
    def render(source, bpm=None):
        track = cue_track if bpm is None else {**cue_track, "bpm": bpm}
        return compile_track_hook(source, {**options, "track": track}, output, fonts=(font,))

    result = render(doc)
    assert result == render(doc.dumps(), 120)
    assert result != render(doc.dumps())
    assert render(doc, 100) == render(doc.dumps(), 100) != result
    assert compile_scene_hook({"width": 320, "height": 180, **output, "draws": [
        {"track": {"source": doc, "layout": options}}
    ]}, fonts=(font,)) == result


def test_portable_handoffs_keep_shared_sources_and_report_required_overlap():
    doc = document()
    doc.records.extend([
        Line(start_time=1500, end_time=2000, text=r"{\k50}A"),
        Line(start_time=2600, end_time=3200, text=r"{\k60}B"),
    ])
    first, second = len(doc.records) - 2, len(doc.records) - 1
    fonts = (Path(__file__).with_name("fonts").joinpath("DejaVuSans.ttf").read_bytes(),)
    def layer(record):
        return {"source": doc, "layout": {"size": 40, "track": {"policy": "strict", "records": [record]}}}
    tracks = [layer(first), layer(second)]
    scene = {"width": 320, "height": 180, "end": 5, "draws": [{"track": t} for t in tracks]}
    assert compile_scene_hook({**scene, "reconcileTracks": True}, fonts=fonts) != compile_scene_hook(scene, fonts=fonts)
    batch = layout_tracks(tracks, fonts=fonts)
    assert batch["conflicts"] == []
    assert layout_tracks([tracks[0], tracks[0]], fonts=fonts)["conflicts"] == []
    assert isinstance(doc.records[second], Line)
    doc.records[second].start_time = 1600
    assert layout_tracks(tracks, fonts=fonts)["conflicts"]


def test_source_filter_selects_same_authored_metadata_before_layout():
    from kara_templater import SourceFilter
    from kara_templater._source_records import write_source_marker

    src = replace(structured(), chapter="verse", actor="Lead", effect="A:B")
    doc = Document.create(width=320, height=180, styles=(Style(shadow=0),), lyric_sources=(src,))
    doc.records.extend((
        Line(text=r"{\k20}V", start_time=4000, end_time=4600, actor="Lead", comment=True,
             effect=write_source_marker("karaoke", "saved:id", "A:B")),
        Line(text=r"{\k20}🛸", start_time=6000, end_time=6600, actor="Back", effect="A:B"),
    ))
    fonts = [Path(__file__).with_name("fonts").joinpath("DejaVuSans.ttf").read_bytes()]
    for query, expected in [
        (SourceFilter(actor=("Lead", "Other"), effect="A:B"), [src.id, "saved:id"]),
        (SourceFilter(chapter="verse", style="Default"), [src.id]),
        (SourceFilter(id="saved:id"), ["saved:id"]),
        (SourceFilter(actor=()), []),
        (SourceFilter(actor="lead"), []),
    ]:
        assert query(src) == (src.id in expected)
        scene = build_lyric_scene(doc, tracks=(Track(id="selected", source=query),))
        assert [plan.source.id for plan in scene.plans] == expected
        layers = [{"source": doc, "layout": {"size": 24, "track": {"select": query.to_portable()}}}]
        plans = layout_tracks(layers, fonts=fonts)["tracks"]
        assert isinstance(plans, list) and len(plans) == 1
        assert [line["id"] for line in plans[0]["lines"]] == expected


def test_source_track_target_catalog_matches_editable_scaled_glyphs_and_repeated_segments():
    from kara_templater import load_font

    font = Path(__file__).with_name("fonts") / "DejaVuSans.ttf"
    style = Style(fontname=load_font(font).family, fontsize=38, outline=1, shadow=0, scale_x=80, scale_y=130)
    doc = Document.create(width=320, height=180, styles=(style,))
    doc.records.append(Line(start_time=2000, end_time=3000, text=r"{\k30}AV|!xy{\k25}#|hi{\k45}T"))
    line = build_lyric_scene(doc, tracks=(Track(id="s", styles=(style,)),)).plans[0].line
    layout = {"size": 38, "scaleX": 80, "scaleY": 130, "border": 1, "track": {"includeTargets": True}}
    plans = layout_tracks([{"source": doc, "layout": layout}], fonts=(font.read_bytes(),))["tracks"]
    assert isinstance(plans, list)
    catalog = plans[0]["lines"][0]["targets"]
    for target, raw in zip(line.targets, catalog["targets"], strict=True):
        assert target.id.removeprefix(line.id) == raw["id"].removeprefix(catalog["id"])
        assert target.role == raw["role"]
        assert raw["timing"] == [[span.start, span.end] for span in target.timing]
        assert raw["center"] == pytest.approx([target.center.x, target.center.y])
        if target.role == "segment":
            assert raw["nodeId"].removeprefix(catalog["id"]) == target.node_id.removeprefix(line.id)
        if target.role in ("character", "ruby"):
            assert raw["fontSize"] == target.font_size
            assert raw["baseline"] == pytest.approx(target.baseline)
            assert raw["lineX"] == pytest.approx(target._line_x)
            assert raw["cellLeft"] == pytest.approx(target._cell_left)
        if target._reading_span is not None:
            assert raw["visualTiming"] == [[target._reading_span.start, target._reading_span.end]]
