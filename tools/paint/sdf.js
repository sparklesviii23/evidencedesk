/* Shapes and light shared by every place. A scene supplies map(), matl(), sky() and look(); this file marches the rays and lays in
   flat, two-tone light: warm where the sun reaches, cool where it does not, with haze in the distance. */
const SDF = S => `#version 300 es
precision highp float; precision highp int; in vec2 uv; layout(location=0) out vec4 oC; layout(location=1) out vec4 oA;
uniform vec2 uRes,uJit; uniform float uNight,uSpp; uniform int iLayer;
#define PI 3.14159265
${NOISE}
float gM=0.,gDir=-9.,gRefl=0.; vec3 gRo,gRn;
void U(inout float d,float n,float m){ if(n<d){ d=n; gM=m; } }
#define V(d,fn) { float k_=gM; float o_=fn; if(o_<d) d=o_; else gM=k_; }
mat2 rot(float a){ float c=cos(a),s=sin(a); return mat2(c,s,-s,c); }
float smin(float a,float b,float k){ float h=max(k-abs(a-b),0.)/k; return min(a,b)-h*h*k*.25; }
float sph(vec3 p,float r){ return length(p)-r; }
float ell(vec3 p,vec3 r){ float k=length(p/r); return k*(k-1.)/max(length(p/(r*r)),1e-4); }
float box(vec3 p,vec3 b,float r){ vec3 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-r; }
float cyl(vec3 p,float r,float h,float e){ vec2 d=abs(vec2(length(p.xz),p.y))-vec2(r,h)+e; return min(max(d.x,d.y),0.)+length(max(d,0.))-e; }
float cylz(vec3 p,float r,float h,float e){ return cyl(p.xzy,r,h,e); }
float cylx(vec3 p,float r,float h,float e){ return cyl(p.yxz,r,h,e); }
float cap(vec3 p,vec3 a,vec3 b,float r){ vec3 pa=p-a,ba=b-a; return length(pa-ba*clamp(dot(pa,ba)/dot(ba,ba),0.,1.))-r; }
float cone2(vec3 p,vec3 a,vec3 b,float r1,float r2){ vec3 pa=p-a,ba=b-a; float h=clamp(dot(pa,ba)/dot(ba,ba),0.,1.); return (length(pa-ba*h)-mix(r1,r2,h))*.8; }
float tor(vec3 p,float R,float r){ return length(vec2(length(p.xz)-R,p.y))-r; }
float hang(vec3 p,vec3 a,vec3 b,float sag,float r){ float h=clamp((p.x-a.x)/(b.x-a.x),0.,1.); vec3 q=mix(a,b,h); q.y-=sag*4.*h*(1.-h); return (length(p-q)-r)*.6; }
float billow(vec3 p){ float s=0.,a=.5; for(int i=0;i<4;i++){ s+=a*(1.-abs(2.*n3(p)-1.)); p=p*2.1+vec3(3.7,9.2,4.1); a*=.5; } return s; }
// leaves: a clump of balls with a broken skin
float puff(vec3 p,vec3 r,float s){ float d=ell(p,r); if(d>r.x*.5) return d*.8; return (d-(billow(p*s)-.45)*r.x*.42)*.55; }
vec3 pick(vec3 a,vec3 b){ return mix(a,b,uNight); }
float map(vec3 p); void matl(float m,vec3 p,vec3 n,inout vec3 alb,inout vec3 emi); vec3 sky(vec3 rd); void look(out vec3 ro,out vec3 ta,out float f); vec3 lamps(vec3 p,vec3 n);
vec3 sunDir(); vec3 sunCol(); vec3 ambCol(vec3 n); vec4 haze(vec3 p,float t); bool hasSky(); vec4 veil(vec3 ro,vec3 rd,float t);
float eps(float t){ return max(.0006*t,.0008); }
vec3 nrm(vec3 p,float e){ vec2 k=vec2(1,-1); return normalize(k.xyy*map(p+k.xyy*e)+k.yyx*map(p+k.yyx*e)+k.yxy*map(p+k.yxy*e)+k.xxx*map(p+k.xxx*e)); }
float shadow(vec3 p,vec3 l,float mx){ float r=1.,t=.02*mx*.05+.03; for(int i=0;i<70;i++){ float h=map(p+l*t); r=min(r,9.*h/t); t+=clamp(h,.02+t*.01,mx*.08); if(r<.01||t>mx) break; } return smoothstep(0.,1.,r); }
float occl(vec3 p,vec3 n,float s){ float o=0.,k=1.; for(int i=1;i<=5;i++){ float h=s*float(i)*float(i)*.12; o+=(h-map(p+n*h))*k; k*=.72; } return clamp(1.-1.5*o/s,0.,1.); }
${S.lib || ''}
${S.glsl}
#ifndef FARD
#define FARD 400.
#endif
#ifndef OCC
#define OCC 1.
#endif
float march(vec3 ro,vec3 rd,float t,float mx){ for(int i=0;i<260;i++){ float d=map(ro+rd*t); if(d<eps(t)) return t; t+=d; if(t>mx) break; } return -1.; }
vec3 lit(vec3 p,vec3 rd,float t,out float ang){
  map(p); float m=gM; vec3 n=nrm(p,max(eps(t)*1.5,.002)); vec3 alb=vec3(.7),emi=vec3(0); gDir=-9.; gRefl=0.; gRn=n; matl(m,p,n,alb,emi);
  vec3 l=sunDir(); float dif=dot(n,l), sh=dif>0.?shadow(p+n*eps(t)*3.,l,min(FARD*.2,60.*OCC)):0., ao=occl(p,n,OCC); float li=smoothstep(.0,.38,dif)*sh;
  float und=.93+.14*fbm2(p.xz*.9/OCC+p.y*.6/OCC); vec3 c=alb*und*(ambCol(n)*mix(.55,1.,ao)+sunCol()*li*mix(.8,1.,ao)+lamps(p,n)*mix(.5,1.,ao));
  float rim=pow(1.-max(dot(n,-rd),0.),3.)*max(dot(l,rd),0.)*(.3+.7*sh); c+=sunCol()*alb*rim*.55; c+=emi;
  vec3 fw=normalize(cross(n,vec3(0,1,0))+vec3(.001)), r=normalize(cross(rd,vec3(0,1,0))), up=cross(r,rd); ang=gDir>-8.?gDir:atan(dot(fw,up),dot(fw,r)); return c; }
vec4 render(vec3 ro,vec3 rd,out vec4 ax){
  float t=march(ro,rd,.05,FARD); bool hit=t>0.; vec4 col=vec4(0); ax=vec4(.05,.2,0,0);
  if(hit){ vec3 p=ro+rd*t; float ang; vec3 c=lit(p,rd,t,ang); float k=gRefl; vec3 rn=gRn;
    if(k>0.){ vec3 r=reflect(rd,rn); r.y=abs(r.y); float rt=march(p+vec3(0,.02*OCC,0),r,.05,FARD), a2; vec3 rc; if(rt>0.){ vec3 q=p+r*rt; rc=lit(q,r,rt+t,a2); vec4 h=haze(q,rt+t); rc=mix(rc,h.rgb,h.a); } else rc=sky(r); vec4 rv=veil(p,r,rt>0.?rt:FARD); rc=mix(rc,rv.rgb,rv.a);
      float fr=k*mix(.35,1.,pow(1.-max(dot(rn,-rd),0.),3.)); c=mix(c,rc,clamp(fr,0.,1.)); }
    vec4 h=haze(p,t); c=mix(c,h.rgb,h.a); col=vec4(c,1); ax=vec4(ang,1.,t,1.);
  } else { t=FARD; if(hasSky()) col=vec4(sky(rd),1); }
  vec4 v=veil(ro,rd,t); if(hit||hasSky()) col.rgb=mix(col.rgb,v.rgb,v.a); else col=vec4(v.rgb,v.a); col.rgb*=col.a; return col; }
void main(){ vec3 ro,ta; float f; look(ro,ta,f); gRo=ro; vec2 q=(gl_FragCoord.xy-.5+uJit)/uRes; q=(q*2.-1.)*vec2(uRes.x/uRes.y,1.);
  vec3 w=normalize(ta-ro),u=normalize(cross(w,vec3(0,1,0))),v=cross(u,w); vec3 rd=normalize(q.x*u+q.y*v+f*w); vec4 ax; vec4 c=render(ro,rd,ax);
  c.rgb=max(c.rgb,0.); c.rgb=c.rgb/(1.+max(max(c.r,max(c.g,c.b))-.86*max(c.a,.001),0.)); oC=clamp(c,0.,1.)/uSpp; oA=ax/uSpp; }`;
