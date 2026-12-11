float env=stippleEnvelope(time,item(data),item(data+1),item(data+2));
vec4 color=vec4(rgbAt(data+3),item(data+6));
int bucket=stippleBucket(data,7,refAt(data+14),local,0.);
StippleMask mask=stippleMask(data,refAt(data+15));
vec4 col=vec4(0.);
for(int i=0;i<refAt(bucket);i++) {
    int k=data+16+stippleDot(bucket,i)*6;
    float phase=item(k+3);
    vec2 pos=pairAt(k)+sin(time*vec2(0.85,1.445)+vec2(phase,phase+1.57079633))*pairAt(k+4);
    float a=stippleCoverage(local-pos,item(k+2),mask,0.55)*env*color.a;
    col=vec4(color.rgb*a,a)+col*(1.-a);
}
coverage=col.a;
ink=col.rgb/max(col.a,1e-8);
