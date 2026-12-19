//!PARAM PTS
//!TYPE DYNAMIC float
//!MINIMUM -1
//!MAXIMUM 10000000
-1

//!HOOK MAIN
//!BIND HOOKED
//!BIND KARAMASK
//!BIND KARADATA
float item(int i) {
    // Record addresses are nonnegative scalar offsets in an RGBA texture.
    uint n=uint(i)>>2;
    return texelFetch(KARADATA,ivec2(n%TEXWIDTHu,n/TEXWIDTHu),0)[i&3];
}
int refAt(int i) { return int(item(i)); }
vec2 pairAt(int i) { return vec2(item(i),item(i+1)); }
vec3 rgbAt(int i) { return vec3(item(i),item(i+1),item(i+2)); }
// Both the scene directory and user curves are sorted pairs (time, value).
int preceding(int table, float t) {
    int lo=0, hi=refAt(table);
    while (lo+1<hi) {
        int mid=(lo+hi)/2;
        if(item(table+1+2*mid)<=t) lo=mid; else hi=mid;
    }
    return table+1+2*lo;
}
vec4 rectangleAt(int base,int track,float t) {
    if(track<0) return vec4(pairAt(base),pairAt(base+2));
    int k=preceding(track,t);
    int first=refAt(k+1);
    vec4 rect=vec4(pairAt(first),pairAt(first+2));
    if(k+2>=track+1+2*refAt(track) || t<=item(k)) return rect;
    int nextRect=refAt(k+3);
    return mix(rect,vec4(pairAt(nextRect),pairAt(nextRect+2)),(t-item(k))/(item(k+2)-item(k)));
}
float bandEdge(int first,int next,int column,float w) {
    return first==next ? item(first+column) : mix(item(first+column),item(next+column),w);
}
int bandIndex(int band,vec2 p,float t) {
    int track=refAt(band), k=preceding(track,t);
    int first=refAt(k+1), next=first, last=refAt(band+1);
    float w=0.;
    if(k+2<track+1+2*refAt(track) && t>item(k)) {
        next=refAt(k+3);
        w=(t-item(k))/(item(k+2)-item(k));
    }
    if(p.y<bandEdge(first,next,0,w) || p.y>=bandEdge(first,next,1,w) ||
       p.x<bandEdge(first,next,2,w) || p.x>=bandEdge(first,next,last+2,w)) return -1;
    int lo=0, hi=last;
    while(lo+1<hi) {
        int mid=(lo+hi)/2;
        if(p.x>=bandEdge(first,next,mid+2,w)) lo=mid; else hi=mid;
    }
    return lo;
}
bool insideRect(vec2 p,vec4 rect) {
    return all(greaterThanEqual(p,rect.xy)) && all(lessThan(p,rect.zw));
}
bool insideGroups(vec2 screen,int masks,float t) {
    if(masks<0) return true;
    int end=masks+1+refAt(masks);
    for(int i=masks+1;i<end;i++) {
        int mask=refAt(i);
        if(!insideRect(screen,rectangleAt(refAt(mask),refAt(mask+1),t))) return false;
    }
    return true;
}
float curveWeight(int curve,float p);
float weight(int motion, float time) {
    float p=clamp((time-item(motion))/item(motion+1),0.,1.);
    float peak=item(motion+2);
    if(peak>0.) p=clamp(min(p/peak,(1.-p)/(1.-peak)),0.,1.);
    return curveWeight(refAt(motion+3),p);
}
float curveWeight(int curve,float p) {
    if(curve==0) return p;
    if(curve==1) return p*p*(3.-2.*p);
    if(curve==2) return p*p*p*(p*(6.*p-15.)+10.);
    if(curve==3) return p*p;
    if(curve==4) return 1.-(1.-p)*(1.-p);
    if(curve==5) return p<0.5 ? 2.*p*p : 1.-2.*(1.-p)*(1.-p);
    if(curve==6) return sin(3.14159265*p);
    if(curve>=8) {
        int k=curve-8;
        float t=p*item(k+1), note=item(k);
        float d=t<=note ? 1.-t/note : min(1.,(t-note)/0.30);
        return 1.-pow(clamp(d,0.,1.),item(k+2));
    }
    int knots=-4-curve;
    int k=preceding(knots,p);
    if(k+2>=knots+1+2*refAt(knots)) return item(k+1);
    return mix(item(k+1),item(k+3),(p-item(k))/(item(k+2)-item(k)));
}
vec4 mixInk(vec4 before,vec4 after,float weight) {
    if(before.a==after.a) return mix(before,after,weight);
    vec2 a=vec2((1.-weight)*before.a,weight*after.a);
    float opacity=a.x+a.y;
    vec3 rgb=opacity>0. ? (before.rgb*a.x+after.rgb*a.y)/opacity : mix(before.rgb,after.rgb,weight);
    return vec4(rgb,opacity);
}
vec4 rampColor(int stops,float t) {
    int count=refAt(stops);
    bool translucent=count<0;
    int stride=translucent ? 5 : 4;
    int first=stops+1, end=first+stride*abs(count);
    vec4 before=vec4(rgbAt(first+1),translucent ? item(first+4) : 1.);
    for(int k=first+stride;k<end;k+=stride) {
        vec4 after=vec4(rgbAt(k+1),translucent ? item(k+4) : 1.);
        if(t<=item(k)) {
            float weight=clamp((t-item(k-stride))/(item(k)-item(k-stride)),0.,1.);
            return translucent ? mixInk(before,after,weight) : mix(before,after,weight);
        }
        before=after;
    }
    return before;
}
vec4 paintColor(vec4 solid,int ramp,vec2 screen,vec2 local) {
    if(HAS_GRADIENT==0) return solid;
    int stops=refAt(ramp);
    if(stops<0) return solid;
    vec2 pos=item(ramp+1)>0.?screen:local;
    float t=item(ramp+2)>0.?pos.y:pos.x;
    vec4 color=rampColor(stops,t);
    color.a*=solid.a;
    return color;
}
mat2 basisOf(vec2 scale,vec2 skew,float angle) {
    float a=radians(angle), c=cos(a), s=sin(a);
    return mat2(c,s,-s,c)*mat2(scale.x,skew.y*scale.y,skew.x*scale.x,scale.y);
}
mat2 matrixAt(int i) { return mat2(pairAt(i),pairAt(i+2)); }
#if HAS_PACKED_MASKS
float packedByte(int base,int index) {
    int value=refAt(base+index/3);
    return float((value>>((index%3)*8))&255)/255.;
}
#endif
float coverageTexel(vec2 origin,vec2 coord,vec2 size) {
    vec2 point=clamp(coord,vec2(0.5),size-0.5);
    #if HAS_PACKED_MASKS
    if(origin.y>=8192.) {
        int base=int(origin.x)+(int(origin.y)-8192)*8192;
        vec2 p=point-0.5;
        ivec2 a=ivec2(p), b=min(a+1,ivec2(size)-1);
        int top=a.y*int(size.x), bottom=b.y*int(size.x);
        vec2 f=fract(p);
        return mix(mix(packedByte(base,top+a.x),packedByte(base,top+b.x),f.x),
                   mix(packedByte(base,bottom+a.x),packedByte(base,bottom+b.x),f.x),f.y);
    }
    #endif
    return textureLod(KARAMASK,(origin+point)/vec2(textureSize(KARAMASK,0)),0.).r;
}
MOTION_FUNCTIONS
MATERIAL_FUNCTIONSvoid applyPaint(int paint,vec2 screen,vec2 local,mat2 basis,inout float coverage,float time,inout vec3 ink,inout float alpha,float pen){
    int data=refAt(paint+1),component=refAt(paint+3);
    float paintBorder=item(paint+4);
    if(pen<0.) pen=paintBorder;
    time-=item(paint+2);
    switch(refAt(paint)){PAINT_CASES}
}
void decomposeBasis(mat2 basis,out vec2 scale,out vec2 skew,out float angle) {
    float sx=length(basis[0]);
    if(sx==0.) {
        scale=vec2(0.,length(basis[1]));
        angle=scale.y==0. ? 0. : degrees(atan(-basis[1].x,basis[1].y));
        skew=vec2(0.);
        return;
    }
    vec2 axis=basis[0]/sx;
    scale=vec2(sx,dot(vec2(-axis.y,axis.x),basis[1]));
    skew=vec2(dot(axis,basis[1])/sx,0.);
    angle=degrees(atan(axis.y,axis.x));
}
void runMotion(int kind,int data,int rate,float p,inout vec2 pos,inout vec2 scale,inout vec2 skew,
               inout float angle,inout float alpha,inout float pen,inout vec3 fill,inout vec3 outline) {
    float q=curveWeight(rate,p);
    switch(kind) { MOTION_CASES }
}
void applyProgram(int b,float p,out mat2 basis,out vec2 position,out float alpha,out float pen,
                  out vec3 animatedFill,out vec3 animatedOutline,bool relativeAlpha) {
    int data=refAt(b+1);
    vec2 pos=pairAt(b+2), scale=pairAt(b+4), skew=pairAt(b+6);
    float angle=item(b+8);
    alpha=relativeAlpha ? 1. : item(b+9);
    pen=item(b+25);
    p=p*item(b+23)+item(b+24);
    #if HAS_ANIMATED_COLORS
    int colors=refAt(b+26);
    vec3 fill=vec3(0.), outline=vec3(0.);
    if(colors!=0) { fill=rgbAt(b+27); outline=rgbAt(b+30); }
    #else
    vec3 fill=vec3(0.), outline=vec3(0.);
    #endif
    runMotion(refAt(b),data,0,p,pos,scale,skew,angle,alpha,pen,fill,outline);
    #if HAS_ANIMATED_COLORS
    animatedFill=(colors & 1)!=0 ? fill : vec3(-1.);
    animatedOutline=(colors & 2)!=0 ? outline : vec3(-1.);
    #else
    animatedFill=vec3(-1.);
    animatedOutline=vec3(-1.);
    #endif
    mat2 outerBasis=matrixAt(b+11), localBasis=basisOf(scale,skew,angle);
    basis=outerBasis*localBasis*matrixAt(b+17);
    position=pairAt(b+15)+outerBasis*(pos+localBasis*pairAt(b+21));
    if(!relativeAlpha) alpha*=item(b+10);
}
bool isometry(mat2 basis) {
    return abs(dot(basis[0],basis[0])-1.)<1e-6
        && abs(dot(basis[1],basis[1])-1.)<1e-6 && abs(dot(basis[0],basis[1]))<1e-6;
}
float sampleMask(int geom,vec2 local) {
    vec2 uv=local-pairAt(geom), size=pairAt(geom+2);
    if(any(lessThan(uv,vec2(0))) || any(greaterThanEqual(uv,size))) return 0.;
    if(item(geom+4)<0.) return 1.;
    return coverageTexel(pairAt(geom+4),uv,size);
}
float gaussianEdge(float distance,float sigma) {
    float z=clamp(distance/(1.41421356*sigma),-5.,5.), z2=z*z;
    return 0.5+0.5*sign(z)*sqrt(max(0.,1.-exp(-z2*(1.27323954+0.147*z2)/(1.+0.147*z2))));
}
float blurredStroke(float distance,float pen,float sigma,bool cutout) {
    float backing=gaussianEdge(pen-distance,sigma);
    return cutout ? max(backing-gaussianEdge(-distance,sigma),0.) : backing;
}
float segmentDistanceSquared(vec2 delta,vec2 direction) {
    float t=clamp(dot(delta,direction)/max(dot(direction,direction),1e-20),0.,1.);
    vec2 residual=delta-t*direction;
    return dot(residual,residual);
}
#if HAS_COMPOSED
struct KaraPose {
    vec2 pos,scale,skew;
    float angle,alpha,pen;
    vec3 fill,outline;
};
KaraPose readPose(int data) {
    return KaraPose(pairAt(data),pairAt(data+2),pairAt(data+4),item(data+6),
                    item(data+7),item(data+8),rgbAt(data+9),rgbAt(data+12));
}
void applyComposed(int list,float time,out mat2 basis,out vec2 pos,out float alpha,out float pen,
                   out vec3 fill,out vec3 outline) {
    basis=mat2(1.);
    pos=vec2(0.);
    alpha=1.;
    pen=-1.;
    fill=vec3(-1.);
    outline=vec3(-1.);
    int count=refAt(list), colors=refAt(list+1);
    for(int i=0;i<count;i++) {
        int layer=refAt(list+2+i);
        KaraPose pose=readPose(refAt(layer));
        int calls=refAt(layer+1);
        for(int j=0;j<calls;j++) {
            int call=refAt(layer+2+j), captured=refAt(call+2), writes=refAt(call+3);
            KaraPose result=pose;
            if(captured>=0) result=readPose(captured);
            float p=time>=item(call+9) ? 1. : clamp((time-item(call+4))/item(call+5),0.,1.);
            p=p*item(call+6)+item(call+7);
            // WGSL forbids passing multiple writable references into one struct.
            vec2 rPos=result.pos, rScale=result.scale, rSkew=result.skew;
            float rAngle=result.angle, rAlpha=result.alpha, rPen=result.pen;
            vec3 rFill=result.fill, rOutline=result.outline;
            runMotion(refAt(call),refAt(call+1),refAt(call+8),p,rPos,rScale,rSkew,
                      rAngle,rAlpha,rPen,rFill,rOutline);
            if((writes&1)!=0) pose.pos=rPos;
            if((writes&2)!=0) pose.scale=rScale;
            if((writes&4)!=0) pose.skew=rSkew;
            if((writes&8)!=0) pose.angle=rAngle;
            if((writes&16)!=0) pose.alpha=rAlpha;
            if((writes&32)!=0) pose.pen=rPen;
            if((writes&64)!=0) pose.fill=rFill;
            if((writes&128)!=0) pose.outline=rOutline;
        }
        pos+=basis*pose.pos;
        basis*=basisOf(pose.scale,pose.skew,pose.angle);
        alpha*=pose.alpha;
        if(i==count-1) {
            pen=pose.pen;
            if((colors&1)!=0) fill=pose.fill;
            if((colors&2)!=0) outline=pose.outline;
        }
    }
}
#endif
float fixedCoverage(int stroke,int geom,vec2 local,mat2 basis,mat2 toLocal,int role,float faceAlpha,float width) {
    float radius=item(stroke+2), sigma=item(stroke+3), pad=radius+1.+4.*sigma;
    float pen=width<0. ? radius : clamp(width,0.,radius);
    if(pen==0.) return role==2 ? sampleMask(refAt(stroke+1),local-pairAt(stroke+5)) : 0.;
    float raster=sigma>0. ? sampleMask(geom,local) : 0.;
    if(role==2) local-=pairAt(stroke+5);
    int grid=refAt(stroke), cols=refAt(grid+2), rows=refAt(grid+3);
    vec2 center=(local-pairAt(grid))/16.;
    mat2 axes=transpose(toLocal);
    // Pull a screen-space pen back to a conservative local rectangle for the cell lookup.
    vec2 reach=pad*vec2(length(axes[0]),length(axes[1]))/16.;
    if(sigma>0.) reach=max(reach,vec2(pad/16.));
    vec2 lo=center-reach, hi=center+reach, last=vec2(cols-1,rows-1);
    if(any(lessThan(hi,vec2(0))) || any(greaterThanEqual(lo,last+1.))) return raster;
    ivec2 firstCell=ivec2(floor(clamp(lo,vec2(0),last)));
    ivec2 lastCell=ivec2(floor(clamp(hi,vec2(0),last)));
    float nearest=pad*pad, localNearest=pad*pad;
    for(int row=firstCell.y;row<=lastCell.y;row++) {
        for(int col=firstCell.x;col<=lastCell.x;col++) {
            int bucket=grid+refAt(grid+4+row*cols+col);
            int count=refAt(bucket);
            for(int i=0;i<count;i++) {
                int line=grid+refAt(bucket+1+i);
                vec2 delta=local-pairAt(line), direction=pairAt(line+2);
                nearest=min(nearest,segmentDistanceSquared(basis*delta,basis*direction));
                if(sigma>0.) localNearest=min(localNearest,segmentDistanceSquared(delta,direction));
            }
        }
    }
    float face=sampleMask(refAt(stroke+1),local), distance=sqrt(nearest);
    int backing=refAt(stroke+4)&3;
    bool cutout=backing==0 || (backing==1 && role==1 && faceAlpha<1.-0.5/255.);
    if(sigma==0.) {
        float edge=clamp(0.5+pen-distance,0.,1.);
        return cutout ? max(edge-face,0.) : max(edge,face);
    }
    // Keep the convolved silhouette and correct only for the pen's change of metric.
    // The two corrections cancel for an isometry, even on corners and thin strokes.
    float side=face>=0.5 ? -1. : 1.;
    float screenStroke=blurredStroke(side*distance,pen,sigma,cutout);
    float localStroke=blurredStroke(side*sqrt(localNearest),radius,sigma,cutout);
    return clamp(raster+screenStroke-localStroke,0.,1.);
}
vec4 karaSceneAt(vec4 bg, vec2 uv, float time) {
    if(time<item(1) || time>=item(2)) return bg;
    // Edge quads can run helper invocations outside an odd-sized viewport.
    // Never interpret data past the tile directory as a command list.
    vec2 extent=pairAt(3);
    vec2 screen=uv*extent;
    if(any(lessThan(screen,vec2(0.))) || any(greaterThanEqual(screen,extent))) return bg;
    ivec2 tile=ivec2(screen)/TILESIZE;
    int track=refAt(refAt(6)+tile.y*refAt(5)+tile.x);
    if(track<0) return bg;
    int list=refAt(preceding(track,time)+1);
    if(list<0) return bg;
    int count=refAt(list);
    #if HAS_SHARED_COMMANDS
    bool blocked=count<0;
    count=abs(count);
    int blockBase=list+1;
    #endif
    for(int j=0;j<count;j++) {
        #if HAS_SHARED_COMMANDS
        if(blocked && (j&7)==0) blockBase=refAt(list+1+(j>>3))-j;
        int cmd=refAt(blockBase+j);
        #else
        int cmd=refAt(list+1+j);
        #endif
        #if HAS_BATCHES
        int tag=refAt(cmd);
        bool single=tag>=0;
        int state=single ? cmd+3 : -4-tag;
        int mode=single ? 0 : refAt(state+7);
        #else
        const bool single=true;
        int state=cmd+3;
        const int mode=0;
        #endif
        int m=refAt(state);
        if(HAS_GROUP_CLIP==1 && !insideGroups(screen,refAt(state+5),time)) continue;
        mat2 basis=mat2(pairAt(m),pairAt(m+2));
        vec2 pos=pairAt(m+4);
        float alpha=item(state+2), pen=-1., reveal=0.;
        vec3 animatedFill=vec3(-1.), animatedOutline=vec3(-1.);
        int clip=refAt(state+1);
        int colorBand=HAS_BANDS==1 && clip==-6 ? refAt((single ? cmd : refAt(cmd+3))+2) : -1;
        bool relativeAlpha=colorBand>=0 && refAt(colorBand+2)>0;
        int motion=HAS_MOTION==1 ? refAt(state+3) : -1;
        if(motion>=0) {
            #if HAS_COMPOSED
            if(refAt(motion+3)==-3) {
                applyComposed(refAt(motion+4),time,basis,pos,alpha,pen,animatedFill,animatedOutline);
            } else
            #endif
            if(refAt(motion+3)==-1) {
                float phase=clamp((time-item(motion))/item(motion+1),0.,1.);
                applyProgram(refAt(motion+4),phase,basis,pos,alpha,pen,animatedFill,animatedOutline,relativeAlpha);
            } else {
                float w=weight(motion,time);
                int end=refAt(motion+4);
                basis=mat2(mix(basis[0],pairAt(end),w),mix(basis[1],pairAt(end+2),w));
                pos=mix(pos,pairAt(end+4),w);
                reveal=item(motion+5)>0. ? clamp(4.*(time-item(motion))/item(motion+1),0.,1.) : w;
                alpha=mix(alpha,item(end+6),reveal);
            }
        }
        bool alternate=mode!=0 && !relativeAlpha && (mode>0)!=(alpha*item(state+8)>=1.-0.5/255.);
        if((clip!=-6 && alpha<=0.) || determinant(basis)==0.) continue;
        mat2 toLocal=inverse(basis);
        vec2 local=toLocal*(screen-pos);
        #if HAS_FRAGMENT_CLIP
        int fragmentClip=refAt(state+9);
        if(fragmentClip>=0) {
            vec2 delta=local-pairAt(fragmentClip+2);
            vec2 normal=pairAt(fragmentClip);
            float projection=delta.y*normal.y+delta.x*normal.x;
            if(projection<item(fragmentClip+4) || projection>=item(fragmentClip+5)) continue;
        }
        #endif
        float edgeDistance=0.;
        bool waiting=false;
        // Roundoff in the inverse transform can put a pixel on either side of
        // an exact clip edge. Use the same tie break for wipes, bands and rectangles.
        vec2 clipLocal=local+vec2(0.00001);
        if(clip!=-1) {
            int projection=refAt(state+6);
            if(projection>=0) clipLocal.x+=item(projection)*(local.y-item(projection+1));
        }
        int bandSlot=-1;
        if(colorBand>=0) {
            bandSlot=bandIndex(colorBand,clipLocal,time);
            if(bandSlot<0) continue;
            int band=colorBand+3+3*bandSlot;
            if(relativeAlpha) {
                alpha=item(band+1)*alpha*item(band+2);
                alternate=mode!=0 && (mode>0)!=(alpha*item(refAt(band)+10)>=1.-0.5/255.);
            } else if(motion<0 || refAt(motion+3)!=-1) {
                alpha=mix(item(band+1),item(band+2),reveal);
            }
            if(alpha<=0.) continue;
        } else if(clip < -1) {
            if(any(lessThan(clipLocal,vec2(-65536.))) || any(greaterThanEqual(clipLocal,vec2(65536.)))) continue;
            int side=-2-clip, sweep=refAt(state+4), k=preceding(sweep,time);
            float edge=item(k+1);
            if(k+2<sweep+1+2*refAt(sweep) && time>item(k))
                edge=mix(edge,item(k+3),(time-item(k))/(item(k+2)-item(k)));
            float coord=(side%2==0)?clipLocal.x:clipLocal.y;
            waiting=side<2 ? coord<edge : coord>=edge;
            edgeDistance=side<2 ? coord-edge : edge-coord;
        } else if(clip>=0) {
            vec2 pos=item(clip+4)>0.?clipLocal:screen;
            vec4 rect=rectangleAt(clip,refAt(state+4),time);
            edgeDistance=min(pos.x-rect.x,rect.z-pos.x);
            if(!insideRect(pos,rect)) continue;
        }
        int first=single ? -1 : cmd+3, stop=single ? 0 : first+refAt(cmd+1);
        if(alternate) {
            first=stop;
            stop+=refAt(cmd+2);
        }
        #if HAS_BATCHES
        for(int i=first;i<stop;i++) {
            int plane=i<0 ? cmd : refAt(i), g=refAt(plane), p=refAt(plane+1);
        #else
            int plane=cmd, g=refAt(plane), p=refAt(plane+1);
        #endif
            if(bandSlot>=0) p=refAt(refAt(plane+2)+3+3*bandSlot);
            int fixedStroke=refAt(g+6);
            bool variablePen=HAS_FIXED_STROKE==1 && fixedStroke>=0 && (refAt(fixedStroke+4)&4)!=0;
            bool useFixed=variablePen || (HAS_FIXED_STROKE==1 && fixedStroke>=0 && !isometry(basis));
            vec2 uv=local-pairAt(g), size=pairAt(g+2);
            if(!useFixed && (any(lessThan(uv,vec2(0))) || any(greaterThanEqual(uv,size)))) continue;
            int kind=refAt(p+9);
            float coverage=useFixed
                ? fixedCoverage(fixedStroke,g,local,basis,toLocal,kind,alpha*item(p+10),variablePen ? pen : -1.)
                : sampleMask(g,local);
            int feather=HAS_SWEEP==1 ? refAt(p+7) : -1;
            float sweepWeight=1.;
            vec4 color=vec4(rgbAt(p),item(p+3));
            if(kind==3 && refAt(p+4)>=0) {
                int shading=refAt(p+4);
                float moment=coverageTexel(pairAt(shading),uv,size);
                vec4 back=vec4(rgbAt(shading+2),item(shading+5));
                color=mixInk(color,back,clamp(moment/max(coverage,0.00001),0.,1.));
            } else {
                vec3 animatedInk=kind==0 ? animatedFill : kind==1 ? animatedOutline : vec3(-1.);
                if(animatedInk.r>=0.) color.rgb=animatedInk;
                color=paintColor(color,p+4,screen,local);
                if(feather>=0) {
                    color.a*=item(feather+9);
                    if(kind<=1 && (waiting || edgeDistance<item(feather+3))) {
                        float phase=waiting ? 0. : edgeDistance/item(feather+3);
                        sweepWeight=smoothstep(0.,1.,phase);
                        vec4 before=paintColor(vec4(rgbAt(feather),item(feather+8)),feather+5,screen,local);
                        color=mixInk(before,color,sweepWeight);
                        int front=refAt(feather+4);
                        if(front>=0) {
                            float tint=smoothstep(0.,0.16,phase)*(1.-smoothstep(0.42,0.78,phase));
                            color.rgb=mix(color.rgb,rgbAt(front),tint*item(front+3));
                        }
                    }
                }
            }
            vec3 ink=color.rgb;
            float opacity=color.a;
            APPLY_PAINT
            APPLY_MATERIALS
            float a=coverage*alpha*clamp(opacity,0.,1.);
            bg.rgb=mix(bg.rgb,ink,a);
            bg.a=a+bg.a*(1.-a);
        #if HAS_BATCHES
        }
        #endif
    }
    return bg;
}
vec4 hook() {
    float time = KARA_CLOCK;
    return karaSceneAt(HOOKED_tex(HOOKED_pos), HOOKED_pos, time);
}
