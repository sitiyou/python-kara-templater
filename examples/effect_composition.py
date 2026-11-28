"""Three independently animated cue icons driven by a shared sweep front."""

from kara_templater import (
    BLUE,
    RED,
    CueContext,
    Document,
    EventOrigin,
    Jump,
    KeyframeFront,
    Lifetime,
    ObjectGroup,
    OnCrossing,
    Scene,
    SourceRef,
    Vec2,
    VisualState,
    WipeCue,
)


def build() -> Scene:
    """Sweep across three circles, jumping on the first visit to each center."""
    lifetime = Lifetime(0, 2.4)
    context = CueContext("count", lifetime, (0, .4, .8, 1.2, 2.4),
                         EventOrigin((SourceRef("lead"),), "cue"))
    cue = WipeCue(
        count=3, size=20, spacing=20, before=BLUE, after=RED,
        front=KeyframeFront(((0, 0), (1.2, 1), (2.4, 0))),
        on_crossing=(OnCrossing(Jump(height=8), duration=.2),),
    )(context)
    row = ObjectGroup(id="cue-row", children=cue.objects, lifetime=lifetime,
                      state=VisualState(position=Vec2(10, 30)))
    return Scene(Document.create(width=160, height=96)).add(row)
