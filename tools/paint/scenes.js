/* The places. Distances are in metres, more or less. Layers: far is behind everything and has the sky; mid and near are cut out. */
const AIR = `
#ifndef SUN_D
#define SUN_D vec3(-.72,.52,.30)
#define SUN_N vec3(.45,.62,.25)
#endif
vec3 sunDir(){ return normalize(pick(SUN_D,SUN_N)); }
vec3 sunCol(){ return pick(vec3(.62,.50,.33),vec3(.18,.26,.35)); }
vec3 ambCol(vec3 n){ return mix(pick(vec3(.62,.56,.56),vec3(.13,.17,.28)),pick(vec3(.62,.72,.78),vec3(.21,.29,.44)),n.y*.5+.5); }
vec3 dome(vec3 rd){ float h=max(rd.y,0.); vec3 s=normalize(pick(vec3(-.62,.16,-.6),vec3(.55,.5,-.6))); vec3 low=pick(vec3(1.0,.90,.73),vec3(.33,.50,.60)), mid=pick(vec3(.66,.83,.80),vec3(.13,.27,.44)), top=pick(vec3(.24,.55,.65),vec3(.045,.10,.235));
 vec3 c=mix(low,mid,smoothstep(.0,.23,h+.03*(fbm2(rd.xz*3.)-.5))); c=mix(c,top,smoothstep(.16,.85,h)); vec2 sd=normalize(vec2(s.x,s.z)), rh=normalize(rd.xz); float a=max(dot(sd,rh),0.);
 c+=pick(vec3(.16,.06,-.06),vec3(.05,.09,.10))*pow(a,6.)*exp(-h*5.); c+=pick(vec3(.45,.33,.16),vec3(.1,.14,.15))*pow(max(dot(rd,s),0.),40.)*.5;
 float ci=fbm2(vec2(atan(rd.x,-rd.z)*3.5+rd.y*2.,rd.y*17.+fbm2(vec2(atan(rd.x,-rd.z)*2.,rd.y*4.))*3.)); c+=pick(vec3(.16,.13,.10),vec3(.03,.05,.07))*smoothstep(.52,.78,ci)*smoothstep(.05,.3,h)*(1.-smoothstep(.5,.95,h)); return c; }
// heaped clouds: balls on balls, flat underneath; returns colour and cover
float heap(vec3 p,vec3 c,vec3 s,float seed){ vec3 q=p-c; float bd=ell(q-vec3(0,s.y*.45,0),s*vec3(1.35,1.2,1.35)); if(bd>s.y*.6) return bd; float d=1e5; for(int i=0;i<16;i++){ vec3 h=h31(seed+float(i)*1.7); float x=(h.x-.5)*2.; float top=(1.-x*x)*(.35+.65*h.y); vec3 o=vec3(x*s.x*.82,top*s.y*.78,(h.z-.5)*s.z*1.2); float r=s.y*(.24+.26*(1.-abs(x))*(.5+.5*h.z)); d=smin(d,length(q-o)-r,s.y*.07); for(int j=0;j<5;j++){ vec3 k=h31(seed+float(i)*5.1+float(j)*2.3)-vec3(.5,.15,.35); d=smin(d,length(q-o-normalize(k)*r*.78)-r*(.34+.2*k.x),s.y*.04); } }
 float b=billow(q/s.y*2.3+seed); d-=(b-.42)*s.y*.13; float b2=billow(q/s.y*6.+seed*2.); d-=(b2-.45)*s.y*.045; return smin(-smin(-d,q.y+s.y*(.02+.05*b),s.y*.05),1e5,.1)*.55; }
`;
const CLOUDS = `
float bank(vec3 p){ float d=1e5;
 d=min(d,heap(p,vec3(-620,20,-1900),vec3(600,520,170),3.)); d=min(d,heap(p,vec3(480,30,-2050),vec3(720,760,190),17.)); d=min(d,heap(p,vec3(1180,10,-1750),vec3(520,430,150),31.)); d=min(d,heap(p,vec3(-1330,10,-1850),vec3(520,610,150),47.)); d=min(d,heap(p,vec3(-90,-10,-1650),vec3(460,190,110),77.)); return d; }
vec3 cloudCol(vec3 p,vec3 n){ vec3 l=sunDir(); float k=dot(n,l)*.5+.5; k=smoothstep(.30,.86,k+.08*n.y); vec3 sh=pick(vec3(.66,.79,.84),vec3(.12,.20,.35)), li=pick(vec3(1.,.97,.90),vec3(.38,.52,.66)); vec3 c=mix(sh,li,k); float low=smoothstep(330.,-20.,p.y); c=mix(c,pick(vec3(.98,.83,.66),vec3(.28,.44,.56)),low*.6); return c; }
`;
const CITY = `
float tower(vec3 q,float w,float H,vec3 h,inout float m){ float k=clamp(q.y/H,0.,1.), rad=w*(1.-.62*k*k+.10*sin(k*7.+h.z*6.)); float b=max(length(q.xz)-rad,abs(q.y-H*.5+20.)-H*.5-20.)*.7; m=2.;
 float c=sph((q-vec3(0,H,0))*vec3(1,.8,1),w*.40); b=min(b,c); float sp=cap(q,vec3(0,H,0),vec3(0,H*1.22+6.,0),w*.045+.18); if(sp<b){ b=sp; m=3.; }
 float y1=H*(.60+.28*h.y); float di=cyl(q-vec3(0,y1,0),w*(1.35+.8*h.x),w*.10,.4); if(di<b){ b=di; m=3.; } if(h.z>.45){ float d2=cyl(q-vec3(0,y1-w*1.3,0),w*(1.15+.5*h.x),w*.08,.4); if(d2<b){ b=d2; m=3.; } } return b; }
float city(vec3 p){ vec3 q=p-CT; float bd=ell(q-vec3(0,60,0),vec3(420,330,260)); if(bd>60.) return bd*.8; float d=1e5,m;
 for(int i=0;i<34;i++){ float f=float(i); vec3 h=h31(f*1.31+5.); float a=f*2.39996+.4, r=18.+sqrt(f)*46.; vec2 c=vec2(cos(a)*1.25,sin(a)*.6)*r; float H=(176.-r*.42)*(.42+.72*h.x)+16., w=(6.5+6.*h.y); float e=tower(q-vec3(c.x,0,c.y),w,H,h,m); U(d,e,m); }
 float e=tower(q,15.,250.,vec3(.2,.3,.1),m); U(d,e,m); vec3 o=q-vec3(0,196,0); vec3 o1=o; o1.xy=rot(.42)*o1.xy; o1.yz=rot(.22)*o1.yz; U(d,tor(o1,84.,1.7),4.); vec3 o2=o; o2.xy=rot(-.5)*o2.xy; o2.yz=rot(-.25)*o2.yz; U(d,tor(o2,102.,1.3),4.); U(d,sph(o1-vec3(-79,0,28),6.5),5.); U(d,sph(o2-vec3(92,0,43),5.5),5.);
 for(int i=0;i<4;i++){ float f=float(i); vec3 b=q-vec3(-150.+f*100.,18.+8.*sin(f*2.),70.+20.*cos(f*3.)); float arc=max(length(vec2(length(b.xy*vec2(1,1.9))-58.,b.z))-1.6,-b.y); U(d,arc*.6,3.); } return d; }
void cityCol(float m,vec3 p,inout vec3 a,inout vec3 e){ if(m<2.5){ vec3 q=p-CT; a=pick(vec3(1.06,1.03,.98),vec3(.52,.60,.72)); float an=atan(q.z,q.x); vec2 c=vec2(p.x*.55+p.z*.55,p.y*.32); vec2 i=floor(c),f=fract(c); float on=step(.42,h21(i))*step(.2,f.x)*step(f.x,.8)*step(.25,f.y)*step(f.y,.75); a=mix(a,pick(vec3(.55,.72,.76),vec3(.2,.28,.4)),on*pick(vec3(.55),vec3(.6)).x); vec3 g=mix(vec3(1.,.74,.40),mix(vec3(.45,.93,.92),vec3(1.,.55,.66),step(.72,h21(i+9.))),step(.62,h21(i+3.))); e=g*on*uNight*step(.25,h21(i+5.))*1.25; }
 else if(m<3.5){ a=pick(vec3(.60,.80,.80),vec3(.22,.34,.46)); e=uNight*vec3(.16,.42,.46)*.8; }
 else if(m<4.5){ a=pick(vec3(1.,.84,.55),vec3(.4,.4,.4)); e=pick(vec3(.22,.14,.04),vec3(.40,.86,.88)); }
 else if(m<5.5){ a=vec3(1.); e=pick(vec3(.4,.3,.12),vec3(1.,.82,.5)); } }
`;
const SCENES = {};

