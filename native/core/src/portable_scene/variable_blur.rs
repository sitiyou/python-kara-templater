//! Coverage pyramid for spatially varying focus. Only the two levels bracketing
//! the requested radius are sampled, before gradients and materials are applied.
use super::{Error, Plane, SceneAtlas, ATLAS_WIDTH};
use crate::masks::{Blur, Size};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Axis {
    Vertical,
    Horizontal,
    Radial,
    Uniform,
    Angle,
    Path,
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub(super) struct VariableBlur {
    pub max_blur: f32,
    axis: Axis,
    feather: f32,
    center: [f32; 2],
    keyframes: Vec<[f32; 2]>,
    #[serde(default)]
    angle: f32,
    #[serde(default)]
    path: Vec<[f32; 2]>,
}

pub(super) const CASE: &str = "coverage=karaVariableBlur(data,local,time);";
pub(super) const FUNCTIONS: &str = r#"
float karaFocusSample(int level, vec2 delta) {
    vec2 size=pairAt(level+2);
    vec2 coord=delta*item(level+4)+item(level+5);
    if(any(lessThan(coord,vec2(0.))) || any(greaterThanEqual(coord,size))) return 0.;
    vec2 texel=pairAt(level)+clamp(coord,vec2(0.5),size-0.5);
    return textureLod(KARAMASK,texel/vec2(textureSize(KARAMASK,0)),0.).r;
}
float karaVariableBlur(int base,vec2 local,float t) {
    // Header, five (uv, size, inverse step, padding) records, then timed pairs.
    int keys=base+37;
    int k=preceding(keys,t);
    float front=item(k+1);
    if(k+2<keys+1+2*refAt(keys) && t>item(k))
        front=mix(front,item(k+3),(t-item(k))/(item(k+2)-item(k)));
    int axis=refAt(base);
    vec2 p=local-pairAt(base+1);
    float d=axis==0 ? p.y : axis==1 ? p.x : length(p);
    int extra=keys+1+2*refAt(keys);
    if(axis==4) d=dot(p,pairAt(extra));
    if(axis==5) {
        d=1e30;
        int count=refAt(extra);
        vec2 a=pairAt(extra+1);
        for(int i=1;i<count;i++) {
            vec2 b=pairAt(extra+1+2*i), v=b-a;
            d=min(d,length(p-a-v*clamp(dot(p-a,v)/dot(v,v),0.,1.)));
            a=b;
        }
    }
    float amount=axis==3 ? clamp(front/item(base+4),0.,1.)
                         : smoothstep(-0.5,0.5,(d-front)/item(base+3));
    vec2 delta=local-pairAt(base+5);
    float r=8.*amount;
    int lo=r<1. ? 0 : r<2. ? 1 : r<4. ? 2 : 3;
    float f=lo==0 ? r : lo==1 ? r-1. : lo==2 ? r*0.5-1. : r*0.25-1.;
    int level=base+7+6*lo;
    if(f>=1.) return karaFocusSample(level+6,delta);
    float a=karaFocusSample(level,delta);
    if(f<=0.) return a;
    return mix(a,karaFocusSample(level+6,delta),f);
}
"#;

type Levels = [[f32; 6]; 5];
#[derive(Default)]
pub(super) struct Cache(HashMap<(usize, u32, u32, u32), Levels>);

impl VariableBlur {
    pub fn validate(&self) -> super::Result<()> {
        if !(self.max_blur > 0. && self.max_blur.is_finite())
            || self.feather == 0.
            || !self.feather.is_finite()
            || !self.center.iter().all(|n| n.is_finite())
            || !self.angle.is_finite()
            || (self.angle != 0. && !matches!(self.axis, Axis::Angle))
            || (matches!(self.axis, Axis::Path) && self.path.len() < 2)
            || (!matches!(self.axis, Axis::Path) && !self.path.is_empty())
            || self.path.windows(2).any(|w| w[0] == w[1])
            || self.path.iter().flatten().any(|v| !v.is_finite())
            || self.keyframes.is_empty()
            || self.keyframes.iter().any(|&[t, v]| {
                t < 0.
                    || !t.is_finite()
                    || !v.is_finite()
                    || (matches!(self.axis, Axis::Uniform) && !(0. ..=self.max_blur).contains(&v))
            })
            || self.keyframes.windows(2).any(|w| w[0][0] >= w[1][0])
        {
            return Err("invalid variable blur radius, feather or keyframes");
        }
        Ok(())
    }

    pub fn prepare(
        &self,
        p: &Plane,
        pixels: &[u8],
        atlas: &mut SceneAtlas,
        order: usize,
    ) -> Result<(Plane, Vec<f32>), Error> {
        let key = (p.offset, p.width, p.height, self.max_blur.to_bits());
        let levels = if let Some(levels) = atlas.blur.0.get(&key) {
            *levels
        } else {
            let uv = p.uv(pixels, atlas, order)?;
            let mut levels = [[0.; 6]; 5];
            levels[0] = [
                uv[0] as f32,
                uv[1] as f32,
                p.width as f32,
                p.height as f32,
                1.,
                0.,
            ];
            let source = &pixels[p.offset..p.offset + p.length];
            for (level, divisor) in levels[1..].iter_mut().zip([8., 4., 2., 1.]) {
                let sigma = self.max_blur / divisor * 2. / 256f32.ln().sqrt();
                // Reduce broad levels before filtering. Subtract the variance
                // contributed by box reduction and bilinear reconstruction.
                let step = (sigma.floor() as usize).clamp(1, 64);
                let variance = if step == 1 { 0. } else { 0.25 };
                let reduced = ((sigma / step as f32).powi(2) - variance).sqrt();
                if reduced > ATLAS_WIDTH as f32 / 6. {
                    return Err("variable blur radius exceeds atlas dimensions".into());
                }
                let pad = (3. * reduced).ceil() as usize + 1;
                let w = p.width as usize;
                let h = p.height as usize;
                let size = Size {
                    w: w.div_ceil(step) + 2 * pad,
                    h: h.div_ceil(step) + 2 * pad,
                };
                if size.w > ATLAS_WIDTH || size.h > crate::atlas::HEIGHT {
                    return Err(Error::Message(format!(
                        "variable blur level exceeds atlas dimensions at draw #{order}"
                    )));
                }
                let mut input = vec![0; size.w * size.h];
                for (y, rows) in source.chunks(w * step).enumerate() {
                    for x in 0..w.div_ceil(step) {
                        let total: usize = rows
                            .chunks_exact(w)
                            .flat_map(|row| &row[x * step..((x + 1) * step).min(w)])
                            .map(|v| usize::from(*v))
                            .sum();
                        input[(y + pad) * size.w + x + pad] =
                            ((total + step * step / 2) / (step * step)) as u8;
                    }
                }
                let data = Blur::new(reduced).apply(&input, size);
                let offset = atlas
                    .texture
                    .add(size.w, size.h, &data)
                    .map_err(|e| Error::Message(format!("{e} at draw #{order}, variable blur")))?;
                *level = [
                    (offset % ATLAS_WIDTH) as f32,
                    (offset / ATLAS_WIDTH) as f32,
                    size.w as f32,
                    size.h as f32,
                    1. / step as f32,
                    pad as f32,
                ];
            }
            atlas.blur.0.insert(key, levels);
            levels
        };
        let mut params = vec![
            self.axis as u8 as f32,
            self.center[0],
            self.center[1],
            self.feather,
            self.max_blur,
            p.x as f32,
            p.y as f32,
        ];
        params.extend(levels.into_iter().flatten());
        params.push(self.keyframes.len() as f32);
        params.extend(self.keyframes.iter().flatten());
        match self.axis {
            Axis::Angle => {
                let (sin, cos) = self.angle.to_radians().sin_cos();
                params.extend([cos, sin]);
            }
            Axis::Path => {
                params.push(self.path.len() as f32);
                params.extend(self.path.iter().flatten());
            }
            _ => {}
        }
        let pad = (4. * self.max_blur).ceil() as u32;
        Ok((
            Plane {
                x: p.x - f64::from(pad),
                y: p.y - f64::from(pad),
                width: p.width + 2 * pad,
                height: p.height + 2 * pad,
                solid: true,
                length: 0,
                ..*p
            },
            params,
        ))
    }
}
