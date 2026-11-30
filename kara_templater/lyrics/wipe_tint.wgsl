
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, front: f32,
         axis: vec2<f32>, waiting: vec3<f32>, feather: f32) -> vec4<f32> {
    let distance = front - dot(ctx.local, axis);
    let half_width = max(feather * 0.5, 0.000001);
    let weight = select(step(0.0, distance), smoothstep(-half_width, half_width, distance), feather > 0.0);
    return vec4<f32>(mix(waiting, ink.rgb, weight), ink.a);
}