SCENES.observatory = {
  layers: { far: { id: 0 }, mid: { id: 1 } },
  glsl: `
#define FARD 2600.
#define OCC (iLayer==0?16.:1.6)
${AIR}
void look(out vec3 ro,out vec3 ta,out float f){ ro=vec3(0,15.,0); ta=vec3(0,18.2,-60); f=1.55; }
bool hasSky(){ return iLayer==0; }
const vec3 CT=vec3(-150,-30,-760);
${CITY}${CLOUDS}vec4 veil(vec3 ro,vec3 rd,float tm){ if(iLayer!=0) return vec4(0); float t=1200.,mn=1.; vec3 p; bool hit=false; for(int i=0;i<110;i++){ p=ro+rd*t; float d=bank(p); mn=min(mn,d/t); if(d<.9){ hit=true; break; } t+=d; if(t>2500.) break; } if(t>tm&&tm<2500.) return vec4(0);
 if(!hit) return vec4(0); vec2 k=vec2(1,-1)*26.; vec3 n=normalize(k.xyy*bank(p+k.xyy)+k.yyx*bank(p+k.yyx)+k.yxy*bank(p+k.yxy)+k.xxx*bank(p+k.xxx)); k*=.25; n=normalize(n+.45*normalize(k.xyy*bank(p+k.xyy)+k.yyx*bank(p+k.yyx)+k.yxy*bank(p+k.yxy)+k.xxx*bank(p+k.xxx))); return vec4(cloudCol(p,n),1.); }
float sea(vec3 p){ return p.y+30.; }
float hill(vec2 x){ float r=length(x-vec2(33,-66)); float h=8.+9.*exp(-r*r/760.)-.0*r; float ed=x.x+26.+x.y*.62+5.*sin(x.y*.11)+3.*fbm2(x*.2); h-=7.*(1.-smoothstep(2.,24.,ed)); h-=70.*(1.-smoothstep(-15.,2.,ed)); h-=90.*(1.-smoothstep(-116.,-88.,x.y+.2*x.x)); h-=(1.-smoothstep(4.,30.,-x.y))*1.2; h+=(fbm2(x*.11)-.5)*2.2; return h; }
float flat_(vec2 x){ float h=hill(x); float r=length(x-vec2(33,-66)); return mix(16.6,h,smoothstep(10.5,18.,r)); }
const vec3 OB=vec3(33,16.4,-66);
float obs(vec3 p){ vec3 q=p-OB; float bd=length(q-vec3(-2,7,0))-23.; if(bd>4.) return bd; float d=1e5; float r=length(q.xz);
 float drum=cyl(q-vec3(0,3.4,0),7.4,3.6,.25); float an=atan(q.z,q.x); { float s=PI/7.; float k=mod(an+s*.5,s)-s*.5; vec3 w=vec3(r-7.4,q.y-3.2,k*7.4); float win=max(box(w,vec3(.5,1.25,.62),.1),-1e5); win=min(win,length(vec2(w.y-1.2,w.z))-.62>0.?1e5:abs(w.x)-.5); U(d,max(drum,-win),10.); U(d,cyl(q-vec3(0,3.4,0),7.05,3.4,.1),11.); }
 U(d,cyl(q-vec3(0,7.15,0),8.5,.28,.1),12.); U(d,tor(q-vec3(0,8.35,0),8.3,.07),13.); { float s=PI/18.; float k=mod(an+s*.5,s)-s*.5; U(d,max(length(vec2(r-8.3,k*8.3))-.05,abs(q.y-7.8)-.6),13.); }
 vec3 c=q-vec3(0,7.4,0); float dm=max(abs(length(c)-6.7)-.16,-c.y); vec3 s=c; s.xz=rot(.95)*s.xz; float slit=box(s-vec3(4.,5.,0),vec3(5.,5.6,1.15),.1); dm=max(dm,-slit); { float rb=mod(atan(s.z,s.x)+PI/24.,PI/12.)-PI/24.; dm=min(dm,max(length(vec2(length(c)-6.86,rb*length(c.xz)))-.07,max(-c.y,-slit))); } U(d,dm*.9,14.); U(d,max(length(c)-6.2,-c.y)*1.>0.?max(length(c)-6.3,max(-c.y,slit)):1e5,15.);
 vec3 tl=normalize(vec3(cos(.95),1.05,-sin(.95)*-1.)); tl=normalize(vec3(rot(-.95)*vec2(1,0),0.).xzy*vec3(1,0,1)+vec3(0,1.02,0)); U(d,cone2(c,tl*2.,tl*9.2,1.0,.86),16.); U(d,cone2(c,tl*8.7,tl*9.6,1.08,1.08),12.);
 vec3 o=q-vec3(0,8.6,0); o.xy=rot(-.33)*o.xy; o.yz=rot(.16)*o.yz; U(d,tor(o,11.6,.13),17.); U(d,sph(o-vec3(-10.4,0,5.1),.62),18.); vec3 o3=q-vec3(0,8.6,0); o3.xy=rot(.55)*o3.xy; o3.yz=rot(-.2)*o3.yz; U(d,tor(o3,10.4,.09),17.); U(d,sph(o3-vec3(8.9,0,5.3),.45),18.);
 vec3 w=q-vec3(-13.2,1.9,2.2); float wing=box(w,vec3(6.4,2.5,3.6),.15); { float x=mod(w.x+1.3,2.6)-1.3; float wi=max(box(vec3(x,w.y-.1,w.z-3.6),vec3(.72,1.05,.5),.08),abs(w.x)-5.6); U(d,max(wing,-wi),10.); U(d,box(w,vec3(6.1,2.3,3.3),.1),11.); } U(d,box(w-vec3(0,2.7,0),vec3(6.9,.2,4.1),.1),12.);
 vec3 v=q-vec3(-15.6,4.8,2.); float sd=max(sph(v,2.7),-v.y); U(d,sd,14.); U(d,cap(v,vec3(0,2.6,0),vec3(0,4.4,0),.07),13.); U(d,sph(v-vec3(0,4.5,0),.2),18.);
 for(int i=0;i<9;i++){ float f=float(i); U(d,box(q-vec3(-7.6-f*.15,-.1-f*.42,8.2+f*.85),vec3(2.1,.24,.5),.06),12.); } U(d,cyl(q-vec3(0,-.3,0),10.4,.5,.2),12.); return d; }
float trees(vec3 p){ float d=1e5; vec3 T[7]; T[0]=vec3(47,15,-60); T[1]=vec3(52,14,-66); T[2]=vec3(46.5,15.6,-74); T[3]=vec3(12.5,12.6,-70); T[4]=vec3(57,12.5,-56); T[5]=vec3(9,10.6,-73.5); T[6]=vec3(51,14,-50.5); for(int i=0;i<7;i++){ float f=float(i); vec3 q=p-T[i]; float s=(i==3||i==5)?.62:1.; q/=s; if(length(q-vec3(0,5,0))>10.){ d=min(d,(length(q-vec3(0,5,0))-9.)*s); continue; }
 float e=cone2(q,vec3(0,-2,0),vec3(.4,4.5,0),.55,.3); U(d,e*s,20.); for(int k=0;k<9;k++){ vec3 h=h31(f*7.+float(k)); float u=float(k)/9.; vec3 o=vec3(cos(float(k)*2.4)*3.1*(1.-u*.75),4.2+u*4.6+h.y,sin(float(k)*2.4)*2.6*(1.-u*.7)); U(d,puff(q-o,vec3(1.75,1.1,1.7)*(.7+.6*h.x)*(1.12-.35*u),2.3)*s,21.); } } return d; }
float rocks(vec3 p){ float d=1e5; vec4 R[8]; R[0]=vec4(-9,2.2,-26,1.6); R[1]=vec4(-13.5,1.,-31,2.2); R[2]=vec4(5,7.2,-37,1.1); R[3]=vec4(14,9.,-41,1.5); R[4]=vec4(20,9.8,-33,.9); R[5]=vec4(1.,5.6,-30,.7); R[6]=vec4(-4.5,3.6,-34,1.); R[7]=vec4(26,11.,-40,.8); for(int i=0;i<8;i++){ vec3 q=p-R[i].xyz; q.y=p.y-flat_(R[i].xz)-R[i].w*.25; if(length(q)>R[i].w*3.){ d=min(d,length(q)-R[i].w*2.); continue; } q.xz=rot(float(i)*1.7)*q.xz; float e=box(q,vec3(1.1,.72,.85)*R[i].w,R[i].w*.42)-(fbm3(q*1.6/R[i].w+float(i))-.45)*R[i].w*.5; U(d,e*.6,22.); } return d; }
float path(vec2 x){ float z=-x.y; float c=mix(-3.5,24.,smoothstep(14.,58.,z))+2.6*sin(z*.13); return abs(x.x-c); }
float map(vec3 p){ float d=1e5; if(iLayer==0){ U(d,sea(p),1.); if(p.z<-300.) V(d,city(p)); 
   { vec3 q=p-vec3(760,-60,-1500); float mt=(q.y-210.*exp(-dot(q.xz,q.xz)/90000.)-70.*fbm2(q.xz*.008)+60.)*.5; U(d,mt,6.); q=p-vec3(-980,-60,-1500); mt=(q.y-170.*exp(-dot(q.xz,q.xz)/120000.)-60.*fbm2(q.xz*.009+4.)+60.)*.5; U(d,mt,6.); } return d; }
 float g=(p.y-flat_(p.xz)); g-=(fbm2(p.xz*.9)-.5)*.22; float ed=p.x+26.+p.z*.62+5.*sin(p.z*.11)+3.*fbm2(p.xz*.2); float cl=max(1.-smoothstep(-112.,-86.,p.z+.2*p.x),1.-smoothstep(-8.,3.,ed)); g-=cl*(fbm3(p*vec3(.16,.05,.16))-.5)*7.; U(d,max(g*mix(.62,.3,cl),-29.5-p.y),cl>.35?23.:19.); V(d,obs(p)); V(d,trees(p)); V(d,rocks(p));
 for(int i=0;i<4;i++){ float z=-24.-float(i)*9.; float x=mix(-3.5,24.,smoothstep(14.,58.,-z))+2.6*sin(-z*.13)+2.3; vec3 q=p-vec3(x,flat_(vec2(x,z)),z); U(d,cap(q,vec3(0),vec3(0,2.1,0),.07),13.); U(d,sph(q-vec3(0,2.4,0),.3),18.); U(d,tor(vec3(q.x,rot(.5)*(q.yz-vec2(2.4,0))),.52,.03),17.); } return d; }
vec3 lamps(vec3 p,vec3 n){ vec3 c=vec3(0); if(iLayer==0) return c; for(int i=0;i<4;i++){ float z=-24.-float(i)*9.; float x=mix(-3.5,24.,smoothstep(14.,58.,-z))+2.6*sin(-z*.13)+2.3; vec3 l=vec3(x,flat_(vec2(x,z))+2.4,z)-p; float d2=dot(l,l); c+=pick(vec3(.03,.02,.01),vec3(1.0,.62,.26)*1.5)*max(dot(n,normalize(l))*.6+.4,0.)/(1.+d2*.35); } vec3 l=OB+vec3(-6,3,9)-p; c+=pick(vec3(0),vec3(1.,.6,.25)*2.2)/(1.+dot(l,l)*.05); return c; }
vec4 haze(vec3 p,float t){ if(iLayer==0){ vec3 rd=normalize(p-gRo); vec3 h=dome(normalize(vec3(rd.x,.035,rd.z))); float a=1.-exp(-pow(t/1700.,1.5)); a=max(a,.55*smoothstep(50.,-34.,p.y)*smoothstep(300.,900.,t)); h=mix(h,pick(vec3(.80,.90,.88),h),.55); return vec4(h,clamp(a,0.,.93)); } return vec4(pick(vec3(.80,.86,.80),vec3(.10,.20,.33)),clamp((t-40.)*.0022,0.,.16)); }
vec3 sky(vec3 rd){ return dome(rd); }
void matl(float m,vec3 p,vec3 n,inout vec3 a,inout vec3 e){
 if(m<1.5){ float f=length(p-gRo); vec2 w=p.xz*vec2(.03,.055); vec3 nn=normalize(vec3((fbm2(w)-.5)*.06,1.,(fbm2(w.yx+7.)-.5)*.13)); gRn=nn; gRefl=.95; a=vec3(0); e=pick(vec3(.22,.56,.60),vec3(.035,.12,.20))*(.9+.25*fbm2(w*.4)); gDir=.02; }
 else if(m<5.5) cityCol(m,p,a,e);
 else if(m<6.5){ a=pick(vec3(.47,.66,.68),vec3(.17,.26,.38)); }
 else if(m<10.5){ a=pick(vec3(.98,.93,.84),vec3(.80,.84,.88)); a*=.94+.1*n2(vec2(atan(p.z-OB.z,p.x-OB.x)*9.,p.y*1.4)); }
 else if(m<11.5){ a=pick(vec3(.40,.52,.56),vec3(.9,.6,.3)); vec3 q=p-OB; float an=atan(q.z,q.x); float fr=smoothstep(.06,.03,abs(fract(q.y*.8)-.5)); e=pick(vec3(.10,.12,.11),vec3(1.,.70,.34)*(.95-.15*fract(q.y*.3))); }
 else if(m<12.5){ a=pick(vec3(.80,.74,.66),vec3(.58,.62,.68)); a*=.93+.14*n2(p.xz*2.); }
 else if(m<13.5){ a=pick(vec3(.42,.46,.46),vec3(.3,.34,.4)); }
 else if(m<14.5){ a=pick(vec3(.44,.70,.70),vec3(.38,.56,.62)); vec3 q=p-OB-vec3(0,7.4,0); a*=.92+.16*n2(vec2(atan(q.z,q.x)*5.,q.y*.9)); a=mix(a,pick(vec3(.80,.72,.55),vec3(.5,.5,.5)),smoothstep(.62,.9,fbm2(vec2(atan(q.z,q.x)*8.,q.y*.5)))*.35); }
 else if(m<15.5){ a=pick(vec3(.18,.24,.30),vec3(.5,.34,.2)); e=uNight*vec3(.75,.45,.2)*.7; }
 else if(m<16.5){ a=pick(vec3(.93,.86,.72),vec3(.8,.72,.6)); }
 else if(m<17.5){ a=pick(vec3(.95,.74,.42),vec3(.5,.5,.45)); e=pick(vec3(.18,.11,.02),vec3(.32,.66,.68)); }
 else if(m<18.5){ a=vec3(1.,.9,.7); e=pick(vec3(.25,.18,.06),vec3(1.,.80,.46)); }
 else if(m<19.5){ float f=fbm2(p.xz*.55),g=n2(p.xz*vec2(3.2,1.1)); a=mix(vec3(.36,.60,.36),vec3(.62,.76,.42),smoothstep(.3,.7,f)); a=mix(a,vec3(.86,.83,.50),smoothstep(.55,.85,fbm2(p.xz*.16+9.))*.55); a*=.94+.12*g; gDir=1.5+(n2(p.xz*2.)-.5)*.9; float pa=path(p.xz); a=mix(vec3(.84,.74,.56)*(.9+.2*n2(p.xz*2.5)),a,smoothstep(.75,1.25,pa+(n2(p.xz*1.8)-.5)*.9)); a=mix(a,a*vec3(.62,.72,.95),uNight*.55); vec2 fc=floor(p.xz*1.7); vec2 fj=h22(fc)*.6+.2; float fl=step(.90,h21(fc+3.))*smoothstep(.22,.10,length(fract(p.xz*1.7)-fj))*smoothstep(2.,4.,pa)*step(.45,fbm2(p.xz*.13+2.)); a=mix(a,mix(vec3(1.,.96,.88),vec3(1.,.80,.62),step(.6,h21(fc+8.))),fl*.9); }
 else if(m<20.5){ a=vec3(.44,.34,.28); }
 else if(m<21.5){ float f=billow(p*1.3); a=mix(vec3(.24,.50,.40),vec3(.58,.76,.42),smoothstep(.35,.85,f+.3*n.y)); gDir=n2(p.xy*3.)*3.1; a=mix(a,a*vec3(.6,.72,.95),uNight*.5); }
 else if(m<22.5){ a=mix(vec3(.50,.53,.55),vec3(.68,.68,.62),fbm3(p*1.2)); a=mix(a,vec3(.45,.60,.36),smoothstep(.55,.95,n.y)*smoothstep(.4,.6,fbm2(p.xz*1.4))); }
 else { a=mix(vec3(.56,.52,.50),vec3(.74,.68,.58),fbm3(p*vec3(.3,.9,.3))); a=mix(a,vec3(.42,.58,.34),smoothstep(.62,.9,n.y)); } }
` };

