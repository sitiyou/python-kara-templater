import json
from dataclasses import asdict
from pathlib import Path

import pytest

from kara_templater import (
    component_catalog,
    component_preview_resource,
    effect_components,
)
from tools.build_component_library import describe_cards, publish_previews


def test_catalog_serializes_the_effects_for_the_requested_height(tmp_path: Path) -> None:
    for height in (720, 1080):
        catalog = component_catalog(script_height=height, preview_directory=tmp_path)
        components = {
            name: asdict(spec)
            for name, spec in effect_components(script_height=height).items()
        }
        assert catalog["components"] == json.loads(json.dumps(components))
        assert catalog["script_height"] == height
        assert catalog["schema_version"] == 1
        assert not catalog["cards"]


def test_partial_preview_export_keeps_existing_media(tmp_path: Path) -> None:
    stage = tmp_path / "stage"
    public = stage / "public"
    public.mkdir(parents=True)
    output = tmp_path / "output"
    catalog = describe_cards()
    assert catalog["preferred_cards"]["echo"] == "lyric-echo"
    for card_id, component in (("entry-fade", "entry-fade"), ("lyric-echo", "echo")):
        (public / "poster.jpg").write_bytes(card_id.encode())
        card = catalog["cards"][card_id].copy()
        card["poster"] = "poster.jpg"
        partial = catalog.copy()
        partial["cards"] = {card_id: card}
        partial["preferred_cards"] = {component: card_id}
        publish_previews(
            stage,
            partial,
            output,
            merge=True,
        )
    exported = component_catalog(preview_directory=output)
    assert exported["preferred_cards"] == {"entry-fade": "entry-fade", "echo": "lyric-echo"}
    for card_id, card in exported["cards"].items():
        resource = component_preview_resource(card["poster"], preview_directory=output)
        assert resource.read_bytes() == card_id.encode()
    with pytest.raises(ValueError, match="invalid component preview"):
        component_preview_resource("../poster.jpg", preview_directory=output)


def test_track_can_combine_waiting_and_sung_gradients_and_outer_strokes():
    from kara_templater import (
        ComponentSelection,
        KaraokeEffects,
        LyricGradient,
        Track,
        compose_track,
    )

    track = compose_track(Track(id="lead"), (
        ComponentSelection("edge", "lyric-gradient", values={
            "phase": "waiting", "channel": "outline", "start_position": 0.18, "end_position": 0.86,
        }),
        ComponentSelection("face", "lyric-gradient"),
        ComponentSelection("dark", "outline", values={"width": 3}),
        ComponentSelection("light", "outline", values={"phase": "sung", "width": 2}),
    ))
    effect, = track.effects
    assert isinstance(effect, KaraokeEffects)
    assert isinstance(effect.base_material, LyricGradient)
    assert effect.base_material.channel == "outline" and effect.base_material.positions == (0.18, 0.86)
    assert isinstance(effect.material, LyricGradient) and effect.material.channel == "fill"
    assert effect.secondary_outline and effect.secondary_outline.width == 3
    assert effect.after_secondary_outline and effect.after_secondary_outline.width == 2
