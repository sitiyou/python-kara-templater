"""Compile ordered Scene channel writes into seekable shader invocations."""

from dataclasses import dataclass
from math import pi

from ..._karaoke_motion import RowSlide, ZoomScale
from ..._scene_tree import SceneLeaf
from ...easing import ProgressCurve, ease_in, ease_in_out, ease_out
from ...geometry import Vec2
from ...scene_animation import (
    AnimationClip,
    Channel,
    CurveIn,
    DriftOut,
    FadeIn,
    FadeOut,
    Jump,
    ScalePulse,
    ShaderMotion,
    Slide,
    StateAnimation,
    Transform,
    Tween,
    VisualState,
    evaluate_clips,
    linear_rate,
    local_seconds,
    smooth_rate,
    smoother_rate,
)

CHANNELS: tuple[Channel, ...] = ("position", "scale", "skew", "rotation", "opacity", "border", "fill", "outline")


@dataclass(frozen=True)
class Invocation:
    program: ShaderMotion
    start: float
    duration: float
    captured: VisualState | None
    rate: int | ProgressCurve = 0


@dataclass(frozen=True)
class MotionLayer:
    base: VisualState
    invocations: tuple[Invocation, ...] = ()


type ComposedMotion = tuple[MotionLayer, ...]


def _rate(rate: object) -> int | ProgressCurve | None:
    rates = (linear_rate, smooth_rate, smoother_rate, ease_in, ease_out, ease_in_out)
    for index, function in enumerate(rates):
        if rate is function:
            return index
    owner = getattr(rate, "__self__", None)
    if type(owner) is ProgressCurve and rate == owner.at:
        return owner
    return None