/* A library as long as a street: shelves in arches, three storeys of them, a glass vault, still water on the floor. */
SCENES.archive = {
  layers: { far: { id: 0 }, mid: { id: 1 } },
  glsl: `
#define FARD (iLayer==0?2600.:130.)
#define OCC (iLayer==0?16.:.9)
${AIR}
const vec3 CT=vec3(0,-60,-900);
${CLOUDS}
void look(out vec3 ro,out vec3 ta,out float f){ ro=vec3(0,5.4,2.); ta=vec3(0,9.6,-40); f=1.28; }
bool hasSky(){ return iLayer==0; }
vec3 sky(vec3 rd){ return dome(rd); }
float beams(vec3 p){ vec3 l=normalize(vec3(-.8,.62,.12)); vec3 q=p-l*(p.x+13.)/l.x; float z=mod(q.z+3.,12.)-6.; return smoothstep(2.6,1.2,abs(z))*smoothstep(4.,1.,abs(q.y-25.)); }
vec4 veil(vec3 ro,vec3 rd,float tm){ if(iLayer==0){ float t=1200.; for(int i=0;i<100;i++){ vec3 p=ro+rd*t; float d=bank(p); if(d<.9){ vec2 k=vec2(1,-1)*20.; vec3 n=normalize(k.xyy*bank(p+k.xyy)+k.yyx*bank(p+k.yyx)+k.yxy*bank(p+k.yxy)+k.xxx*bank(p+k.xxx)); return vec4(cloudCol(p,n),1.); } t+=d; if(t>2500.) break; } return vec4(0); }
 if(tm>129.) return vec4(0); float a=0.; for(int i=0;i<26;i++){ float t=tm*(float(i)+.5)/26.; a+=beams(ro+rd*t); } a*=min(tm,60.)/26.; return vec4(pick(vec3(1.,.92,.74),vec3(.45,.66,.85)),clamp(a*pick(vec3(.016),vec3(.007)).x,0.,.42)); }
float hallw(vec3 p){ float ax=abs(p.x), z=mod(p.z+3.,6.)-3.; float d=1e5; float ty=mod(p.y,10.), tier=floor(p.y/10.); 
 float ar=min(max(abs(z)-2.15,max(ty-6.4,1.1-ty)),length(vec2(z,ty-6.4))-2.15); if(p.y>30.) ar=1e5; float wall=13.-ax; U(d,max(wall,-max(ar,ax-15.6)),30.);
 float back=15.2-ax; { vec2 c=vec2(p.z*3.9,(ty-1.1)/1.28); vec2 i=floor(c); vec2 f=fract(c); float h=h21(i+tier*31.+step(0.,p.x)*77.); float bk=14.2-ax+.5*h+.35*step(.62+.34*h,f.y)*1.6; U(d,bk*.55,31.); float sh=abs(fract((ty-1.1)/1.28+.5)-.5)*1.28-.07; U(d,max(sh,13.7-ax),32.); }
 U(d,max(length(vec2(ax-13.,abs(z)-3.))-.52,p.y-31.),33.); U(d,cyl(vec3(ax-13.,ty-9.6,abs(z)-3.),.86,.34,.1),34.);
 if(p.y>6.){ U(d,box(vec3(ax-12.5,ty-(ty>5.?10.:0.),z),vec3(1.2,.24,3.2),.05),34.); if(p.y>9.&&p.y<23.){ float y=ty-1.32; U(d,length(vec2(ax-11.4,y))-.07,35.); float b=mod(p.z,.6)-.3; U(d,max(length(vec2(ax-11.4,b))-.035,abs(ty-.8)-.55),35.); } }
 float ly=p.y-30.; float r=length(vec2(p.x,max(ly,0.))); U(d,max(length(vec2(r-13.,z))-.26,-ly),34.); for(int k=0;k<4;k++){ float an=.52+float(k)*.7; vec2 c=vec2(cos(an),sin(an))*13.; U(d,length(vec2(ax-abs(c.x),ly-c.y))-.13,34.); if(k>1) break; } U(d,length(vec2(p.x,ly-13.))-.2,34.); return d; }
float endw(vec3 p){ vec3 q=p-vec3(0,18.5,-88.); float d=1e5; float r=length(q.xy); float w=max(abs(q.z)-.7,9.6-r); w=max(w,-max(max(abs(q.x)-3.,q.y+10.5),-20.-q.y)); U(d,w,30.); U(d,length(vec2(r-9.8,q.z-.7))-.55,36.); vec2 a=rot(.6)*q.xy; U(d,(length(vec2(length(a*vec2(1,2.5))-9.1,q.z*1.6))-.24)*.45,36.); a=rot(-.6)*q.xy; U(d,(length(vec2(length(a*vec2(1,2.5))-9.1,q.z*1.6))-.24)*.45,36.); a=rot(1.571)*q.xy; U(d,(length(vec2(length(a*vec2(1,2.5))-9.1,q.z*1.6))-.24)*.45,36.); U(d,sph(q,1.05),37.); return d; }
vec3 lampAt(int i){ float f=float(i); return vec3((mod(f,2.)*2.-1.)*(5.4+1.2*sin(f*2.3)),12.6+3.4*sin(f*1.9),-12.-f*8.6); }
float map(vec3 p){ float d=1e5; if(iLayer==0) return p.y+4000.; U(d,p.y,38.); float ax=abs(p.x); U(d,box(vec3(p.x,p.y-.18,p.z+40.),vec3(2.7,.3,46.),.08),39.); U(d,box(vec3(ax-11.9,p.y-.3,p.z+40.),vec3(1.2,.42,50.),.08),39.);
 V(d,hallw(p)); V(d,endw(p)); for(int i=0;i<8;i++){ vec3 q=p-lampAt(i); if(length(q)>4.){ d=min(d,length(q)-3.); continue; } U(d,sph(q,.82),18.); vec3 o=q; o.xy=rot(.5)*o.xy; o.yz=rot(float(i))*o.yz; U(d,tor(o,1.5,.045),17.); o=q; o.xy=rot(-.7)*o.xy; U(d,tor(o,1.75,.035),17.); U(d,max(length(q.xz)-.025,.8-q.y),35.); }
 vec3 s=p-vec3(0,0,-52); if(length(s-vec3(0,5,0))<9.){ U(d,cyl(s-vec3(0,.7,0),2.6,.5,.12),34.); U(d,cyl(s-vec3(0,1.5,0),1.7,.5,.12),34.); U(d,cone2(s,vec3(0,1.6,0),vec3(0,3.6,0),.7,.25),36.); vec3 o=s-vec3(0,6.8,0); U(d,sph(o,1.25),40.); for(int k=0;k<3;k++){ vec3 e=o; e.xy=rot(float(k)*1.05+.3)*e.xy; e.yz=rot(.5+float(k)*.4)*e.yz; U(d,tor(e,3.1,.085),36.); U(d,sph(e-vec3(3.1*cos(float(k)*2.),0,3.1*sin(float(k)*2.)),.24),18.); } } else d=min(d,length(s-vec3(0,5,0))-7.);
 // a ladder, and two ferns by the walk
 { vec3 q=p-vec3(-11.3,0,-17.); q.xy=rot(-.13)*q.xy; if(abs(q.z)<1.4){ U(d,max(length(vec2(q.x,abs(q.z)-.55))-.075,q.y-9.2),35.); U(d,max(length(vec2(q.x,mod(q.y,.75)-.37))-.05,max(abs(q.z)-.55,q.y-9.)),35.); } }
 for(int i=0;i<3;i++){ vec3 q=vec3(ax-4.4,p.y,p.z+13.+float(i)*17.); if(length(q-vec3(0,1.6,0))>4.){ d=min(d,length(q-vec3(0,1.6,0))-3.); continue; } U(d,cone2(q,vec3(0,.1,0),vec3(0,1.1,0),.55,.8),41.); for(int k=0;k<6;k++){ vec3 h=h31(float(i)*9.+float(k)); U(d,puff(q-vec3((h.x-.5)*1.5,1.9+h.y*1.1,(h.z-.5)*1.5),vec3(.85,.6,.8),2.6),21.); } } return d; }
vec3 lamps(vec3 p,vec3 n){ vec3 c=vec3(0); if(iLayer==0) return c; for(int i=0;i<8;i++){ vec3 l=lampAt(i)-p; float d2=dot(l,l); c+=pick(vec3(1.,.72,.42)*.55,vec3(1.,.62,.30)*2.1)*max(dot(n,normalize(l))*.55+.45,0.)/(1.+d2*.045); } vec3 l=vec3(0,6.8,-52)-p; c+=pick(vec3(.3,.25,.12),vec3(.25,.75,.75))*1.6/(1.+dot(l,l)*.05); return c; }
vec4 haze(vec3 p,float t){ if(iLayer==0) return vec4(0); return vec4(pick(vec3(.99,.92,.78),vec3(.16,.27,.40)),clamp(1.-exp(-pow(t/115.,1.6)),0.,.62)); }
void matl(float m,vec3 p,vec3 n,inout vec3 a,inout vec3 e){ float ty=mod(p.y,10.);
 if(m<17.5&&m>16.5){ a=pick(vec3(.95,.74,.42),vec3(.6,.55,.45)); e=pick(vec3(.18,.11,.02),vec3(.45,.36,.18)); } else if(m<18.5){ a=vec3(1.,.9,.7); e=pick(vec3(.42,.32,.16),vec3(1.,.80,.46)); }
 else if(m<21.5){ float f=billow(p*2.); a=mix(vec3(.24,.50,.40),vec3(.56,.74,.42),smoothstep(.35,.85,f+.3*n.y)); gDir=n2(p.xy*3.)*3.1; }
 else if(m<30.5){ a=mix(vec3(.86,.72,.55),vec3(.93,.81,.63),fbm3(p*vec3(.7,.9,.7))); a=mix(a,vec3(.72,.86,.80),.25*smoothstep(8.,9.4,ty)); }
 else if(m<31.5){ vec2 c=vec2(p.z*3.9,(ty-1.1)/1.28); vec2 i=floor(c),f=fract(c); float tier=floor(p.y/10.)*31.+step(0.,p.x)*77.; float h=h21(i+tier),g=h21(i*1.7+tier+5.); float run=n2(vec2(i.x*.21,i.y*3.1)+tier); vec3 k=g<.2?vec3(.24,.52,.55):g<.38?vec3(.82,.55,.32):g<.54?vec3(.90,.80,.60):g<.68?vec3(.62,.30,.28):g<.82?vec3(.28,.36,.52):g<.92?vec3(.47,.60,.42):vec3(.55,.42,.56); k=mix(k,run<.5?vec3(.30,.55,.56):vec3(.80,.62,.42),.35); float gap=step(.62+.34*h,f.y); a=mix(k,vec3(.40,.28,.20),gap); a=mix(a,vec3(.97,.86,.60),(1.-gap)*smoothstep(.04,.02,abs(f.y-.18-.1*h))*.8); a*=.82+.18*smoothstep(0.,.18,f.x)*smoothstep(1.,.82,f.x); gDir=1.57; }
 else if(m<32.5) a=vec3(.60,.42,.28); else if(m<33.5){ a=vec3(.95,.86,.70); gDir=1.57; } else if(m<34.5) a=vec3(.97,.89,.74); else if(m<35.5) a=vec3(.44,.40,.36); else if(m<36.5){ a=vec3(.88,.68,.38); e=pick(vec3(.08,.05,.0),vec3(.12,.10,.05)); }
 else if(m<37.5){ a=vec3(1); e=pick(vec3(.4,.3,.15),vec3(.6,.95,.95)); }
 else if(m<38.5){ vec3 nn=normalize(vec3((n2(p.xz*1.3)-.5)*.05,1.,(n2(p.zx*vec2(1.1,.5)+4.)-.5)*.07)); gRn=nn; gRefl=.95; a=vec3(0); e=pick(vec3(.40,.62,.62),vec3(.05,.13,.20)); gDir=.02; }
 else if(m<39.5){ a=mix(vec3(.88,.80,.66),vec3(.95,.88,.74),n2(floor(p.xz*vec2(.75,.42))*3.1)); vec2 j=abs(fract(p.xz*vec2(.75,.42))-.5); a*=1.-.18*smoothstep(.46,.5,max(j.x,j.y)); if(abs(p.x)<1.25) a=mix(vec3(.24,.50,.52),vec3(.32,.60,.60),n2(p.xz*2.)); if(abs(abs(p.x)-1.1)<.07) a=vec3(.92,.74,.44); }
 else if(m<40.5){ a=pick(vec3(.5,.85,.82),vec3(.5,.8,.8)); e=pick(vec3(.12,.18,.15),vec3(.30,.85,.85)); } else a=vec3(.78,.52,.38); }
` };

