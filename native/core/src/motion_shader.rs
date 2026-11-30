//! Generate playback programs for built-in animations. Parameter offsets are
//! scalar indices in the shared KARADATA texture.
use std::{slice, str};

fn transition(body: &str) -> String {
    [
        r#"
        vec2 pivot=pairAt(data), offset=vec2(0.);
        bool entering=item(data+2)>0.;
        float q=smoothstep(0.,1.,p), opacity=entering ? min(1.,4.*p) : 1.-q;
        mat2 before=basisOf(scale,skew,angle);
    "#,
        body,
        r#"pos+=(before-basisOf(scale,skew,angle))*pivot+offset;"#,
    ]
    .concat()
}

fn tween(channels: u32) -> Option<String> {
    if channels > 255 {
        return None;
    }
    let mut offset = 0;
    let mut code = Vec::new();
    for (bit, variable) in [
        "pos", "scale", "skew", "angle", "alpha", "pen", "fill", "outline",
    ]
    .iter()
    .enumerate()
    {
        if channels & (1 << bit) == 0 {
            continue;
        }
        let expr = match bit {
            0..=2 => format!("mix({variable},pairAt(data+{offset}),q)"),
            6..=7 => format!("roundEven(mix({variable}*255.,rgbAt(data+{offset}),q))/255."),
            _ => format!("mix({variable},item(data+{offset}),q)"),
        };
        code.push(format!("{variable}={expr};"));
        offset += match bit {
            0..=2 => 2,
            6..=7 => 3,
            _ => 1,
        };
    }
    Some(code.join("\n"))
}

