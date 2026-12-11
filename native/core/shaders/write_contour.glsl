void writeContour(int data,vec2 local,float progress,inout float coverage,inout float alpha) {
    progress=clamp(progress,0.,1.);
    float strokeOpacity=min(1.,2.-2.*progress);
    float reach=min(1.,2.*progress)*item(data+1);
    float radius=item(data);
    data+=2;
    float nearest=(radius+1.)*(radius+1.);
    if(reach>0. && strokeOpacity>0.) {
        ivec2 cell=ivec2(floor((local-pairAt(data))/16.));
        int bucket=data+refAt(data+4+cell.y*refAt(data+2)+cell.x);
        int count=refAt(bucket);
        float opaque=max(0.,radius-0.5);
        opaque*=opaque;
        for(int j=0;j<count;j++) {
            int line=data+refAt(bucket+1+j);
            float remaining=reach-item(line+4);
            if(remaining<=0.) break;
            vec2 delta=local-pairAt(line), direction=pairAt(line+2);
            float end=min(1.,remaining/item(line+5));
            float t=clamp(dot(delta,direction)/dot(direction,direction),0.,end);
            delta-=t*direction;
            nearest=min(nearest,dot(delta,delta));
            if(nearest<=opaque) break;
        }
    }
    coverage=clamp(0.5+radius-sqrt(nearest),0.,1.);
    alpha*=strokeOpacity;
}