/* A sea of light, a few dark stones, and room above the water for the atom. */
SCENES.nucleus = {
  layers: { far: { id: 0 }, mid: { id: 1 } },
  glsl: `
#define FARD (iLayer==0?3200.:220.)
#define OCC (iLayer==0?16.:1.1)
${AIR}
const vec3 CT=vec3(0,-60,-900);
vec3 warm(vec3 rd){ float h=max(rd.y,0.); vec3 c=dome(rd); float g=exp(-pow(rd.x*1.25,2.)*2.)*exp(-h*3.4)*step(rd.z,0.); c=mix(c,pick(vec3(1.,.83,.55),vec3(.42,.66,.74)),g*.72); c+=pick(vec3(.30,.20,.08),vec3(.10,.20,.22))*exp(-dot(vec2(rd.x*1.5,h-.09)*vec2(1,1.6),vec2(rd.x*1.5,h-.09)*vec2(1,1.6))*34.); return c; }
float heapN(vec3 p){ float d=1e5; d=min(d,heap(p,vec3(-1230,10,-2100),vec3(700,470,190),13.)); d=min(d,heap(p,vec3(1300,10,-2100),vec3(760,600,190),29.)); d=min(d,heap(p,vec3(-520,-10,-2350),vec3(480,270,130),41.)); d=min(d,heap(p,vec3(620,-10,-2350),vec3(500,330,130),53.)); d=min(d,heap(p,vec3(0,-20,-2500),vec3(700,130,120),63.)); return d; }
vec3 cloudCol(vec3 p,vec3 n){ vec3 l=normalize(vec3(-sign(p.x)*.7,.35,-.25)); float k=smoothstep(.26,.9,dot(n,l)*.5+.5+.08*n.y); vec3 c=mix(pick(vec3(.74,.84,.86),vec3(.15,.25,.40)),pick(vec3(1.,.97,.88),vec3(.40,.57,.70)),k); return mix(c,pick(vec3(1.,.86,.66),vec3(.36,.56,.66)),.72*smoothstep(420.,-20.,p.y)); }
vec4 veil(vec3 ro,vec3 rd,float tm){ if(iLayer!=0||tm<3000.&&rd.y<0.) return vec4(0); float t=1300.; for(int i=0;i<100;i++){ vec3 p=ro+rd*t; float d=heapN(p); if(d<1.){ vec2 k=vec2(1,-1)*26.; vec3 n=normalize(k.xyy*heapN(p+k.xyy)+k.yyx*heapN(p+k.yyx)+k.yxy*heapN(p+k.yxy)+k.xxx*heapN(p+k.xxx)); return vec4(cloudCol(p,n),1.); } t+=d; if(t>2900.) break; } return vec4(0); }
void look(out vec3 ro,out vec3 ta,out float f){ ro=vec3(0,4.4,0); ta=vec3(0,6.7,-30); f=1.32; }
bool hasSky(){ return iLayer==0; } vec3 sky(vec3 rd){ return warm(rd); }
float stone(vec3 p,vec3 c,vec3 s,float k){ vec3 q=p-c; if(length(q/s)>2.4) return (length(q/s)-2.)*min(s.x,min(s.y,s.z)); q.xz=rot(k*1.9)*q.xz; float d=box(q,s*vec3(.92,.8,.92),min(s.x,min(s.y,s.z))*.62); d-=(fbm3(q*1.35/s.y+k*3.)-.45)*s.y*.62; d-=(fbm3(q*4.5/s.y+k)-.45)*s.y*.12; return d*.55; }
float map(vec3 p){ float d=1e5; if(iLayer==0){ U(d,p.y,1.); { vec3 q=p-vec3(-900,-40,-1500); U(d,(q.y-120.*exp(-dot(q.xz,q.xz)/50000.)-50.*fbm2(q.xz*.012))*.5,6.); q=p-vec3(1000,-40,-1450); U(d,(q.y-150.*exp(-dot(q.xz,q.xz)/42000.)-50.*fbm2(q.xz*.012+3.))*.5,6.); } return d; }
 U(d,stone(p,vec3(-7.6,-.1,-9.5),vec3(2.7,1.25,2.),1.),22.); U(d,stone(p,vec3(-11.5,.2,-13.),vec3(3.2,2.4,2.6),2.),22.); U(d,stone(p,vec3(-4.6,-.2,-12.),vec3(1.2,.55,.9),3.),22.); U(d,stone(p,vec3(8.6,0.,-10.),vec3(3.,1.5,2.3),4.),22.); U(d,stone(p,vec3(12.8,.5,-14.),vec3(3.4,3.3,2.8),5.),22.); U(d,stone(p,vec3(5.2,-.2,-13.4),vec3(1.3,.6,1.),6.),22.);
 U(d,stone(p,vec3(-13.,0.,-26.),vec3(2.4,1.6,2.),7.),22.); U(d,stone(p,vec3(15.,0.,-31.),vec3(3.2,2.1,2.6),8.),22.); U(d,stone(p,vec3(-22.,0.,-45.),vec3(4.,3.6,3.),9.),22.); U(d,stone(p,vec3(26.,0.,-58.),vec3(4.6,3.2,3.4),10.),22.);
 for(int i=0;i<7;i++){ float f=float(i); U(d,stone(p,vec3(-2.2+f*.46+sin(f*2.)*.5,-.18,-13.-f*3.1),vec3(.95,.38,.75)*(1.-.03*f),11.+f),22.); }
 for(int s=0;s<2;s++){ float sd=float(s)*2.-1.; vec3 b=vec3(sd*(10.6+float(s)),s==0?2.4:3.6,-12.6-float(s)*1.); for(int i=0;i<26;i++){ vec3 h=h31(float(i)+float(s)*40.); vec3 o=b+vec3((h.x-.5)*3.4,-.45,(h.z-.5)*2.); vec3 tp=o+vec3((h.y-.35)*.9,.75+h.x*.75,(h.x-.5)*.5); vec3 md=mix(o,tp,.55)+vec3(-(h.y-.35)*.2,.08,0); float g=min(cone2(p,o,md,.05,.035),cone2(p,md,tp,.035,.006)); U(d,g,24.); } } return max(d,-p.y-.02); }
vec3 lamps(vec3 p,vec3 n){ if(iLayer==0) return vec3(0); vec3 l=vec3(0,14.,-30)-p; return pick(vec3(1.,.72,.36)*.75,vec3(.35,.85,.88)*.85)*max(dot(n,normalize(l))*.8+.2,0.)/(1.+dot(l,l)*.0016); }
vec4 haze(vec3 p,float t){ vec3 rd=normalize(p-gRo); vec3 h=warm(normalize(vec3(rd.x,.03,rd.z))); return iLayer==0?vec4(h,clamp(1.-exp(-pow(t/1500.,1.4)),0.,.92)):vec4(h,clamp((t-14.)*.006,0.,.34)); }
void matl(float m,vec3 p,vec3 n,inout vec3 a,inout vec3 e){
 if(m<1.5){ float f=length(p-gRo); vec2 w=p.xz*vec2(.16,.42); float am=.10*exp(-f*.004)+.012; vec3 nn=normalize(vec3((fbm2(w)-.5)*am*.7,1.,(fbm2(w.yx*vec2(1.,.4)+7.)-.5)*am*1.9)); gRn=nn; gRefl=.98; a=vec3(0); e=pick(vec3(.24,.60,.62),vec3(.04,.15,.23)); float s=fbm2(p.xz*vec2(.35,1.4)); e+=pick(vec3(.10,.10,.06),vec3(.02,.05,.06))*smoothstep(.55,.75,s); gDir=.02; }
 else if(m<6.5) a=pick(vec3(.50,.68,.70),vec3(.16,.26,.38));
 else if(m<22.5){ a=mix(vec3(.30,.36,.42),vec3(.50,.52,.52),fbm3(p*1.7)); a=mix(a,vec3(.38,.52,.36),smoothstep(.66,.95,n.y)*smoothstep(.45,.62,fbm2(p.xz*1.3))*smoothstep(.5,1.3,p.y)); a*=mix(.55,1.,smoothstep(.0,.55,p.y)); a=mix(a,a*vec3(.7,.8,1.),uNight*.5); }
 else { a=mix(vec3(.42,.62,.38),vec3(.88,.80,.48),h21(floor(p.xz*3.))); a=mix(a,a*vec3(.55,.7,.95),uNight*.6); } }
` };

