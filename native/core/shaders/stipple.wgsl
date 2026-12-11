fn bucket(data: i32, layout_offset: i32, grid_offset: i32, local: vec2f, progress: f32) -> i32 {
    let size = vec2i(ref_at(data + layout_offset + 4), ref_at(data + layout_offset + 5));
    let cell = clamp(
        vec2i(floor((local - pair_at(data + layout_offset)) * pair_at(data + layout_offset + 2))),
        vec2i(0), size - vec2i(1),
    );
    let bins = ref_at(data + layout_offset + 6);
    let phase = min(i32(clamp(progress, 0.0, 1.0) * f32(bins)), bins - 1);
    return data + ref_at(data + grid_offset + (phase * size.y + cell.y) * size.x + cell.x);
}

fn dot_index(cell: i32, index: i32) -> i32 {
    return (ref_at(cell + 1 + index / 2) >> u32(10 * (index % 2))) & 1023;
}

struct ParticleMask {
    origin: vec2f,
    inv_size: vec2f,
    size: f32,
}

fn particle_mask(data: i32, offset: i32) -> ParticleMask {
    if offset == 0 {
        return ParticleMask(vec2f(0.0), vec2f(0.0), 0.0);
    }
    return ParticleMask(pair_at(data + offset), mask_uv_scale(), item(data + offset + 2));
}

fn coverage(delta: vec2f, radius: f32, mask: ParticleMask, softness: f32) -> f32 {
    if any(abs(delta) > vec2f(radius + 1.0)) {
        return 0.0;
    }
    if mask.size == 0.0 {
        return clamp(radius + softness - length(delta), 0.0, 1.0);
    }
    let half_size = mask.size * 0.5;
    let texel = clamp(delta / radius * (half_size - 1.0) + half_size, vec2f(0.5), vec2f(mask.size - 0.5));
    return mask_coverage((mask.origin + texel) * mask.inv_size);
}

fn envelope(time: f32, duration: f32, fade_in: f32, fade_out: f32) -> f32 {
    var enter = 1.0;
    var leave = 1.0;
    if fade_in > 0.0 {
        enter = smoothstep(0.0, fade_in, time);
    }
    if fade_out > 0.0 {
        leave = smoothstep(0.0, fade_out, duration - time);
    }
    return enter * leave;
}

fn mix_ink(before: vec4f, after: vec4f, weight: f32) -> vec4f {
    if before.a == after.a {
        return mix(before, after, weight);
    }
    let alpha = vec2f((1.0 - weight) * before.a, weight * after.a);
    let opacity = alpha.x + alpha.y;
    if opacity > 0.0 {
        return vec4f((before.rgb * alpha.x + after.rgb * alpha.y) / opacity, opacity);
    }
    return vec4f(mix(before.rgb, after.rgb, weight), opacity);
}

fn wave(data: i32, local: vec2f, time: f32) -> f32 {
    let p = clamp(time / max(item(data), 1e-5), 0.0, 1.0);
    let line_x = item(data + 5) * local.x + item(data + 6) * local.y + item(data + 7);
    let x = clamp((line_x - item(data + 1)) / max(item(data + 2), 1e-5), 0.0, 1.0);
    let half_feather = 0.5 * item(data + 3);
    if item(data + 4) < 0.5 {
        let q = clamp(p / 0.44, 0.0, 1.0);
        let edge = -half_feather + q * (1.0 + 2.0 * half_feather);
        return smoothstep(edge - half_feather, edge + half_feather, x);
    }
    let q = clamp((p - 0.56) / 0.44, 0.0, 1.0);
    let edge = -half_feather + q * (1.0 + 2.0 * half_feather);
    return 1.0 - smoothstep(edge - half_feather, edge + half_feather, x);
}

