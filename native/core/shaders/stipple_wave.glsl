float p=clamp(time/max(item(data),1e-5),0.,1.);
float lineX=item(data+5)*local.x+item(data+6)*local.y+item(data+7);
float xn=clamp((lineX-item(data+1))/max(item(data+2),1e-5),0.,1.);
float halfFeather=0.5*item(data+3);
float vis;
if(item(data+4)<0.5) {
    float q=clamp(p/0.44,0.,1.);
    float wave=-halfFeather+q*(1.+2.*halfFeather);
    vis=smoothstep(wave-halfFeather,wave+halfFeather,xn);
} else {
    float q=clamp((p-0.56)/0.44,0.,1.);
    float wave=-halfFeather+q*(1.+2.*halfFeather);
    vis=1.-smoothstep(wave-halfFeather,wave+halfFeather,xn);
}
coverage*=vis;
