//! Coverage pyramid for spatially varying focus. Only the two levels bracketing
//! the requested radius are sampled, before gradients and materials are applied.
use super::{Error, Plane, SceneAtlas};
use crate::atlas::MAX_SIZE;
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
    return coverageTexel(pairAt(level),coord,size);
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

// The first two words of each six-word level in the shader parameter block.
pub(super) const MASK_OFFSETS: [u32; 5] = [7, 13, 19, 25, 31];
type Level = [f32; 6];
#[derive(Default)]
pub(super) struct Cache(HashMap<(usize, u32, u32, u32), Level>);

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

    fn level_range(&self, radii: &[f32; 5]) -> (usize, usize) {
        // Uniform keys interpolate radii linearly. Spatial keys move a focus
        // boundary, so both sharp and fully blurred pixels can occur at once.
        if !matches!(self.axis, Axis::Uniform) || !radii[1].is_normal() {
            return (0, 4);
        }
        let mut min = self.max_blur;
        let mut max = 0f32;
        for &[_, radius] in &self.keyframes {
            min = min.min(radius);
            max = max.max(radius);
        }
        let first = radii.partition_point(|&r| r <= min) - 1;
        let last = radii.partition_point(|&r| r < max);
        (first, last)
    }

    pub fn prepare(
        &self,
        p: &Plane,
        pixels: &[u8],
        atlas: &mut SceneAtlas,
        order: usize,
    ) -> Result<(Plane, Vec<f32>), Error> {
        let source = pixels
            .get(p.offset..)
            .and_then(|tail| tail.get(..p.length))
            .filter(|data| {
                !data.is_empty()
                    && (p.width as usize).checked_mul(p.height as usize) == Some(data.len())
            })
            .ok_or("invalid variable blur coverage mask")?;
        let max = self.max_blur;
        let radii = [0., max / 8., max / 4., max / 2., max];
        let (first, last) = self.level_range(&radii);
        let mut levels = [[0.; 6]; 5];
        for i in first..=last {
            levels[i] = if i == 0 {
                let uv = p.uv(pixels, atlas, order)?;
                [
                    uv[0] as f32,
                    uv[1] as f32,
                    p.width as f32,
                    p.height as f32,
                    1.,
                    0.,
                ]
            } else {
                // Different pyramids can share a level with the same physical radius.
                let key = (p.offset, p.width, p.height, radii[i].to_bits());
                match atlas.blur.0.entry(key) {
                    std::collections::hash_map::Entry::Occupied(entry) => *entry.get(),
                    std::collections::hash_map::Entry::Vacant(entry) => {
                        *entry.insert(blur_level(p, source, radii[i], &mut atlas.texture, order)?)
                    }
                }
            };
        }
        let mut params = vec![
            self.axis as u8 as f32,
            self.center[0],
            self.center[1],
            self.feather,
            self.max_blur,
            p.x as f32,
            p.y as f32,
        ];
        // Preserve the five shader slots. At an exact boundary floating-point
        // interpolation can stray into the adjacent slot by a fraction of an ulp.
        for i in 0..levels.len() {
            params.extend(levels[i.clamp(first, last)]);
        }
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
        if pad > (u32::MAX - p.width.max(p.height)) / 2 {
            return Err("variable blur bounds exceed coverage dimensions".into());
        }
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

// Keep reduction, kernel and reconstruction identical for every use of a radius.
fn blur_level(
    p: &Plane,
    source: &[u8],
    radius: f32,
    atlas: &mut crate::atlas::Atlas,
    order: usize,
) -> Result<Level, Error> {
    let sigma = radius * 2. / 256f32.ln().sqrt();
    // Reduce broad levels before filtering. Subtract the variance
    // contributed by box reduction and bilinear reconstruction.
    let step = (sigma.floor() as usize).clamp(1, 64);
    let variance = if step == 1 { 0. } else { 0.25 };
    let reduced = ((sigma / step as f32).powi(2) - variance).sqrt();
    if reduced > MAX_SIZE as f32 / 6. {
        return Err("variable blur radius exceeds atlas dimensions".into());
    }
    let pad = (3. * reduced).ceil() as usize + 1;
    let w = p.width as usize;
    let h = p.height as usize;
    let size = Size {
        w: w.div_ceil(step) + 2 * pad,
        h: h.div_ceil(step) + 2 * pad,
    };
    if size.w > MAX_SIZE || size.h > MAX_SIZE {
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
            input[(y + pad) * size.w + x + pad] = ((total + step * step / 2) / (step * step)) as u8;
        }
    }
    let data = Blur::new(reduced).apply(&input, size);
    let offset = atlas
        .add(size.w, size.h, &data)
        .map_err(|e| Error::Message(format!("{e} at draw #{order}, variable blur")))?;
    Ok([
        offset[0] as f32,
        offset[1] as f32,
        size.w as f32,
        size.h as f32,
        1. / step as f32,
        pad as f32,
    ])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_reachable_levels_are_packed_and_equal_radii_share_masks() {
        let mut atlas = SceneAtlas::default();
        let plane: Plane =
            serde_json::from_str(r#"{"x":0,"y":0,"width":8,"height":8,"length":64}"#).unwrap();
        let mut blur: VariableBlur = serde_json::from_str(
            r#"{"axis":"uniform","maxBlur":8,"keyframes":[[0,4]],"center":[0,0],"feather":1}"#,
        )
        .unwrap();
        let mut pack = |blur: &VariableBlur| {
            let (_, params) = blur.prepare(&plane, &[255; 64], &mut atlas, 0).unwrap();
            let mut levels = params[7..37].chunks_exact(6).collect::<Vec<_>>();
            levels.dedup();
            (levels.len(), atlas.blur.0.len(), atlas.locations.len())
        };
        assert_eq!(pack(&blur), (1, 1, 0));
        blur.max_blur = 4.;
        assert_eq!(pack(&blur), (1, 1, 0));
        blur.max_blur = 8.;
        blur.keyframes = vec![[0., 7.]];
        assert_eq!(pack(&blur), (2, 2, 0));
        blur.keyframes = vec![[0., 4.], [1., 1.5], [2., 4.]];
        assert_eq!(pack(&blur), (3, 4, 0));
        blur.keyframes = vec![[0., 0.]];
        assert_eq!(pack(&blur), (1, 4, 1));
        blur.axis = Axis::Vertical;
        assert_eq!(pack(&blur), (5, 4, 1));
    }
}
