// Keep the scene math shared with the Hook. Split combined GLSL samplers
// into WebGPU bindings and pack scalar overrides directly after PTS.
export function fragmentSource(body, uniforms) {
  return `#version 450
layout(location=0) in vec2 uv;
layout(location=0) out vec4 pixel;
layout(set=0,binding=0) uniform texture2D maskTex;
layout(set=0,binding=1) uniform texture2D dataTex;
layout(set=0,binding=2) uniform sampler maskSampler;
layout(set=0,binding=3) uniform Params {
  float PTS;
  ${uniforms.map(name => "float " + name + ";").join("\n")}
};
#define KARAMASK sampler2D(maskTex,maskSampler)
#define KARADATA sampler2D(dataTex,maskSampler)
#define HOOKED_pos uv
#define HOOKED_tex(p) vec4(0.0)
#define frame 1
${body}
void main() { pixel = hook(); }
`;
}
