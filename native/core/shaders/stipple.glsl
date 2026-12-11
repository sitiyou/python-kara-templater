int stippleBucket(int data,int layoutOffset,int gridOffset,vec2 local,float progress) {
    ivec2 size=ivec2(refAt(data+layoutOffset+4),refAt(data+layoutOffset+5));
    ivec2 cell=clamp(ivec2(floor((local-pairAt(data+layoutOffset))*pairAt(data+layoutOffset+2))),ivec2(0),size-1);
    int bins=refAt(data+layoutOffset+6);
    int phase=min(int(clamp(progress,0.,1.)*float(bins)),bins-1);
    return data+refAt(data+gridOffset+(phase*size.y+cell.y)*size.x+cell.x);
}
int stippleDot(int bucket,int index) {
    return (refAt(bucket+1+index/2) >> (10*(index%2))) & 1023;
}
struct StippleMask {vec2 origin; vec2 invSize; float size;};
StippleMask stippleMask(int data,int offset) {
    if(offset==0) return StippleMask(vec2(0.),vec2(0.),0.);
    return StippleMask(pairAt(data+offset),1./vec2(textureSize(KARAMASK,0)),item(data+offset+2));
}
float stippleCoverage(vec2 d,float r,StippleMask mask,float softness) {
    if(any(greaterThan(abs(d),vec2(r+1.)))) return 0.;
    if(mask.size==0.) return clamp(r+softness-length(d),0.,1.);
    vec2 texel=clamp(d/r*(mask.size*0.5-1.)+mask.size*0.5,vec2(0.5),vec2(mask.size-0.5));
    return textureLod(KARAMASK,(mask.origin+texel)*mask.invSize,0.).r;
}
float stippleEnvelope(float t,float duration,float fadeIn,float fadeOut) {
    float enter=fadeIn>0. ? smoothstep(0.,fadeIn,t) : 1.;
    float leave=fadeOut>0. ? smoothstep(0.,fadeOut,duration-t) : 1.;
    return enter*leave;
}