fn swarm(data: i32, local: vec2f, time: f32) -> vec4f {
    let p = clamp(time / max(item(data), 1e-5), 0.0, 1.0);
    let end_fade = smoothstep(0.0, 0.03, p) * (1.0 - smoothstep(0.97, 1.0, p));
    let dom_origin = pair_at(data + 1);
    let dom_inv = pair_at(data + 3);
    let amp = item(data + 5);
    let accent = color_at(data + 6);
    let cell = bucket(data, 10, ref_at(data + 18), local, p);
    let count = ref_at(cell);
    let palette = data + ref_at(data + 17);
    let mask = particle_mask(data, ref_at(data + 19));
    var color = vec4f(0.0);
    for (var i = 0; i < count; i += 1) {
        let k = data + 20 + dot_index(cell, i) * 11;
        let dt = p - item(k + 6);
        if dt <= -0.08 || dt >= 0.70 {
            continue;
        }
        let u = clamp(dt / 0.62, 0.0, 1.0);
        let s = clamp(u * u * u * (u * (u * 6.0 - 15.0) + 10.0), 0.0, 1.0);
        let flight = max(0.0, sin(s * 3.14159265));
        var pos = mix(pair_at(k), pair_at(k + 2), s);
        let drift = pair_at(k + 4);
        let radius = item(k + 7) * (0.92 + 0.30 * flight);
        if any(abs(local - pos) > flight * (vec2f(30.0, 52.0) * amp + abs(drift)) + radius + 1.0) {
            continue;
        }
        let n = (pos - dom_origin) * dom_inv;
        let wave_y = (sin(n.x * 5.2 + 0.9) * 34.0 + cos(n.x * 2.6 - n.y * 3.1) * 18.0) * amp;
        let wave_x = (cos(n.y * 4.8 + n.x * 2.2) * 20.0 + sin(n.x * 3.8) * 10.0) * amp;
        pos += vec2f(wave_x, wave_y) * pow(flight, 1.15) + drift * pow(flight, 1.2);
        let cov = coverage(local - pos, radius, mask, 0.6);
        if cov <= 0.0 {
            continue;
        }
        let take = smoothstep(-0.08, 0.06, dt);
        let settle = 1.0 - smoothstep(0.56, 0.70, dt);
        let before = color_at(palette + ref_at(k + 9));
        let after = color_at(palette + ref_at(k + 10));
        let base = mix_ink(before, after, s);
        let tone = item(k + 8);
        var flight_color = base.rgb;
        if tone > 1.5 {
            if accent.a >= 0.0 {
                flight_color = mix(base.rgb, accent.rgb, accent.a);
            } else {
                let luma = dot(base.rgb, vec3f(0.299, 0.587, 0.114));
                flight_color = mix(base.rgb, min(vec3f(1.0), luma + vec3f(0.18, 0.12, 0.06)), 0.55);
            }
        } else if tone > 0.5 {
            let luma = dot(base.rgb, vec3f(0.299, 0.587, 0.114));
            flight_color = mix(base.rgb, luma * vec3f(0.84, 0.81, 0.78), 0.65);
        }
        let rgb = mix(base.rgb, flight_color, clamp(flight * 1.4, 0.0, 1.0));
        let alpha = cov * take * settle * end_fade * base.a * 0.96;
        color = vec4f(rgb * alpha, alpha) + color * (1.0 - alpha);
    }
    return color;
}

fn ambient(data: i32, local: vec2f, time: f32) -> vec4f {
    let fade = envelope(time, item(data), item(data + 1), item(data + 2));
    let base = color_at(data + 3);
    let cell = bucket(data, 7, ref_at(data + 14), local, 0.0);
    let count = ref_at(cell);
    let mask = particle_mask(data, ref_at(data + 15));
    var color = vec4f(0.0);
    for (var i = 0; i < count; i += 1) {
        let k = data + 16 + dot_index(cell, i) * 6;
        let phase = item(k + 3);
        let pos = pair_at(k) + sin(time * vec2f(0.85, 1.445) + vec2f(phase, phase + 1.57079633)) * pair_at(k + 4);
        let alpha = coverage(local - pos, item(k + 2), mask, 0.55) * fade * base.a;
        color = vec4f(base.rgb * alpha, alpha) + color * (1.0 - alpha);
    }
    return color;
}

