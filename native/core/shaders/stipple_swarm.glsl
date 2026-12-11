float dur=max(item(data),1e-5);
float pRaw=clamp(time/dur,0.,1.);
float endFade=smoothstep(0.,0.03,pRaw)*(1.-smoothstep(0.97,1.,pRaw));
vec2 domOrigin=pairAt(data+1);
vec2 domInv=pairAt(data+3);
float amp=item(data+5);
vec4 accent=vec4(rgbAt(data+6),item(data+9));
int bucket=stippleBucket(data,10,refAt(data+18),local,pRaw);
int count=refAt(bucket);
int palette=data+refAt(data+17);
StippleMask mask=stippleMask(data,refAt(data+19));
vec4 col=vec4(0.);
int base=data+20;
for(int i=0;i<count;i++) {
    int dotIndex=stippleDot(bucket,i);
    int k=base+dotIndex*11;
    float delay=item(k+6);
    float dt=pRaw-delay;
    if(dt<=-0.08 || dt>=0.70) continue;
    float u=clamp(dt/0.62,0.,1.);
    float s=clamp(u*u*u*(u*(u*6.-15.)+10.),0.,1.);
    float inFlight=max(0.,sin(s*3.14159265));
    vec2 pos=mix(pairAt(k),pairAt(k+2),s);
    vec2 drift=pairAt(k+4);
    float r=item(k+7)*(0.92+0.30*inFlight);
    if(any(greaterThan(abs(local-pos),inFlight*(vec2(30.,52.)*amp+abs(drift))+r+1.))) continue;
    float envCurl=pow(inFlight,1.15);
    float envDrift=pow(inFlight,1.2);
    vec2 n=(pos-domOrigin)*domInv;
    float waveY=(sin(n.x*5.2+0.9)*34.+cos(n.x*2.6-n.y*3.1)*18.)*amp;
    float waveX=(cos(n.y*4.8+n.x*2.2)*20.+sin(n.x*3.8)*10.)*amp;
    pos+=vec2(waveX,waveY)*envCurl+drift*envDrift;
    float cov=stippleCoverage(local-pos,r,mask,0.6);
    if(cov<=0.) continue;
    float aTake=smoothstep(-0.08,0.06,dt);
    float aSettle=1.-smoothstep(0.56,0.70,dt);
    int sc=palette+refAt(k+9);
    int dc=palette+refAt(k+10);
    vec4 srcC=vec4(rgbAt(sc),item(sc+3));
    vec4 dstC=vec4(rgbAt(dc),item(dc+3));
    vec4 baseC=mixInk(srcC,dstC,s);
    float tone=item(k+8);
    vec3 flightRgb=baseC.rgb;
    if(tone>1.5) {
        if(accent.a>=0.) {
            flightRgb=mix(baseC.rgb,accent.rgb,accent.a);
        } else {
            float lum=dot(baseC.rgb,vec3(0.299,0.587,0.114));
            flightRgb=mix(baseC.rgb,vec3(min(1.,lum+0.18),min(1.,lum+0.12),min(1.,lum+0.06)),0.55);
        }
    } else if(tone>0.5) {
        float lum=dot(baseC.rgb,vec3(0.299,0.587,0.114));
        flightRgb=mix(baseC.rgb,vec3(lum*0.84,lum*0.81,lum*0.78),0.65);
    }
    vec3 dotRgb=mix(baseC.rgb,flightRgb,clamp(inFlight*1.4,0.,1.));
    float a=cov*aTake*aSettle*endFade*baseC.a*0.96;
    col=vec4(dotRgb*a,a)+col*(1.-a);
}
coverage=col.a;
ink=col.rgb/max(col.a,1e-8);
