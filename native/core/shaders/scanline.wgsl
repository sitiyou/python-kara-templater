
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, front: f32, inverse_scale: f32,
         axis: vec2<f32>, origin: f32, color: vec3<f32>, width: f32,
         softness: f32, rows: vec2<f32>, strength: f32, overlay: f32) -> vec4<f32> {
    var weight = 0.0;
    let distance = abs(dot(ctx.local, axis) - origin - front);
    let half_width = width * 0.5;
    let room = half_width * inverse_scale - distance;
    if ctx.component <= 1 && ctx.local.y >= rows.x && ctx.local.y < rows.y && room > 0.0 {
        let transition = min(softness, half_width) * inverse_scale;
        weight = strength * smoothstep(0.0, max(transition, 0.000001), room);
    }
    if overlay > 0.0 { return vec4<f32>(color, ink.a * weight); }
    return vec4<f32>(mix(ink.rgb, color, weight), ink.a);
}
