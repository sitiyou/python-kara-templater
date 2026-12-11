int src=data+refAt(data),dst=data+refAt(data+1);
vec2 endpointOpacity=pairAt(data+3);
data+=refAt(data+2);
float t=clamp(time/item(data),0.,1.);
const float tail=0.006692850924;
float p=clamp((1./(1.+exp(5.-10.*t))-tail)/(1.-2.*tail),0.,1.);
vec2 shadow=mix(pairAt(src+5),pairAt(dst+5),p);
int row=clamp(int(floor((local.y-item(data+2))*item(data+3))),0,refAt(data+4)-1);
int first=data+refAt(data+5+row),stop=data+refAt(data+6+row);
vec2 winding=vec2(0.), nearest=vec2(1e16);
for(int i=first;i<stop;i++) {
    int edge=data+refAt(i);
    vec2 a=mix(pairAt(edge),pairAt(edge+2),p)-local;
    vec2 b=mix(pairAt(edge+4),pairAt(edge+6),p)-local;
    vec2 delta=b-a;
    float norm=dot(delta,delta);
    if(norm<1e-12) continue;
    nearest=min(nearest,vec2(lyricDistance2(a,delta,norm),lyricDistance2(a+shadow,delta,norm)));
    winding+=vec2(lyricCross(a,b),lyricCross(a+shadow,b+shadow));
}
vec2 dist=sqrt(nearest)*mix(vec2(1.),vec2(-1.),greaterThan(abs(winding),vec2(.5)));
vec2 origin=mix(pairAt(src+32),pairAt(dst+32),p);
vec2 extent=mix(pairAt(src+34),pairAt(dst+34),p);
vec2 uv=(local-origin)/max(extent,vec2(.001));
vec2 a=pairAt(src+32)+uv*pairAt(src+34),b=pairAt(dst+32)+uv*pairAt(dst+34);
float border=mix(item(src),item(dst),p),blur=mix(item(src+1),item(dst+1),p);
float rim=mix(item(src+2),item(dst+2),p);
vec4 col=lyricOver(vec4(0.),mixInk(lyricColor(src,19,-1,a),lyricColor(dst,19,-1,b),p),
    lyricMask(dist.x,mix(item(src+3),item(dst+3),p),mix(item(src+4),item(dst+4),p)));
col=lyricOver(col,mixInk(lyricColor(src,23,-1,a),lyricColor(dst,23,-1,b),p),lyricMask(dist.y,border+rim,blur));
col=lyricOver(col,mixInk(lyricColor(src,15,-1,a),lyricColor(dst,15,-1,b),p),lyricMask(dist.x,border+rim,0.));
if(border>0.) col=lyricOver(col,mixInk(lyricColor(src,11,28,a),lyricColor(dst,11,28,b),p),lyricMask(dist.x,border,blur));
col=lyricOver(col,mixInk(lyricColor(src,7,27,a),lyricColor(dst,7,27,b),p),lyricMask(dist.x,0.,blur));
coverage=col.a*mix(endpointOpacity.x,endpointOpacity.y,p);
ink=col.rgb/max(col.a,1e-8);