/* A quiet room of glass over the clouds. The middle is left empty for whatever is being worked out. */
SCENES.laboratory = {
  layers: { far: { id: 0 }, mid: { id: 1 } },
  glsl: `
#define FARD (iLayer==0?2600.:70.)
#define OCC (iLayer==0?16.:.42)
#define SUN_D (iLayer==0?vec3(-.72,.52,.30):vec3(-.50,.62,-.72))
#define SUN_N (iLayer==0?vec3(.45,.62,.25):vec3(.42,.60,-.70))
${AIR}
const vec3 CT=vec3(330,-70,-900);
${CITY}${CLOUDS}
vec4 veil(vec3 ro,vec3 rd,float tm){ if(iLayer!=0){ return vec4(0); } float t=1200.; vec3 of=vec3(120,-60,0); for(int i=0;i<100;i++){ vec3 p=ro+rd*t+of; float d=bank(p); if(d<.9){ if(t>tm&&tm<2500.) return vec4(0); vec2 k=vec2(1,-1)*24.; vec3 n=normalize(k.xyy*bank(p+k.xyy)+k.yyx*bank(p+k.yyx)+k.yxy*bank(p+k.yxy)+k.xxx*bank(p+k.xxx)); return vec4(cloudCol(p,n),1.); } t+=d; if(t>2500.) break; } return vec4(0); }
void look(out vec3 ro,out vec3 ta,out float f){ ro=vec3(0,3.0,6.2); ta=vec3(0,3.25,-10); f=1.42; }
bool hasSky(){ return iLayer==0; } vec3 sky(vec3 rd){ return dome(rd); }
float ax_in(float x){ return abs(x)-11.; }
float flask(vec3 q,float r,float h){ float b=sph(q-vec3(0,r,0),r); float n=cyl(q-vec3(0,r*1.7+h*.5,0),r*.30,h*.5+r*.3,.01); float d=smin(b,n,r*.3); d=min(d,tor(q-vec3(0,r*2.+h,0),r*.33,.018)); return d; }
float conic(vec3 q,float r,float h){ float k=clamp(q.y/h,0.,1.); float d=max((length(q.xz)-mix(r,r*.30,smoothstep(.0,.8,k)))*.75,abs(q.y-h*.5)-h*.5); return min(d,tor(q-vec3(0,h,0),r*.33,.018)); }
float map(vec3 p){ float d=1e5; if(iLayer==0){ float w=p.y+80.; U(d,w,1.); if(p.z<-300.) V(d,city(p)); return d; }
 
 // the wall of glass: slim ribs that lean inward and meet above
 float bow=-9.+.045*p.x*p.x; float zz=p.z-bow; float s=3.4; float x=mod(p.x+s*.5,s)-s*.5; float hh=max(p.y-5.2,0.); float lean=zz-hh*hh*.16; float sl=1./sqrt(1.+.0081*p.x*p.x+.1*hh*hh); float ln=lean*sl, in_=ax_in(p.x); U(d,max(max(length(vec2(x*sl,ln))-.075,p.y-9.5),in_)*.62,43.); U(d,max(length(vec2(p.y-.55,ln))-.10,in_)*.62,43.); U(d,max(length(vec2(p.y-5.2,ln))-.075,in_)*.62,43.); U(d,max(length(vec2(p.y-8.1,ln))-.06,in_)*.62,43.); U(d,max(box(vec3(0,p.y-.24,zz),vec3(1.,.28,.22),.05)-0.,-20.),44.);
 float ax=abs(p.x); float cut=-zz-.1+hh*hh*.16; U(d,max(p.y,cut),42.); U(d,max(11.2-ax,cut),45.); U(d,max(max(9.2-p.y+.02*p.x*p.x,-9.6+p.y-.02*p.x*p.x-2.),-(p.z+5.6)),45.); { float z=mod(p.z,3.2)-1.6; U(d,max(box(vec3(ax-11.2,0,z),vec3(.25,30.,.14),.04),cut),44.); U(d,max(box(vec3(0,p.y-9.0+.02*p.x*p.x,z),vec3(1.,.24,.13),.03),-(p.z+6.4)),44.); }
 // benches left and right
 { vec3 q=vec3(ax-8.2,p.y,p.z+2.6); U(d,box(q-vec3(0,1.78,0),vec3(2.1,.09,4.4),.05),46.); U(d,box(q-vec3(.25,.85,0),vec3(1.7,.85,4.1),.06),47.); }
 // left bench: glass
 vec3 L=p-vec3(-8.,1.87,-1.); if(length(L)<6.){ U(d,flask(L-vec3(.9,0,1.2),.42,.55),48.); U(d,conic(L-vec3(.2,0,.2),.36,.85),49.); U(d,conic(L-vec3(1.15,0,-.35),.28,.62),50.); U(d,flask(L-vec3(-.6,0,-1.2),.5,.7),51.); U(d,conic(L-vec3(.9,0,-1.9),.33,.8),48.); { vec3 q=L-vec3(.6,0,-3.); U(d,box(q-vec3(0,.36,0),vec3(.72,.03,.2),.02),44.); U(d,box(q-vec3(0,.06,0),vec3(.72,.05,.2),.02),44.); float x=mod(q.x+.12,.24)-.12; U(d,max(cap(vec3(x,q.y,q.z),vec3(0,.14,0),vec3(0,.72,0),.062),abs(q.x)-.62),50.); } }
 // shelf of plants on the left wall
 U(d,box(p-vec3(-10.4,4.6,-3.),vec3(.7,.06,3.4),.03),46.); for(int i=0;i<4;i++){ vec3 q=p-vec3(-10.3,4.66,-5.7+float(i)*1.8); if(length(q)>3.2){ d=min(d,length(q)-1.8); continue; } U(d,cone2(q,vec3(0,.05,0),vec3(0,.42,0),.22,.30),41.); for(int k=0;k<6;k++){ vec3 h=h31(float(i)*9.+float(k)+2.); float dn=float(k)>3.?-.9*h.y:.75+.35*h.y; U(d,puff(q-vec3((h.x-.3)*.75,dn,(h.z-.5)*.8),vec3(.36,.24,.34),5.),21.); } }
 // the instrument on the right: a glass world with things going round it
 vec3 R=p-vec3(7.9,1.87,-2.6); if(length(R-vec3(0,1.4,0))<3.6){ U(d,cyl(R-vec3(0,.10,0),.95,.10,.03),44.); U(d,cyl(R-vec3(0,.26,0),.62,.10,.03),36.); U(d,cone2(R,vec3(0,.3,0),vec3(0,.62,0),.24,.12),36.); vec3 o=R-vec3(0,1.62,0); U(d,sph(o,.40),40.); for(int k=0;k<3;k++){ vec3 e=o; e.xy=rot(float(k)*1.05+.25)*e.xy; e.yz=rot(.45+float(k)*.5)*e.yz; U(d,tor(e,1.02+float(k)*.12,.022),36.); U(d,sph(e-vec3(cos(float(k)*2.2+1.),0,sin(float(k)*2.2+1.))*(1.02+float(k)*.12),.085),18.); } }
 // a small reader and a stack of notebooks
 { vec3 q=p-vec3(6.9,1.87,.6); q.xz=rot(.35)*q.xz; U(d,box(q-vec3(0,.16,0),vec3(.62,.15,.40),.09),45.); U(d,box(q-vec3(0,.33,.05),vec3(.40,.03,.20),.03),52.); q=p-vec3(8.9,1.87,.2); q.xz=rot(-.3)*q.xz; for(int i=0;i<4;i++){ vec3 b=q-vec3(.04*sin(float(i)*3.),.07+float(i)*.13,0); b.xz=rot(float(i)*.23)*b.xz; U(d,box(b,vec3(.46,.055,.33),.02),53.+float(i)*.1); } }
 // lamps hanging
 for(int i=0;i<2;i++){ vec3 q=vec3(ax-5.6,p.y-6.1,p.z+1.8+float(i)*4.); U(d,sph(q,.30),18.); vec3 o=q; o.xy=rot(.45)*o.xy; U(d,tor(o,.56,.018),17.); U(d,max(length(q.xz)-.012,-q.y),35.); } return d; }
vec3 lamps(vec3 p,vec3 n){ vec3 c=vec3(0); if(iLayer==0) return c; for(int i=0;i<4;i++){ vec3 l=vec3((i<2?-5.6:5.6),6.1,-1.8-float(i-(i/2)*2)*4.)-p; c+=pick(vec3(.20,.14,.07),vec3(1.,.68,.38)*.95)*max(dot(n,normalize(l))*.6+.4,0.)/(1.+dot(l,l)*.055); } vec3 l=vec3(7.9,3.5,-2.6)-p; c+=pick(vec3(.05,.10,.09),vec3(.22,.85,.85)*1.1)/(1.+dot(l,l)*.6); l=vec3(-7.6,2.6,-1.)-p; c+=pick(vec3(.0),vec3(.20,.62,.62)*.9)/(1.+dot(l,l)*.7); c+=pick(vec3(.30,.27,.20),vec3(.07,.13,.20))*smoothstep(-2.,-9.,p.z); return c; }
vec4 haze(vec3 p,float t){ if(iLayer==0){ vec3 rd=normalize(p-gRo); vec3 h=dome(normalize(vec3(rd.x,.035,rd.z))); float a=1.-exp(-pow(t/1500.,1.5)); a=max(a,.72*smoothstep(60.,-70.,p.y)*smoothstep(200.,900.,t)); h=mix(h,pick(vec3(.86,.92,.88),h),.5); return vec4(h,clamp(a,0.,.93)); } return vec4(pick(vec3(.92,.95,.90),vec3(.14,.25,.38)),clamp(t*.006,0.,.12)); }
void matl(float m,vec3 p,vec3 n,inout vec3 a,inout vec3 e){
 if(m<1.5){ gRn=normalize(vec3((fbm2(p.xz*.03)-.5)*.05,1.,(fbm2(p.zx*.05)-.5)*.1)); gRefl=.9; a=vec3(0); e=pick(vec3(.30,.62,.65),vec3(.04,.12,.20)); gDir=.02; }
 else if(m<5.5) cityCol(m,p,a,e);
 else if(m<17.5){ a=pick(vec3(.95,.74,.42),vec3(.6,.55,.45)); e=pick(vec3(.15,.09,.02),vec3(.40,.30,.15)); } else if(m<18.5){ a=vec3(1.,.9,.7); e=pick(vec3(.36,.28,.14),vec3(1.,.80,.46)); }
 else if(m<21.5){ float f=billow(p*4.); a=mix(vec3(.24,.52,.42),vec3(.56,.76,.44),smoothstep(.35,.85,f+.3*n.y)); gDir=n2(p.xy*6.)*3.1; }
 else if(m<35.5) a=vec3(.44,.42,.40); else if(m<36.5){ a=vec3(.90,.70,.40); e=pick(vec3(.06,.04,.0),vec3(.10,.09,.05)); }
 else if(m<40.5){ a=pick(vec3(.55,.88,.84),vec3(.5,.8,.8)); e=pick(vec3(.12,.18,.15),vec3(.30,.85,.85)); } else if(m<41.5) a=vec3(.86,.62,.46);
 else if(m<42.5){ gRn=normalize(vec3((n2(p.xz*2.)-.5)*.012,1.,(n2(p.zx*2.)-.5)*.02)); gRefl=.62; a=mix(vec3(.80,.86,.82),vec3(.88,.91,.86),n2(floor(p.xz*.55)*3.7)); vec2 j=abs(fract(p.xz*.55)-.5); a*=1.-.12*smoothstep(.485,.5,max(j.x,j.y)); gDir=.02; }
 else if(m<43.5){ a=pick(vec3(.72,.86,.84),vec3(.34,.48,.56)); gDir=1.57; } else if(m<44.5) a=vec3(.93,.90,.82); else if(m<45.5) a=mix(vec3(.93,.93,.88),vec3(.86,.92,.89),fbm3(p*.8)); else if(m<46.5) a=mix(vec3(.86,.70,.52),vec3(.92,.77,.58),n2(p.xz*vec2(7.,1.)));
 else if(m<47.5){ a=vec3(.76,.86,.84); float z=fract(p.z*.72); a*=1.-.22*smoothstep(.47,.5,abs(z-.5)); if(abs(p.y-1.35)<.03&&abs(z-.5)<.16) a=vec3(.9,.7,.4); }
 else if(m<51.5){ float lv=m<48.5?.32:m<49.5?.30:m<50.5?.42:.45; vec3 k=m<48.5?vec3(.35,.86,.84):m<49.5?vec3(1.,.72,.38):m<50.5?vec3(1.,.58,.52):vec3(.55,.80,.95); float y=p.y-1.87; float liq=1.-smoothstep(lv,lv+.02,y); a=mix(vec3(.86,.94,.93),k,liq*.85); e=mix(vec3(.05),k*pick(vec3(.14),vec3(.60)).x,liq); }
 else if(m<52.5){ a=vec3(.2,.4,.42); e=pick(vec3(.10,.30,.30),vec3(.30,.85,.85)); } else { float i=floor((m-53.)*10.+.5); a=i<.5?vec3(.24,.50,.54):i<1.5?vec3(.86,.60,.36):i<2.5?vec3(.92,.84,.66):vec3(.62,.32,.32); } }
` };

