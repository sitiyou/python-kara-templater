// Integrate the directed area swept to the left of each edge over this pixel.
// The row index includes the whole motion envelope and half a pixel of antialiasing.
float t=clamp(time/item(data),0.,1.);
int easing=refAt(data+1);
// Manim's smooth(t, inflection=10), normalized to reach both endpoints.
const float tail=0.006692850924;
float phase=easing==7 ? clamp((1./(1.+exp(5.-10.*t))-tail)/(1.-2.*tail),0.,1.)
                      : curveWeight(easing,t);
int row=clamp(int(floor((local.y-item(data+2))*item(data+3))),0,refAt(data+4)-1);
int first=data+refAt(data+5+row), stop=data+refAt(data+6+row);
float area=0.;
for(int i=first;i<stop;i++) {
    int edge=data+refAt(i);
    vec2 a=mix(pairAt(edge),pairAt(edge+2),phase)-local;
    vec2 b=mix(pairAt(edge+4),pairAt(edge+6),phase)-local;
    float bottom=max(-0.5,min(a.y,b.y)), top=min(0.5,max(a.y,b.y));
    if(bottom>=top || max(a.x,b.x)<=-0.5) continue;
    float height=(top-bottom)*sign(b.y-a.y);
    if(min(a.x,b.x)>=0.5) { area+=height; continue; }
    vec2 x=a.x+0.5+(vec2(bottom,top)-a.y)*((b.x-a.x)/(b.y-a.y));
    float lo=min(x.x,x.y), hi=max(x.x,x.y);
    float u=clamp(lo,0.,1.), v=clamp(hi,0.,1.);
    // Integrate clamp(x,0,1) along the clipped edge, including its fully covered tail.
    float mean=(hi-lo<1e-5) ? 0.5*(u+v)
        : (0.5*(u+v)*(v-u)+max(hi-max(lo,1.),0.))/(hi-lo);
    area+=height*mean;
}
coverage=clamp(abs(area),0.,1.);