def _program(animation: StateAnimation) -> tuple[ShaderMotion, int | ProgressCurve] | None:
    if isinstance(animation, ShaderMotion):
        return animation, 0
    if type(animation) not in (Tween, Transform, Slide, RowSlide, FadeIn, FadeOut, Jump, ScalePulse, DriftOut, CurveIn):
        return None
    rate = _rate(getattr(animation, "rate", linear_rate))
    if rate is None:
        return None
    body: str
    parameters: tuple[float, ...]
    match animation:
        case Jump(height=height):
            body, parameters = "pos.y -= item(data)*sin(item(data+1)*p)*float(p>0. && p<1.);", (height, pi)
        case FadeIn():
            body, parameters = "alpha *= q;", ()
        case FadeOut():
            body, parameters = "alpha *= 1.-q;", ()
        case Slide(offset=offset, entering=entering, fast_reveal=fast):
            body = """
                bool entering=item(data+2)>0.;
                pos += pairAt(data)*(entering ? 1.-q : q);
                alpha *= !entering ? 1.-q : item(data+3)>0. ? min(1.,4.*p) : q;
            """
            parameters = offset.x, offset.y, int(entering), int(fast)
        case ScalePulse(pivot=pivot, peak=peak, peak_at=attack):
            pivot = pivot or Vec2()
            body = """
                float peak=item(data+3);
                float phase=min(p/peak,(1.-p)/(1.-peak));
                mat2 before=basisOf(scale,skew,angle);
                scale *= 1.+(item(data+2)-1.)*curveWeight(rate,phase);
                pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
            """
            parameters = pivot.x, pivot.y, peak, attack
        case DriftOut(offset=offset, scale=scale, pivot=pivot, travel_rate=travel):
            if travel is not None and travel not in (animation.rate, linear_rate):
                return None
            pivot = pivot or Vec2()
            body = """
                mat2 before=basisOf(scale,skew,angle);
                scale *= mix(1.,item(data+4),q);
                pos += (before-basisOf(scale,skew,angle))*pairAt(data);
                pos += pairAt(data+2)*(item(data+5)>0. ? p : q);
                alpha *= 1.-q;
            """
            parameters = pivot.x, pivot.y, offset.x, offset.y, scale, int(travel is linear_rate)
        case CurveIn(offset=offset, bend=bend, scale=scale, rotation=rotation, pivot=pivot):
            pivot = pivot or Vec2()
            body = """
                mat2 before=basisOf(scale,skew,angle);
                float k=1.-q;
                scale*=mix(item(data+6),1.,q);
                angle+=item(data+7)*k;
                pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
                pos+=pairAt(data+2)*k*k+pairAt(data+4)*2.*q*k;
                alpha*=q;
            """
            parameters = pivot.x, pivot.y, offset.x, offset.y, bend.x, bend.y, scale, rotation
        case Transform(offset=offset, scale=scale, rotation=rotation, opacity=opacity, pivot=pivot, pivot_space=space):
            if callable(offset) or callable(rotation) or callable(opacity) or (callable(scale) and not isinstance(scale, ZoomScale)):
                return None
            pivot, offset = pivot or Vec2(), offset or Vec2()
            factor = scale if isinstance(scale, Vec2) else Vec2(1, 1) * (
                1 if scale is None or isinstance(scale, ZoomScale) else scale
            )
            zoom = ""
            parameters = (
                pivot.x, pivot.y, offset.x, offset.y, factor.x, factor.y,
                rotation or 0, opacity if opacity is not None else 1,
            )
            if isinstance(scale, ZoomScale):
                zoom = """
                    float t=p*item(data+9), note=item(data+8);
                    float d=t<=note ? 1.-t/note : min(1.,(t-note)/0.30);
                    factor *= 1.+0.10*(1.-pow(clamp(d,0.,1.),item(data+10)));
                """
                parameters += scale.note, scale.duration, scale.exponent
            if scale is None and rotation is None:
                body = "pos+=pairAt(data+2); alpha*=item(data+7);"
            elif space == "local":
                body = "vec2 pivot=pairAt(data), factor=pairAt(data+4);" + zoom
                body += """
                    mat2 before=basisOf(scale,skew,angle);
                    scale*=factor;
                    angle+=item(data+6);
                    pos+=(before-basisOf(scale,skew,angle))*pivot+pairAt(data+2);
                    alpha*=item(data+7);
                """
            else:
                body = "vec2 pivot=pairAt(data), factor=pairAt(data+4);" + zoom
                body += """
                    float rotation=item(data+6);
                    mat2 parent=basisOf(factor,vec2(0.),rotation);
                    pos=pivot+parent*(pos-pivot)+pairAt(data+2);
                    if(all(equal(skew,vec2(0.))) && (factor.x==factor.y || angle==0.)) {
                        scale*=factor;
                        angle+=rotation;
                    } else {
                        decomposeBasis(parent*basisOf(scale,skew,angle),scale,skew,angle);
                    }
                    alpha*=item(data+7);
                """
        case Tween(target=target):
            if not animation.channels <= set(CHANNELS):
                return None
            parameters_list: list[float] = []
            statements = []
            fields = ("pos", "scale", "skew", "angle", "alpha", "pen", "fill", "outline")
            for name, variable in zip(CHANNELS, fields, strict=True):
                if name not in animation.channels:
                    continue
                value = getattr(target, name)
                index = len(parameters_list)
                if name in ("fill", "outline"):
                    parameters_list.extend((value.red, value.green, value.blue))
                    expr = f"roundEven(mix({variable}*255.,rgbAt(data+{index}),q))/255."
                elif isinstance(value, Vec2):
                    parameters_list.extend((value.x, value.y))
                    expr = f"mix({variable},pairAt(data+{index}),q)"
                else:
                    parameters_list.append(value)
                    expr = f"mix({variable},item(data+{index}),q)"
                statements.append(f"{variable}={expr};")
            body, parameters = "\n".join(statements), tuple(parameters_list)
        case _:
            return None
    return ShaderMotion(animation.sample, animation.channels, body, parameters), rate


def _eligible(clip: AnimationClip, time: float) -> bool:
    return local_seconds(clip.start, 0) <= time and (clip.hold or time < local_seconds(clip.end, 0))


def lower_composed_motion(leaf: SceneLeaf, time: float) -> ComposedMotion | None:
    layers: list[MotionLayer] = []
    for node in (*leaf.parents, leaf.node):
        now = local_seconds(time, node.time_origin)
        if not any(_eligible(c, now) and now < local_seconds(c.end, 0) for c in node.animations):
            layers.append(MotionLayer(node.at(time)))
            continue
        base = node.state
        captured_clips = tuple(sorted((c for c in node.animations if not c.compose), key=lambda c: c.start))
        ordered = (*captured_clips, *(c for c in node.animations if c.compose))
        applies: list[Invocation] = []
        for index, clip in enumerate(ordered):
            if not _eligible(clip, now):
                continue
            lowered = _program(clip.animation)
            if lowered is None or (node is not leaf.node and "border" in clip.animation.channels):
                return None
            program, rate = lowered
            captured = None if clip.compose else evaluate_clips(base, captured_clips[:index], clip.start)
            applies.append(Invocation(program, node.time_origin + clip.start, clip.duration, captured, rate))
        layers.append(MotionLayer(base, tuple(applies)))
    return tuple(layers)