/* A warm room late at night, a round window, a desk. */
SCENES.studio = {
  layers: { far: { id: 0 }, mid: { id: 1 } },
  glsl: `
#define FARD (iLayer==0?2600.:60.)
#define OCC (iLayer==0?16.:.36)
#define SUN_D (iLayer==0?vec3(-.72,.52,.30):vec3(-.22,.50,-.84))
#define SUN_N (iLayer==0?vec3(.45,.62,.25):vec3(-.30,.62,-.72))
${AIR}
const vec3 CT=vec3(-130,-95,-560);
${CITY}${CLOUDS}
vec4 veil(vec3 ro,vec3 rd,float tm){ if(iLayer!=0) return vec4(0); float t=1200.; for(int i=0;i<100;i++){ vec3 p=ro+rd*t+vec3(-100,-40,0); float d=bank(p); if(d<.9){ if(t>tm&&tm<2500.) return vec4(0); vec2 k=vec2(1,-1)*24.; vec3 n=normalize(k.xyy*bank(p+k.xyy)+k.yyx*bank(p+k.yyx)+k.yxy*bank(p+k.yxy)+k.xxx*bank(p+k.xxx)); return vec4(cloudCol(p,n),1.); } t+=d; if(t>2500.) break; } return vec4(0); }
void look(out vec3 ro,out vec3 ta,out float f){ ro=vec3(0,2.62,4.7); ta=vec3(0,2.72,-4); f=1.42; }
bool hasSky(){ return iLayer==0; } vec3 sky(vec3 rd){ return dome(rd); }
const vec3 W=vec3(-.95,3.42,-3.2);
float map(vec3 p){ float d=1e5; if(iLayer==0){ U(d,p.y+105.,1.); if(p.z<-200.) V(d,city(p)); return d; }
 float cut=-3.3-p.z; U(d,max(p.y,cut),54.); { vec3 q=p-W; float r=length(q.xy); float w=max(abs(q.z)-.16,2.25-r); U(d,w,55.); U(d,length(vec2(r-2.28,q.z-.14))-.13,56.); vec2 a=rot(.62)*q.xy; U(d,(length(vec2(length(a*vec2(1,2.4))-2.2,q.z*1.5))-.045)*.45,56.); a=rot(-.62)*q.xy; U(d,(length(vec2(length(a*vec2(1,2.4))-2.2,q.z*1.5))-.045)*.45,56.); U(d,box(q-vec3(0,-2.44,.3),vec3(2.3,.05,.34),.03),56.); }
 float ax=abs(p.x); U(d,max(5.6-ax,cut),55.); U(d,max(5.9-p.y,cut),57.); { float x=mod(p.x+1.1,2.2)-1.1; U(d,max(box(vec3(x,p.y-5.75,0),vec3(.13,.18,1e3),.03),cut),56.); } U(d,box(vec3(0,p.y-.16,p.z+3.0),vec3(1e3,.18,.06),.02),56.);
 // desk
 { vec3 q=p-vec3(-.3,0,-1.05); U(d,box(q-vec3(0,1.36,0),vec3(3.9,.07,1.05),.04),58.); U(d,box(vec3(abs(q.x)-3.3,q.y-.66,q.z),vec3(.42,.66,.86),.04),56.); }
 // lamp
 { vec3 q=p-vec3(2.35,1.43,-1.25); U(d,cyl(q-vec3(0,.04,0),.26,.04,.02),36.); U(d,cap(q,vec3(0,.05,0),vec3(.10,.95,0),.025),36.); U(d,cap(q,vec3(.10,.95,0),vec3(-.38,1.28,.10),.022),36.); vec3 s=q-vec3(-.46,1.20,.12); s.xy=rot(-.45)*s.xy; float k=clamp((s.y+.2)/.42,0.,1.); U(d,max(abs(length(s.xz)-mix(.34,.12,k))-.014,abs(s.y)-.21)*.8,59.); U(d,sph(s-vec3(0,-.10,0),.115),60.); }
 // books, papers, ink, mug
 { vec3 q=p-vec3(-3.45,1.43,-1.25); for(int i=0;i<6;i++){ float f=float(i); vec3 b=q-vec3(.05*sin(f*2.1),.07+f*.135,.03*cos(f*3.)); b.xz=rot((h11(f+2.)-.5)*.5)*b.xz; U(d,box(b,vec3(.50-.03*f,.06,.34),.018),53.+f*.1); } }
 { vec3 q=p-vec3(-.7,1.435,-.55); q.xz=rot(.07)*q.xz; float bend=.10*exp(-abs(q.x)*2.6)*(1.-exp(-abs(q.x)*14.)); U(d,box(q-vec3(0,.03+bend,0),vec3(.78,.022,.46),.012)*.7,61.); U(d,box(q-vec3(0,.0,0),vec3(.84,.018,.50),.012),53.); for(int i=0;i<4;i++){ vec3 s=p-vec3(1.05+.12*float(i),1.436+.008*float(i),-.72+.08*float(i)); s.xz=rot(.25-.23*float(i))*s.xz; U(d,box(s,vec3(.33,.004,.44),.002),61.5); } }
 { vec3 q=p-vec3(.55,1.43,-1.45); U(d,cyl(q-vec3(0,.09,0),.10,.09,.03),62.); U(d,cone2(q,vec3(0,.12,0),vec3(.22,.62,-.05),.012,.03),63.); q=p-vec3(-1.95,1.43,-.75); U(d,max(cyl(q-vec3(0,.14,0),.135,.14,.02),-cyl(q-vec3(0,.2,0),.105,.16,.01)),64.); vec3 h=q-vec3(-.15,.14,0); U(d,length(vec2(length(h.xy)-.075,h.z))-.02,64.); U(d,cyl(q-vec3(0,.21,0),.105,.01,.004),65.); }
 // tall shelf on the right
 { vec3 q=p-vec3(4.55,0,-2.65); U(d,max(box(q-vec3(0,2.55,0),vec3(1.12,2.55,.42),.04),-box(q-vec3(0,2.6,.18),vec3(1.0,2.38,.40),.02)),56.); float s=fract((q.y-.22)/.95)*.95; float ti=floor((q.y-.22)/.95); U(d,max(box(vec3(q.x,abs(fract((q.y-.22)/.95+.5)-.5)*.95,q.z),vec3(1.0,.035,.36),.01),abs(q.y-2.55)-2.4),56.); vec2 c=vec2(q.x*9.,ti); float i=floor(c.x), h=h21(vec2(i,ti)); float keep=step(.16,h21(vec2(floor(q.x*2.2),ti+3.))); float bk=box(vec3((fract(c.x)-.5)/9.,s-.33-.0*h,q.z-.02*h),vec3(.052,.26+.10*h,.22),.01); if(keep>.5&&abs(q.x)<.94&&q.y>.25&&q.y<4.8) U(d,bk*.6,66.); }
 // plants: one hanging, one on the sill, one on the shelf
 for(int i=0;i<3;i++){ vec3 o=i==0?vec3(-4.35,4.35,-2.3):i==1?vec3(1.75,1.13,-2.86):vec3(4.3,5.15,-2.6); float z=i==1?.8:1.; vec3 q=(p-o)/z; if(length(q)>3.4){ d=min(d,(length(q)-1.9)*z); continue; } U(d,cone2(q,vec3(0,.02,0),vec3(0,.34,0),.17,.25)*z,41.); if(i==0) for(int k=0;k<3;k++){ float an=float(k)*2.094; U(d,cap(q,vec3(cos(an)*.24,.34,sin(an)*.24),vec3(0,1.5,0),.01)*z,35.); } for(int k=0;k<9;k++){ vec3 h=h31(float(i)*11.+float(k)+5.); float dn=k>5&&i!=1?-.25-.95*h.y:.55+.30*h.y; vec3 c=vec3((h.x-.5)*(k>5?.75:.62),dn,(h.z-.5)*.6); U(d,puff(q-c,vec3(.25,.18,.24),6.)*z,21.); } }
 // pages pinned to the wall, and a string of small lights
 for(int i=0;i<6;i++){ vec3 h=h31(float(i)+21.); vec3 q=p-vec3(-4.72+mod(float(i),3.)*.62,3.55-floor(float(i)/3.)*.86+(h.x-.5)*.14,-3.02); q.xy=rot((h.y-.5)*.22)*q.xy; U(d,box(q,vec3(.23,.31,.008),.004),67.+float(i)*.1); }
 U(d,hang(p,vec3(-5.6,5.35,-2.9),vec3(5.6,5.35,-2.9),.62,.012),35.); { float x=mod(p.x+.45,.9)-.45; float hx=clamp((floor((p.x+.45)/.9)*.9+5.6)/11.2,0.,1.); U(d,sph(vec3(x,p.y-(5.35-.62*4.*hx*(1.-hx))+.10,p.z+2.9),.062)*.8,18.); }
 return d; }
const vec3 LP=vec3(1.86,2.50,-1.08);
vec3 lamps(vec3 p,vec3 n){ vec3 c=vec3(0); if(iLayer==0) return c; vec3 l=LP-p; float d2=dot(l,l); float up=smoothstep(.45,-.35,(p.y-LP.y)/sqrt(d2)); c+=pick(vec3(.42,.28,.13),vec3(1.,.66,.33)*3.4)*max(dot(n,normalize(l))*.7+.3,0.)*mix(.16,1.,up)/(1.+d2*.42); c+=pick(vec3(.10,.07,.04),vec3(1.,.60,.30)*.42)*smoothstep(3.2,5.6,p.y)*smoothstep(1.5,-3.,p.z)+pick(vec3(0),vec3(.20,.12,.07)); vec3 w=W+vec3(0,0,.4)-p; c+=pick(vec3(.62,.58,.44),vec3(.10,.22,.34))*max(dot(n,normalize(w))*.6+.4,0.)/(1.+dot(w,w)*.13); return c; }
vec4 haze(vec3 p,float t){ if(iLayer==0){ vec3 rd=normalize(p-gRo); vec3 h=dome(normalize(vec3(rd.x,.035,rd.z))); float a=1.-exp(-pow(t/1700.,1.5)); a=max(a,.45*smoothstep(10.,-110.,p.y)); return vec4(h,clamp(a,0.,.93)); } return vec4(0); }
void matl(float m,vec3 p,vec3 n,inout vec3 a,inout vec3 e){ vec3 wood=mix(vec3(.55,.36,.24),vec3(.70,.48,.32),fbm2(vec2(p.x*.6+p.y*3.+p.z*2.,p.z*.4+p.x*6.)*.8));
 if(m<1.5){ gRn=normalize(vec3((fbm2(p.xz*.04)-.5)*.06,1.,(fbm2(p.zx*.07)-.5)*.12)); gRefl=.9; a=vec3(0); e=pick(vec3(.30,.62,.65),vec3(.04,.12,.20)); gDir=.02; } else if(m<5.5) cityCol(m,p,a,e);
 else if(m<18.5&&m>17.5){ a=vec3(1.,.9,.7); e=pick(vec3(.30,.22,.10),vec3(1.,.78,.42)); }
 else if(m<21.5){ float f=billow(p*5.); a=mix(vec3(.24,.48,.36),vec3(.56,.72,.42),smoothstep(.35,.85,f+.3*n.y)); gDir=n2(p.xy*6.)*3.1; }
 else if(m<35.5) a=vec3(.30,.24,.20); else if(m<36.5) a=vec3(.86,.64,.34); else if(m<41.5) a=vec3(.80,.50,.36);
 else if(m<53.95&&m>52.9){ float i=floor((m-53.)*10.+.5); a=i<.5?vec3(.24,.46,.50):i<1.5?vec3(.86,.58,.34):i<2.5?vec3(.90,.80,.60):i<3.5?vec3(.60,.28,.28):i<4.5?vec3(.30,.38,.52):vec3(.48,.60,.42); }
 else if(m<54.5){ a=wood*.9; float x=fract(p.x*1.4); a*=1.-.25*smoothstep(.47,.5,abs(x-.5)); if(length((p.xz-vec2(-.3,1.2))*vec2(.5,1.))<1.7) a=mix(vec3(.24,.46,.48),vec3(.86,.66,.42),step(.86,fract(length((p.xz-vec2(-.3,1.2))*vec2(.5,1.))*2.6))); }
 else if(m<55.5){ a=mix(vec3(.80,.66,.50),vec3(.88,.75,.58),fbm3(p*1.3)); if(p.y<1.5&&p.z<-2.9) { a=wood*1.05; a*=1.-.25*smoothstep(.46,.5,abs(fract(p.x*1.8)-.5)); gDir=1.57; } }
 else if(m<56.5) a=wood; else if(m<57.5) a=vec3(.80,.68,.52); else if(m<58.5){ a=mix(vec3(.62,.40,.26),vec3(.78,.54,.36),fbm2(vec2(p.x*1.2,p.z*9.))); gDir=.03; }
 else if(m<59.5){ a=vec3(.24,.52,.52); e=vec3(.05,.12,.10)*uNight; } else if(m<60.5){ a=vec3(1); e=pick(vec3(.4,.3,.15),vec3(1.,.82,.5)); }
 else if(m<61.8){ a=vec3(.98,.94,.84); float ln=smoothstep(.35,.15,abs(fract(p.z*16.)-.5))*step(.35,n2(vec2(p.x*22.,floor(p.z*16.)))); a=mix(a,vec3(.42,.42,.46),ln*.35*step(.6,n.y)); } else if(m<62.5) a=vec3(.20,.28,.40); else if(m<63.5) a=vec3(.96,.93,.86); else if(m<64.5) a=vec3(.42,.68,.68); else if(m<65.5) a=vec3(.40,.24,.16);
 else if(m<66.5){ vec3 q=p-vec3(4.55,0,-2.65); vec2 i=vec2(floor(q.x*9.),floor((q.y-.22)/.95)); float g=h21(i*1.7+5.); a=g<.2?vec3(.24,.50,.53):g<.4?vec3(.84,.56,.32):g<.58?vec3(.90,.80,.60):g<.74?vec3(.60,.30,.28):g<.88?vec3(.30,.38,.52):vec3(.47,.60,.42); gDir=1.57; }
 else { float i=floor((m-67.)*10.+.5); a=mix(vec3(.97,.92,.80),i==1.||i==4.?vec3(.70,.86,.84):vec3(.97,.86,.72),.5); vec2 q=p.xy*vec2(14.,18.); a=mix(a,vec3(.40,.50,.54),.45*step(.42,fract(q.y))*step(.40,n2(vec2(q.x*1.7,floor(q.y))))*step(.3,fract(q.y*.27))); } }
` };
