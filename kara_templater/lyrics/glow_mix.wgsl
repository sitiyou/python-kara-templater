
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, front: f32, axis: vec2<f32>,
         origin: f32, sigma: f32, before: vec3<f32>, after: vec3<f32>, alphas: vec2<f32>) -> vec4<f32> {
    let distance = (front - dot(ctx.local, axis) + origin) / sigma;
    let x = abs(distance) * 0.7071067812;
    let t = 1.0 / (1.0 + 0.3275911 * x);
    let error = 1.0 - (((((1.061405429 * t - 1.453152027) * t)
                         + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * exp(-x * x);
    let weight = 0.5 + 0.5 * sign(distance) * error;
    let a = (1.0 - weight) * alphas.x;
    let b = weight * alphas.y;
    return vec4<f32>((before * a + after * b) / max(a + b, 0.000001), ink.a * (a + b));
}
