
    ivec2 cell=ivec2(floor((local-pairAt(data))/16.));
    int bucket=data+refAt(data+4+cell.y*refAt(data+2)+cell.x);
    int count=refAt(bucket);
    float nearest=pen+1.;
    for(int j=0;j<count;j++) {
        int line=data+refAt(bucket+1+j);
        vec2 delta=local-pairAt(line), direction=pairAt(line+2);
        float t=clamp(dot(delta,direction)/dot(direction,direction),0.,1.);
        nearest=min(nearest,length(delta-t*direction));
    }
    coverage=clamp(0.5+pen-nearest,0.,1.);
