float progress=clamp(time/item(data),0.,1.);
float stageTime=time+item(data+1);
float env=stippleEnvelope(stageTime,item(data+2),item(data+3),item(data+4));
float beat=sin(stageTime*item(data+5));
float breath=0.5*item(data+6)*beat;
float sway=item(data+7);
vec2 srcCenter=pairAt(data+8), dstCenter=pairAt(data+10);
float flow=item(data+12);
int bucket=stippleBucket(data,13,refAt(data+20),local,progress);
StippleMask mask=stippleMask(data,refAt(data+21));
int palette=data+refAt(data+22);
bool morph=refAt(data+23)!=0;
vec4 col=vec4(0.);
for(int i=0;i<refAt(bucket);i++) {
    int k=data+24+stippleDot(bucket,i)*(morph ? 12 : 6);
    float s=0., lift=0.;
    vec2 pos=pairAt(k);
    int firstColor=palette+refAt(k+4), lastColor=firstColor;
    float r=item(k+2), phase=item(k+3), opacity=item(k+5);
    if(morph) {
        float u=clamp(progress*1.24-item(k+6),0.,1.);
        s=clamp(u*u*u*(u*(u*6.-15.)+10.),0.,1.);
        lift=max(0.,sin(s*3.14159265));
        pos=mix(pos,pairAt(k+2),s);
        r=item(k+7);
        phase=item(k+8);
        firstColor=palette+refAt(k+9);
        lastColor=palette+refAt(k+10);
        opacity=item(k+11);
        vec2 drift=pairAt(k+4);
        vec2 curl=vec2(48.,42.)*flow;
        vec2 pad=abs(pos-mix(srcCenter,dstCenter,s))*abs(breath)+sway+r*1.04+1.;
        if(any(greaterThan(abs(local-pos),lift*(curl+abs(drift))+pad))) continue;
        vec2 wave=sin(pos.yx*0.023+vec2(phase,phase*0.71));
        pos+=(wave*curl+drift)*lift;
    }
    vec2 center=mix(srcCenter,dstCenter,s);
    vec2 wobble=vec2(sin(stageTime*2.6+phase),cos(stageTime*2.2+phase*1.3))*sway;
    // Apply breathing to the uncurled trajectory so its extent stays bounded at every phase.
    pos+=(mix(pairAt(k),morph ? pairAt(k+2) : pairAt(k),s)-center)*breath+wobble;
    r*=(1.+0.04*beat)*(1.-0.16*lift);
    float cov=stippleCoverage(local-pos,r,mask,0.55);
    if(cov<=0.) continue;
    vec4 color=mixInk(vec4(rgbAt(firstColor),item(firstColor+3)),vec4(rgbAt(lastColor),item(lastColor+3)),s);
    float a=cov*opacity*env*(1.-0.18*lift)*color.a;
    col=vec4(color.rgb*a,a)+col*(1.-a);
}
coverage=col.a;
ink=col.rgb/max(col.a,1e-8);