fn vignette(data: i32, local: vec2f, time: f32) -> vec4f {
    let progress = clamp(time / item(data), 0.0, 1.0);
    let stage_time = time + item(data + 1);
    let fade = envelope(stage_time, item(data + 2), item(data + 3), item(data + 4));
    let beat = sin(stage_time * item(data + 5));
    let breath = 0.5 * item(data + 6) * beat;
    let sway = item(data + 7);
    let src_center = pair_at(data + 8);
    let dst_center = pair_at(data + 10);
    let flow = item(data + 12);
    let cell = bucket(data, 13, ref_at(data + 20), local, progress);
    let count = ref_at(cell);
    let mask = particle_mask(data, ref_at(data + 21));
    let palette = data + ref_at(data + 22);
    let morph = ref_at(data + 23) != 0;
    let stride = select(6, 12, morph);
    var color = vec4f(0.0);
    for (var i = 0; i < count; i += 1) {
        let k = data + 24 + dot_index(cell, i) * stride;
        var s = 0.0;
        var lift = 0.0;
        let source_pos = pair_at(k);
        var path = source_pos;
        var pos = source_pos;
        var first_color = palette + ref_at(k + 4);
        var last_color = first_color;
        var radius = item(k + 2);
        var phase = item(k + 3);
        var opacity = item(k + 5);
        if morph {
            let u = clamp(progress * 1.24 - item(k + 6), 0.0, 1.0);
            s = clamp(u * u * u * (u * (u * 6.0 - 15.0) + 10.0), 0.0, 1.0);
            lift = max(0.0, sin(s * 3.14159265));
            path = mix(source_pos, pair_at(k + 2), s);
            radius = item(k + 7);
            phase = item(k + 8);
            first_color = palette + ref_at(k + 9);
            last_color = palette + ref_at(k + 10);
            opacity = item(k + 11);
            let drift = pair_at(k + 4);
            let curl = vec2f(48.0, 42.0) * flow;
            let pad = abs(path - mix(src_center, dst_center, s)) * abs(breath) + sway + radius * 1.04 + 1.0;
            if any(abs(local - path) > lift * (curl + abs(drift)) + pad) {
                continue;
            }
            let wave = sin(path.yx * 0.023 + vec2f(phase, phase * 0.71));
            pos = path + (wave * curl + drift) * lift;
        }
        let center = mix(src_center, dst_center, s);
        let wobble = vec2f(sin(stage_time * 2.6 + phase), cos(stage_time * 2.2 + phase * 1.3)) * sway;
        // Keep breathing on the uncurled trajectory, whose bounds are known in Rust.
        pos += (path - center) * breath + wobble;
        radius *= (1.0 + 0.04 * beat) * (1.0 - 0.16 * lift);
        let cov = coverage(local - pos, radius, mask, 0.55);
        if cov <= 0.0 {
            continue;
        }
        let base = mix_ink(color_at(first_color), color_at(last_color), s);
        let alpha = cov * opacity * fade * (1.0 - 0.18 * lift) * base.a;
        color = vec4f(base.rgb * alpha, alpha) + color * (1.0 - alpha);
    }
    return color;
}

fn wake(data: i32, local: vec2f, time: f32) -> vec4f {
    let p = clamp(time / max(item(data), 1e-5), 0.0, 1.0);
    let cell = bucket(data, 1, ref_at(data + 9), local, p);
    let count = ref_at(cell);
    let palette = data + ref_at(data + 8);
    let lift_scale = item(data + 11);
    let mask = particle_mask(data, ref_at(data + 10));
    var color = vec4f(0.0);
    for (var i = 0; i < count; i += 1) {
        let k = data + 12 + dot_index(cell, i) * 12;
        let age = time - item(k + 5);
        let life = item(k + 6);
        if age < 0.0 || age > life {
            continue;
        }
        let u = age / life;
        let drag = item(k + 4);
        let disp = (1.0 - exp(-drag * age)) / drag;
        var pos = pair_at(k) + pair_at(k + 2) * disp;
        pos.x += item(k + 9) * sin(age * 7.5 + item(k + 8)) * u;
        pos.y -= lift_scale * pow(max(age, 0.0), 1.4);
        let radius = item(k + 7) * (1.05 - 0.42 * u);
        let cov = coverage(local - pos, radius, mask, 0.55);
        if cov <= 0.0 {
            continue;
        }
        let fade_in = smoothstep(0.0, 0.08, u);
        let fade_out = 1.0 - smoothstep(0.30, 1.0, u);
        let base = color_at(palette + ref_at(k + 10));
        let alpha = cov * fade_in * fade_out * item(k + 11) * base.a;
        color = vec4f(base.rgb * alpha, alpha) + color * (1.0 - alpha);
    }
    return color;
}

