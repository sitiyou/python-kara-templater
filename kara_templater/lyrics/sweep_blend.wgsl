
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, waiting: vec3<f32>,
         phase: f32, front: vec3<f32>, has_front: f32) -> vec4<f32> {
    let base = mix(waiting, ink.rgb, smoothstep(0.0, 1.0, phase));
    let glow = smoothstep(0.0, 0.16, phase) * (1.0 - smoothstep(0.42, 0.78, phase));
    return vec4<f32>(mix(base, front, glow * has_front), ink.a);
}
