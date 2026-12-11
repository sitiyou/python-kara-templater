// Premultiplied source-over inside one moving glyph.
vec4 lyricOver(vec4 under,vec4 color,float mask) {
    float a=color.a*clamp(mask,0.,1.);
    return vec4(color.rgb*a,a)+under*(1.-a);
}
vec4 lyricColor(int style,int offset,int ramp,vec2 pos) {
    vec4 color=vec4(rgbAt(style+offset),item(style+offset+3));
    if(ramp>=0) {
        int r=refAt(style+ramp);
        if(r>0) {
            float opacity=color.a;
            color=rampColor(style+r,dot(pairAt(style+29),pos)+item(style+31));
            color.a*=opacity;
        }
    }
    return color;
}
float lyricDistance2(vec2 a,vec2 edge,float norm) {
    vec2 delta=a+edge*clamp(-dot(a,edge)/norm,0.,1.);
    return dot(delta,delta);
}
float lyricCross(vec2 a,vec2 b) {
    if((a.y>0.)==(b.y>0.)) return 0.;
    return (a.x*b.y-b.x*a.y)/(b.y-a.y)>0. ? sign(b.y-a.y) : 0.;
}
float lyricMask(float distance,float radius,float blur) {
    float feather=max(.5,1.5*blur);
    return 1.-smoothstep(radius-feather,radius+feather,distance);
}