pub(super) fn program(kind: &str, options: u32) -> Option<String> {
    if let Some(source) = crate::particles::shader(kind) {
        return (options == 0).then(|| source.to_owned());
    }
    let source = match kind {
        "Tween" => return tween(options),
        "SamplePose" if options == 0 => "",
        "Transform" if options < 4 => {
            return Some(
                [
                    r#"vec2 pivot=pairAt(data), factor=pairAt(data+4);"#,
                    if options & 2 != 0 {
                        r#"
                    float t=p*item(data+9), note=item(data+8);
                    float d=t<=note ? 1.-t/note : min(1.,(t-note)/0.30);
                    factor *= 1.+0.10*(1.-pow(clamp(d,0.,1.),item(data+10)));
                "#
                    } else {
                        ""
                    },
                    if options & 1 != 0 {
                        r#"
                    mat2 before=basisOf(scale,skew,angle);
                    scale*=factor;
                    angle+=item(data+6);
                    pos+=(before-basisOf(scale,skew,angle))*pivot+pairAt(data+2);
                    alpha*=item(data+7);
                "#
                    } else {
                        r#"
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
                "#
                    },
                ]
                .concat(),
            )
        }
        _ if options != 0 => return None,
        "AffineTween" => {
            r#"
            float peak=item(data+7);
            float w=peak>0. ? curveWeight(rate,clamp(min(p/peak,(1.-p)/(1.-peak)),0.,1.)) : q;
            mat2 start=basisOf(scale,skew,angle), end=matrixAt(data);
            mat2 basis=mat2(mix(start[0],end[0],w),mix(start[1],end[1],w));
            decomposeBasis(basis,scale,skew,angle);
            pos=mix(pos,pairAt(data+4),w);
            alpha=mix(alpha,item(data+6),item(data+8)>0. ? clamp(4.*p,0.,1.) : w);
        "#
        }
        "Jump" => r#"pos.y -= item(data)*sin(item(data+1)*p)*float(p>0. && p<1.);"#,
        "FadeIn" => r#"alpha *= q;"#,
        "FadeOut" => r#"alpha *= 1.-q;"#,
        "Slide" => {
            r#"
                bool entering=item(data+2)>0.;
                pos += pairAt(data)*(entering ? 1.-q : q);
                alpha *= !entering ? 1.-q : item(data+3)>0. ? min(1.,4.*p) : q;
            "#
        }
        "ScalePulse" => {
            r#"
                float peak=item(data+3);
                float phase=min(p/peak,(1.-p)/(1.-peak));
                mat2 before=basisOf(scale,skew,angle);
                scale *= 1.+(item(data+2)-1.)*curveWeight(rate,phase);
                pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
            "#
        }
        "DriftOut" => {
            r#"
                mat2 before=basisOf(scale,skew,angle);
                scale *= mix(1.,item(data+4),q);
                pos += (before-basisOf(scale,skew,angle))*pairAt(data);
                pos += pairAt(data+2)*(item(data+5)>0. ? p : q);
                alpha *= 1.-q;
            "#
        }
        "CurveIn" => {
            r#"
                mat2 before=basisOf(scale,skew,angle);
                float k=1.-q;
                scale*=mix(item(data+6),1.,q);
                angle+=item(data+7)*k;
                pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
                pos+=pairAt(data+2)*k*k+pairAt(data+4)*2.*q*k;
                alpha*=q;
            "#
        }
        "Translation" => r#"pos+=pairAt(data+2); alpha*=item(data+7);"#,
        "char_drip" => {
            r#"
    bool entering=item(data+2)>0.;
    float v=entering?p:1.-p;
    mat2 before=basisOf(scale,skew,angle);
    skew.y += v>0. ? (entering?1.:-1.)*tan(min(radians(89.),(1.-v)*1.57079633)) : 0.;
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    alpha*=float(v>0.);
"#
        }
        "glow" => {
            r#"
    bool enter=item(data+2)>0.;
    float q=smoothstep(0.,1.,p);
    mat2 before=basisOf(scale,skew,angle);
    scale.x*=1.+0.6*(enter?1.-q:q);
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    alpha*=enter?min(1.,3.*p):1.-q;
"#
        }
        "glow_echo" => {
            r#"
    bool enter=item(data+2)>0.;
    float q=smoothstep(0.,1.,p), sx=1.+0.6*(enter?1.-q:q);
    mat2 before=basisOf(scale,skew,angle);
    scale.x*=sx;
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    pos.x+=item(data+3)*(enter?1.-0.25*q:1.+0.9*q)*sx;
    alpha*=enter?(1.-q)*sqrt(max(0.,1.-q)):sin(3.14159265*q);
"#
        }
        "tilt_pop" => {
            r#"
    vec2 center=pairAt(data), pivot=pairAt(data+2);
    mat2 before=basisOf(scale,skew,angle);
    scale *= p<0.8 ? 1.3*p/0.8 : 1.+0.3*(1.-p)/0.2;
    mat2 scaled=basisOf(scale,skew,angle);
    pos += (before-scaled)*pivot;
    angle += -19.*(1.-p)*(1.-p)+4.*sin(3.14159265*p);
    pos += (scaled-basisOf(scale,skew,angle))*center;
    alpha *= min(1.,p/0.8);
"#
        }
        "spin_flip" => {
            r#"
    vec2 pivot=pairAt(data);
    mat2 before=basisOf(scale,skew,angle);
    bool entering=item(data+2)>0.;
    float v=entering ? p : 1.-p;
    scale *= v;
    if(v>0.) skew.y += (entering ? -1. : 1.)*tan(min(radians(89.),(1.-v)*1.57079633));
    pos += (before-basisOf(scale,skew,angle))*pivot;
    alpha *= v;
"#
        }
        "stroke_flash" if options == 0 => {
            r#"
            float level=max(0.,1.-p*item(data+1)/0.24);
            alpha=0.85*level; pen=item(data)*(0.5+0.3*level);
        "#
        }
        "stretch_halo" => {
            return Some(
                program("stretch", 0)?
                    + r#"
                pen=item(data+3)*(entering?1.2-0.5*q:0.7+0.8*q);
                alpha*=entering?pow(1.-q,1.5):0.9*sin(3.14159265*q);
            "#,
            )
        }
        "stretch" => {
            r#"
        bool entering=item(data+2)>0.;
        float q=smoothstep(0.,1.,p);
        mat2 before=basisOf(scale,skew,angle);
        scale.x*=1.+2.2*(entering?1.-q:q);
        pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
        alpha*=entering?min(1.,4.*p):1.-q;
    "#
        }
        "scatter_out" => {
            return Some(transition(
                r#"
            offset=pairAt(data+3)*(1.-(1.-p)*(1.-p));
            angle+=item(data+5)*p; scale*=1.-0.4*p; alpha*=(1.-p)*(1.-p);
        "#,
            ))
        }
        "converge_out" => {
            return Some(transition(
                r#"offset.x=item(data+3)*q; scale*=1.-0.2*q; alpha*=opacity;"#,
            ))
        }
        "utopia_out" => {
            return Some(transition(
                r#"
            float h=p<=0.5 ? sin(3.14159265*p) : 1.+sin(3.14159265*(p-0.5));
            offset=vec2(-h,sin(1.57079633*p))*item(data+3);
            scale*=vec2((1.-p)*cos(3.14159265*p),1.-p);
            alpha*=1.-p;
            if(item(data+4)>0.) angle-=180.*p;
            else {
                mat2 outer=basisOf(scale,skew,angle);
                pos+=(before-outer)*pivot+offset;
                vec2 center=pairAt(data+5);
                mat2 rot=basisOf(vec2(1.),vec2(0.),-180.*p);
                pos+=outer*(center-rot*center);
                mat2 m=outer*rot;
                float sx=length(m[0]);
                vec2 axis=sx>0. ? m[0]/sx : vec2(1.,0.);
                scale=vec2(sx,dot(vec2(-axis.y,axis.x),m[1]));
                skew=vec2(sx>0. ? dot(axis,m[1])/sx : 0.,0.);
                angle=degrees(atan(axis.y,axis.x));
                before=basisOf(scale,skew,angle);
                offset=vec2(0.);
            }
        "#,
            ))
        }
        "utopia_in" => {
            return Some(transition(
                r#"scale*=p<0.8 ? 1.3*p/0.8 : 1.+0.3*(1.-p)/0.2; alpha*=min(1.,p/0.8);"#,
            ))
        }
        "assemble_in" => return Some(transition(r#"alpha*=max(0.,(q-0.45)/0.55);"#)),
        "dissolve_out" => return Some(transition(r#"alpha*=1.-smoothstep(0.,0.55,p);"#)),
        "transition_fade" => return Some(transition(r#"alpha*=opacity;"#)),
        _ => return None,
    };
    Some(source.to_owned())
}

/// # Safety
/// ptr points to len UTF-8 bytes; out is writable. The caller frees the
/// resulting source with kara_free_bytes. Unknown programs return null.
#[no_mangle]
pub unsafe extern "C" fn kara_motion_shader(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    options: u32,
) -> *mut u8 {
    let result = str::from_utf8(slice::from_raw_parts(ptr, len))
        .ok()
        .and_then(|name| program(name, options));
    match result {
        Some(source) => {
            *out = source.len();
            Box::into_raw(source.into_bytes().into_boxed_slice()) as *mut u8
        }
        None => {
            *out = 0;
            std::ptr::null_mut()
        }
    }
}