fn dissolve(data: i32, local: vec2f, time: f32) -> vec4f {
    let progress = clamp(time / max(item(data), 1e-5), 0.0, 1.0);
    let cell = bucket(data, 1, ref_at(data + 9), local, progress);
    let count = ref_at(cell);
    let palette = data + ref_at(data + 8);
    let lift_scale = item(data + 11);
    let mask = particle_mask(data, ref_at(data + 10));
    var color = vec4f(0.0);
    for (var i = 0; i < count; i += 1) {
        let k = data + 12 + dot_index(cell, i) * 12;
        let age = time - item(k + 5);
        let life = item(k + 6);
        if age < 0.0 || age >= life {
            continue;
        }
        let u = age / life;
        let drag = item(k + 4);
        let disp = (1.0 - exp(-drag * age)) / drag;
        let origin = pair_at(k);
        let phase = item(k + 8);
        let amp = item(k + 9) * pow(u, 0.85);
        let curl = vec2f(
            sin(origin.y * 0.025 + age * 2.8 + phase),
            0.65 * cos(origin.x * 0.018 + age * 2.3 + phase),
        ) * amp;
        let pos = origin + pair_at(k + 2) * disp + curl - vec2f(0.0, lift_scale * pow(age, 1.25));
        let radius = item(k + 7) * (1.05 - 0.45 * u);
        let cov = coverage(local - pos, radius, mask, 0.55);
        if cov <= 0.0 {
            continue;
        }
        let fade = smoothstep(0.0, 0.12, age) * (1.0 - smoothstep(0.35, 1.0, u));
        let base = color_at(palette + ref_at(k + 10));
        let alpha = cov * fade * item(k + 11) * base.a;
        color = vec4f(base.rgb * alpha, alpha) + color * (1.0 - alpha);
    }
    return color;
}

fn peel(data: i32, local: vec2f, time: f32) -> f32 {
    let delay = item(data);
    let feather = max(item(data + 1), 1e-4);
    let coord = select(local.x, local.y, ref_at(data + 4) != 0)
        + item(data + 2) * (local.y - item(data + 3));
    let count = ref_at(data + 5);
    var crossing = 1e9;
    for (var i = 0; i < count; i += 1) {
        let k = data + 6 + i * 4;
        let timing = pair_at(k);
        let edge = pair_at(k + 2);
        if edge.x == edge.y {
            crossing = timing.x;
            break;
        }
        let p = (coord - edge.x) / (edge.y - edge.x);
        if p >= 0.0 && p <= 1.0 {
            crossing = timing.x + (timing.y - timing.x) * p;
            break;
        }
        if i == 0 && p < 0.0 {
            crossing = timing.x;
            break;
        }
        if i + 1 == count && p > 1.0 {
            crossing = timing.y;
        }
    }
    let cell = floor(local * 0.5);
    let noise = fract(sin(dot(cell, vec2f(127.1, 311.7))) * 43758.5453);
    let age = time - crossing - delay;
    return 1.0 - smoothstep(noise * feather * 0.4, feather, age);
}

// Keep each function reachable for Naga's fragment backend. The host supplies the entry point.
@fragment fn kara_compile_fragment() -> @location(0) vec4f {
    return vec4f(wave(0, vec2f(0.0), 0.0)) + swarm(0, vec2f(0.0), 0.0)
        + ambient(0, vec2f(0.0), 0.0) + vignette(0, vec2f(0.0), 0.0) + wake(0, vec2f(0.0), 0.0)
        + dissolve(0, vec2f(0.0), 0.0) + vec4f(peel(0, vec2f(0.0), 0.0));
}
