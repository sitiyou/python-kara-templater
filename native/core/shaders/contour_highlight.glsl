vec3 nearestContourPoint(int grid,vec2 local) {
    ivec2 size=ivec2(refAt(grid+2),refAt(grid+3));
    ivec2 cell=clamp(ivec2(floor((local-pairAt(grid))/16.)),ivec2(0),size-1);
    int bucket=grid+refAt(grid+4+cell.y*size.x+cell.x);
    int count=refAt(bucket);
    float nearest=1.e30, distance=0.;
    vec2 tangent=vec2(1.,0.);
    for(int j=0;j<count;j++) {
        int line=grid+refAt(bucket+1+j);
        vec2 delta=local-pairAt(line), direction=pairAt(line+2);
        float t=clamp(dot(delta,direction)/dot(direction,direction),0.,1.);
        delta-=t*direction;
        float squared=dot(delta,delta);
        if(squared<nearest) {
            nearest=squared;
            float length=item(line+5);
            distance=item(line+4)+t*length;
            tangent=direction/length;
        }
    }
    return vec3(distance,tangent);
}

void contourHighlight(int data,vec2 local,mat2 basis,float progress,int component,inout vec3 ink,inout float alpha) {
    int lengthRef=data+refAt(data);
    float head=clamp(progress,0.,1.)*item(lengthRef);
    vec3 path=nearestContourPoint(lengthRef+1,local);
    float passed=head-path.x;
    vec4 color=vec4(ink,alpha);
    if(component==0) {
        vec4 sung=vec4(rgbAt(data+2),item(data+5));
        float axis=item(data+1);
        if(axis>=0.) {
            vec4 gradient=rampColor(data+12,axis>0. ? local.y : local.x);
            sung=vec4(gradient.rgb,gradient.a*sung.a);
        }
        color=mixInk(color,sung,smoothstep(-0.75,0.75,passed));
    }
    float strength=item(data+11);
    if(strength>0.) {
        float halfWidth=0.5*item(data+9);
        float room=halfWidth-abs(passed)*length(basis*path.yz);
        float softness=min(halfWidth,item(data+10));
        float weight=strength*smoothstep(0.,max(softness,0.000001),room);
        color.rgb=mix(color.rgb,rgbAt(data+6),weight);
    }
    ink=color.rgb;
    alpha=color.a;
}
