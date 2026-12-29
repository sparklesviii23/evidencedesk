/* The painted world behind everything. Two painted layers for each place, by day and by night, brought to life:
   water moves, clouds drift, stars are papers, small drones are agents, and a black cat goes where it likes.
   World.go(place) · World.set({papers, agents, graph, ...}) · World.pulse(kind) · World.sky({hour, weather}) */
const World = (() => {
  const PLACES = {
    observatory: { horizon: .565, water: [.565, 1, 0], sky: [0, .52], sway: [[.80, .52, .30, .12], [.57, .56, .07, .06]], outdoor: true, focus: .56,
      lamps: [[.545, .797, 1], [.598, .664, .8], [.668, .577, .62], [.716, .52, .5], [.605, .492, .4], [.66, .492, .4], [.703, .478, .7], [.735, .475, .7]], orbs: [[.664, .443, .5], [.784, .482, .5], [.372, .335, .35], [.461, .343, .35]],
      cat: { y: .86, from: .62, to: .9, size: .062 }, person: { u: .50, v: .80, size: .125 }, drones: [.12, .14, .62, .42], windows: [[.238, .53], [.295, .50], [.33, .52], [.365, .51], [.413, .44], [.415, .50], [.44, .53], [.475, .52], [.505, .54], [.54, .52]] },
    archive: { horizon: .62, water: [.66, 1, 1], sky: [0, .30], sway: [], outdoor: false, focus: .5, lamps: [[.366, .247, 1.5], [.598, .277, 1.1], [.45, .458, .6], [.527, .487, .45], [.553, .48, .35], [.458, .424, .35]], orbs: [[.5, .55, 1]],
      cat: { y: .93, from: .40, to: .60, size: .085 }, drones: [.26, .12, .48, .40], windows: [] },
    nucleus: { horizon: .58, water: [.58, 1, 0], sky: [0, .55], sway: [], outdoor: true, focus: .5, lamps: [], orbs: [], cat: { y: .638, from: .82, to: .82, size: .066, sit: true }, person: { u: .345, v: .82, size: .12, arms: true }, drones: [.08, .08, .84, .3], windows: [] },
    laboratory: { horizon: .52, water: [2, 2, 0], sky: [.05, .46], sway: [], outdoor: false, focus: .5, lamps: [[.221, .238, 1.3], [.779, .238, 1.3], [.314, .328, .8], [.686, .328, .8]], orbs: [[.859, .471, 1], [.03, .62, .6], [.187, .578, .4]],
      cat: { y: .88, from: .25, to: .78, size: .085 }, drones: [.2, .12, .6, .3], windows: [] },
    studio: { horizon: .9, water: [2, 2, 0], sky: [.22, .5], sway: [], outdoor: false, focus: .5, lamps: [[.63, .52, 2.2]], orbs: [[.216, .265, .35], [.311, .298, .35], [.359, .31, .35], [.406, .315, .35], [.453, .317, .35], [.5, .315, .35], [.547, .314, .35], [.594, .311, .35], [.641, .306, .35]],
      cat: { y: .682, from: .70, to: .70, size: .07, sleep: true }, drones: [.12, .06, .7, .16], windows: [] },
  };
  const A = 16 / 9, still = matchMedia('(prefers-reduced-motion: reduce)');
  let gl, cv, ov, cx, W = 0, H = 0, D = 1, place = null, prev = null, blend = 1, ready = false, quiet = false, night = 0, wantNight = 0, autoTime = true, weather = 'clear', autoWeather = true, wet = 0, mood = { flags: 0, busy: 0 };
  let wish = null, mx = 0, my = 0, px = 0, py = 0, t0 = performance.now(), T = 0, last = 0, raf = 0, step = 0, hush = 0, dim = 0, wantDim = 0;
  let papers = [], stars = { n: 0 }, agents = [], graph = null, drones = new Map(), sparks = [], meteors = [], done = 0, onPick = null, onHover = null, hovered = null, lines = [], tex = {}, progs = {}, quadB, starB, dropB;
  const h1 = n => { let x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); }, clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, t) => a + (b - a) * t, ease = t => t * t * (3 - 2 * t);

  /* ---------------------------------------------------------------- shaders */
  const VS = `#version 300 es
in vec2 p; out vec2 uv; void main(){ uv=vec2(p.x*.5+.5,.5-p.y*.5); gl_Position=vec4(p,0,1); }`;
  const N = `float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}`;
  const FAR = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D d,k; uniform vec4 fit; uniform vec2 par; uniform float t,ng,hz,op,warm; uniform vec3 wa;${N}
vec2 gx,gy; vec3 at(vec2 u){ return mix(textureGrad(d,u,gx,gy).rgb,textureGrad(k,u,gx,gy).rgb,ng); }
void main(){ vec2 u=(uv-.5)*fit.xy+fit.zw+par; gx=dFdx(uv)*fit.xy; gy=dFdy(uv)*fit.xy; vec3 c;
 if(u.y>wa.x&&wa.z<.5){ float z=(u.y-wa.x)/(1.02-wa.x); vec2 w=vec2(u.x*(26.-13.*z),(1./(z*.9+.055))*2.3); float a=n(w+vec2(t*.12,t*.5))-.5,b=n(w*vec2(2.1,1.7)+vec2(-t*.16,t*.7))-.5; vec2 of=vec2(a*.012+b*.006,(a+b)*.007)*smoothstep(.0,.16,z)*(.35+z); of.y=max(of.y,wa.x-u.y+.002); c=at(u+of);
  float gs=n(vec2(u.x*(150.-80.*z),(1./(z*.9+.05))*9.+t*.5)); float g2=n(vec2(u.x*(80.-40.*z)+t*.3,(1./(z*.9+.05))*6.-t*.35)); float sp=smoothstep(.80,.93,gs)*smoothstep(.55,.8,g2)*(1.-z*.55); c+=sp*mix(vec3(1.,.93,.74),vec3(.55,.85,.95),ng)*.55*(.4+.6*smoothstep(.55,.95,dot(c,vec3(.34))/mix(.8,.32,ng))); }
 else { float ph=t*.012; float a=fract(ph),b=fract(ph+.5); float up=smoothstep(wa.x+.02,wa.x-.12,u.y)*(1.-smoothstep(1.5,1.9,wa.x)*.6); vec2 f=vec2(.014,.0)*up*(.5+n(u*vec2(3.,7.))); c=mix(at(u+f*(a-.5)),at(u+f*(b-.5)),abs(a*2.-1.)); }
 float du=1.-abs(ng*2.-1.); c=mix(c,c*vec3(1.10,.90,.86)+vec3(.05,.01,.02),du*.55); c+=warm*vec3(.02,.015,0.); o=vec4(c,1.)*op; }`;
  const MID = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D d,k; uniform vec4 fit,sw[4]; uniform vec2 par; uniform float t,ng,op; uniform vec3 wa;${N}
void main(){ vec2 u=(uv-.5)*fit.xy+fit.zw+par; vec2 q=u; for(int i=0;i<4;i++){ vec2 e=(u-sw[i].xy)/max(sw[i].zw,.001); float m=smoothstep(1.,.3,length(e)); q+=m*vec2(n(vec2(u.x*9.+t*.55,u.y*7.))-.5,(n(u*22.+t*.8)-.5)*.4)*.0055; }
 if(wa.z>.5&&u.y>wa.x){ float z=(u.y-wa.x)/(1.-wa.x), side=abs(u.x-.5); float m=smoothstep(.055+.115*z,.075+.125*z,side)*smoothstep(.30+.55*z,.24+.5*z,side); q+=m*vec2(n(vec2(u.x*30.,1./(z+.12)*6.+t*.5))-.5,0.)*.010*(.3+z); }
 vec4 a=texture(d,q),b=texture(k,q); a.rgb*=a.a; b.rgb*=b.a; vec4 c=mix(a,b,ng); float du=1.-abs(ng*2.-1.); c.rgb=mix(c.rgb,c.rgb*vec3(1.10,.90,.86),du*.5); o=c*op; }`;
  // painted dissolve: the new picture arrives in brush strokes
  const SHOW = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D a,b; uniform float m,dm; uniform vec2 r;${N}
void main(){ vec2 u=vec2(uv.x,1.-uv.y); vec4 x=texture(b,u); if(m<1.){ vec2 p=uv*r/900.; float s=n(vec2(dot(p,vec2(.9,.44))*2.2,dot(p,vec2(-.44,.9))*17.))*.55+n(p*3.2)*.45; s=mix(s,1.-distance(uv,vec2(.5,.55)),.45); float e=smoothstep(s-.14,s+.05,m*1.32-.14+.0); x=mix(texture(a,u),x,e); }
 vec2 v=uv-.5; x.rgb*=1.-dot(v,v)*.32; x.rgb=mix(x.rgb,x.rgb*.55+vec3(.02,.03,.05),dm); o=vec4(x.rgb,1.); }`;
  const STAR_V = `#version 300 es
in vec4 s; in vec2 e; uniform vec4 fit; uniform vec2 par,res; uniform float t,ng,dpr; uniform sampler2D k; out float a; out float hue;
void main(){ vec2 u=(s.xy-fit.zw-par)/fit.xy+.5; vec3 b=textureLod(k,s.xy,0.).rgb; float open=1.-smoothstep(.30,.52,dot(b,vec3(.3,.5,.2))*1.25); float age=max(t-e.x,0.); float born=e.x>0.?exp(-age*.55)*3.:0.; float tw=.72+.28*sin(t*(1.1+s.w*2.3)+s.w*40.); a=(open*tw*(.35+.65*s.z)*smoothstep(.25,.8,ng)+min(born,1.))*(e.y>.5?1.:.85); hue=s.w; gl_PointSize=(1.6+2.9*s.z*s.z+(e.y>.5?2.6:0.)+born*7.)*dpr*2.2; gl_Position=vec4(u.x*2.-1.,1.-u.y*2.,0,1); }`;
  const STAR_F = `#version 300 es
precision highp float; in float a; in float hue; out vec4 o; void main(){ vec2 q=gl_PointCoord*2.-1.; float r=length(q); float c=exp(-r*r*9.)+.35*exp(-r*r*2.6)*(1.-smoothstep(.8,1.,r))+.25*max(0.,1.-abs(q.x)*9.)*max(0.,1.-abs(q.y)*1.2)+.25*max(0.,1.-abs(q.y)*9.)*max(0.,1.-abs(q.x)*1.2); vec3 k=mix(vec3(1.,.86,.62),mix(vec3(1.),vec3(.62,.92,1.),smoothstep(.5,.9,hue)),smoothstep(.1,.4,hue)); o=vec4(k*c*a,0.); }`;
  const DROP_V = `#version 300 es
in vec4 s; uniform vec2 res; uniform float t,kind,amt,dpr,asp; out float a; out vec2 dir; out float kd; out float sd;
void main(){ float z=.35+.65*s.z; vec2 p; kd=kind; sd=s.w; dir=vec2(0); float sz=1.;
 if(kind<.5){ p=vec2(fract(s.x+t*.035*z),fract(s.y+t*(1.15+.5*s.w)*z)); p.x-=(p.y-.5)*.07; sz=26.*z; a=.34*z; }
 else if(kind<1.5){ p=vec2(fract(s.x+.018*sin(t*.5+s.w*30.)+t*.006),fract(s.y+t*.055*z)); sz=6.5*z; a=.85*z; }
 else if(kind<2.5){ p=vec2(fract(s.x+t*.045*z+.02*sin(t*.8+s.w*20.)),fract(s.y+t*.030*z+.02*sin(t*1.3+s.w*9.))); sz=9.*z; a=.9; }
 else { p=vec2(fract(s.x+.03*sin(t*.13+s.w*50.)+t*.002),fract(s.y-t*.006*z+.02*sin(t*.21+s.w*31.))); sz=5.*z; a=.5*(.5+.5*sin(t*.9+s.w*60.)); }
 a*=step(s.w,amt); gl_PointSize=sz*dpr; gl_Position=vec4(p.x*2.-1.,1.-p.y*2.,0,1); }`;
  const DROP_F = `#version 300 es
precision highp float; in float a; in float kd; in float sd; out vec4 o; uniform float ng,t; void main(){ vec2 q=gl_PointCoord*2.-1.; float c; vec3 k;
 if(kd<.5){ c=smoothstep(.075,.0,abs(q.x-q.y*-.07))*smoothstep(1.,.2,abs(q.y)); k=mix(vec3(.86,.94,.96),vec3(.55,.72,.9),ng); o=vec4(k*c*a,c*a*.5); }
 else if(kd<1.5){ c=smoothstep(1.,.35,length(q)); k=mix(vec3(1.),vec3(.75,.86,1.),ng); o=vec4(k,1.)*c*a; }
 else if(kd<2.5){ float an=t*(1.+sd*2.)+sd*30.; q=mat2(cos(an),-sin(an),sin(an),cos(an))*q; q.y*=1.7+.9*sin(t*2.+sd*20.); c=smoothstep(1.,.75,length(q)+.25*q.x); k=mix(mix(vec3(1.,.86,.80),vec3(1.,.95,.86),sd),vec3(.55,.65,.85),ng*.55); o=vec4(k,1.)*c*a; }
 else { c=exp(-dot(q,q)*4.); k=mix(vec3(1.,.93,.72),vec3(1.,.86,.5),ng); o=vec4(k*c*a,0.); } }`;

  function prog(name, vs, fs, attrs) {
    if (progs[name]) return progs[name];
    const p = gl.createProgram();
    for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(name + ' ' + gl.getShaderInfoLog(o)); gl.attachShader(p, o); }
    attrs.forEach((a, i) => gl.bindAttribLocation(p, i, a)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(name + ' link'); p.u = {}; return progs[name] = p;
  }
  function use(p, u) { gl.useProgram(p); let k = 0; for (const n in u) { const l = n in p.u ? p.u[n] : p.u[n] = gl.getUniformLocation(p, n), v = u[n]; if (!l) continue; if (v instanceof WebGLTexture) { gl.activeTexture(gl.TEXTURE0 + k); gl.bindTexture(gl.TEXTURE_2D, v); gl.uniform1i(l, k++); } else if (typeof v === 'number') gl.uniform1f(l, v); else if (v.length === 16) gl.uniform4fv(l, v); else gl['uniform' + v.length + 'fv'](l, v); } }
  const quad = () => { gl.bindBuffer(gl.ARRAY_BUFFER, quadB); gl.enableVertexAttribArray(0); gl.disableVertexAttribArray(1); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); };

  /* ------------------------------------------------------- paintings, loaded when first needed */
  const src = (p, l, k) => `${World.art || '/static/art/'}${p}-${l}-${k}.webp`;
  function load(p, l, k) {
    const key = p + l + k; if (tex[key]) return tex[key].wait;
    const e = tex[key] = { t: null, used: T }; return e.wait = (async () => {
      const r = await fetch(src(p, l, k)); if (!r.ok) throw Error('no painting ' + key); const im = await createImageBitmap(await r.blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
      const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im); gl.generateMipmap(gl.TEXTURE_2D);
      for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b); im.close(); e.t = t; })();
  }
  const need = p => Promise.all(['far', 'mid'].flatMap(l => ['day', 'night'].map(k => load(p, l, k))));
  function drop() { for (const k in tex) if (k[0] !== '_' && tex[k].t && !k.startsWith(place) && !(prev && k.startsWith(prev))) { gl.deleteTexture(tex[k].t); delete tex[k]; } }

  /* ------------------------------------------------------------ geometry */
  const OVER = .955;
  function fit(p, z = 1) { const a = W / H, s = a > A ? [1, A / a] : [a / A, 1]; const f = PLACES[p].focus, w = s[0] * OVER / z, h = s[1] * OVER / z; return [w, h, clamp(mix(.5, f, 1 - s[0]), w / 2 + .012, 1 - w / 2 - .012), clamp(.5, h / 2, 1 - h / 2)]; }
  const parF = () => [px * .0045, py * .003], parM = () => [px * .0125, py * .007];
  function at(u, v, near = 1) { const f = fit(place), p = near ? parM() : parF(); return [((u - f[2] - p[0]) / f[0] + .5) * W, ((v - f[3] - p[1]) / f[1] + .5) * H]; }
  const unit = () => H / fit(place)[1];

  function resize() {
    D = Math.min(devicePixelRatio || 1, 1.5, 2400 / innerWidth); W = innerWidth; H = innerHeight;
    for (const c of [cv, ov]) { c.width = Math.round(W * D); c.height = Math.round(H * D); }
    if (gl) for (const k of ['A', 'B']) { if (tex['_' + k]) { gl.deleteTexture(tex['_' + k].t); gl.deleteFramebuffer(tex['_' + k].f); }
      const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, cv.width, cv.height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
      const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0); tex['_' + k] = { t, f, wait: Promise.resolve() }; }
    kick();
  }

  /* ---------------------------------------------------------------- stars */
  let spot = new Map(), figures = [];
  function starPos(id) { const q = spot.get(id); if (q) return q; const a = h1(id * 1.37), b = h1(id * 2.91 + 7), c = h1(id * .73 + 3); return [.02 + a * .96, .012 + Math.pow(b, 1.25) * .48, c, h1(id * 5.1)]; }
  // the studies behind one claim stand together in the sky and make one figure
  function gather() {
    const old = spot; spot = new Map(); figures = []; if (!graph) return old.size > 0; const by = new Map(); for (const l of graph.links) if (l.how !== 'context') (by.get(l.c) || by.set(l.c, new Set()).get(l.c)).add(l.r);
    graph.claims.slice(0, 60).forEach((c, i) => { const ids = [...(by.get(c.id) || [])].filter(r => !spot.has(r)).slice(0, 9); if (ids.length < 2) return; const u = .07 + (((i + .5) * .618034) % 1) * .86, v = .05 + ((i * .754878 + .3) % 1) * .27;
      let ps = ids.map((r, k) => { const a = h1(r * 1.7) * .9 + k * 6.2832 / ids.length, d = .016 + .03 * h1(r * 3.3); const q = [u + Math.cos(a) * d, Math.max(.012, v + Math.sin(a) * d * 1.5), .55 + .45 * h1(r * .73), h1(r * 5.1)]; spot.set(r, q); return q; });
      const path = [ps.shift()]; while (ps.length) { const l = path[path.length - 1]; ps.sort((a, b) => Math.hypot(a[0] - l[0], (a[1] - l[1]) * .56) - Math.hypot(b[0] - l[0], (b[1] - l[1]) * .56)); path.push(ps.shift()); } figures.push({ path, id: c.id }); });
    return true;
  }
  function setPapers(list, news = []) {
    const seen = new Set(papers.map(p => p.id)), first = !papers.length; papers = list; const nw = new Set(news); const d = new Float32Array(Math.min(list.length, 9000) * 6 + 240 * 6); let i = 0;
    for (const p of list.slice(0, 9000)) { const s = starPos(p.id); const born = (!first && !seen.has(p.id)) || nw.has(p.id) ? T + h1(p.id) * 2.5 : -1; if (born < 0 && p.born > T - 12) d[i + 4] = p.born; else { d[i + 4] = born; if (born > 0) p.born = born; } d[i] = s[0]; d[i + 1] = s[1]; d[i + 2] = p.used ? .8 + .2 * s[2] : s[2] * .75; d[i + 3] = s[3]; d[i + 5] = p.used ? 1 : 0; i += 6; }
    for (let k = 0; k < 240; k++) { const s = starPos(k + 90001); d[i] = s[0]; d[i + 1] = s[1]; d[i + 2] = s[2] * .35; d[i + 3] = s[3]; d[i + 4] = -1; i += 6; } // a sky is never quite empty
    stars.n = i / 6; if (gl) { gl.bindBuffer(gl.ARRAY_BUFFER, starB); gl.bufferData(gl.ARRAY_BUFFER, d, gl.DYNAMIC_DRAW); } kick();
  }

  /* ------------------------------------------------------------- painting a place */
  function paint(p, target) {
    const P = PLACES[p], f = fit(p), g = (l, k) => tex[p + l + k]?.t; gl.bindFramebuffer(gl.FRAMEBUFFER, target); gl.viewport(0, 0, cv.width, cv.height); gl.disable(gl.BLEND);
    if (!g('far', 'day') || !g('far', 'night')) { gl.clearColor(.1, .2, .3, 1); gl.clear(gl.COLOR_BUFFER_BIT); return; }
    const ng = ease(night), inside = !P.outdoor;
    use(prog('far', VS, FAR, ['p']), { d: g('far', 'day'), k: g('far', 'night'), fit: f, par: parF(), t: T, ng, hz: P.horizon, wa: P.water[2] ? [2, 2, 0] : P.water, op: 1, warm: 0 }); quad();
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    if (stars.n && (ng > .2 || papers.some(q => q.born > T - 9))) { use(prog('star', STAR_V, STAR_F, ['s', 'e']), { fit: f, par: parF(), res: [W, H], t: T, ng: ng * (1 - wet * .6), dpr: D, k: g('far', 'night') }); gl.bindBuffer(gl.ARRAY_BUFFER, starB); gl.enableVertexAttribArray(0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 24, 0); gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 24, 16); gl.drawArrays(gl.POINTS, 0, stars.n); }
    if (inside) fall(ng);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); const sw = new Float32Array(16); P.sway.forEach((s, i) => sw.set(s, i * 4));
    if (g('mid', 'day') && g('mid', 'night')) { use(prog('mid', VS, MID, ['p']), { d: g('mid', 'day'), k: g('mid', 'night'), fit: f, par: parM(), t: T, ng, sw, wa: P.water, op: 1 }); quad(); }
    if (!inside) fall(ng); drops(3, inside ? .55 : .35, ng);
  }
  const KIND = { rain: 0, snow: 1, breeze: 2 };
  function drops(kind, amt, ng) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); use(prog('drop', DROP_V, DROP_F, ['s']), { res: [W, H], t: T, kind, amt, dpr: D, asp: W / H, ng }); gl.bindBuffer(gl.ARRAY_BUFFER, dropB); gl.enableVertexAttribArray(0); gl.disableVertexAttribArray(1); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0); gl.drawArrays(gl.POINTS, 0, kind === 3 ? 90 : kind === 2 ? 70 : 700); }
  let falling = null; function fall(ng) { if (wet > .01 && falling) drops(KIND[falling], wet, ng); }

  /* -------------------------------------------------- things drawn by hand, twelve pictures a second */
  const GLOW = {}; function glow(c) { if (GLOW[c]) return GLOW[c]; const g = document.createElement('canvas'); g.width = g.height = 128; const x = g.getContext('2d'), r = x.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, `rgba(${c},1)`); r.addColorStop(.18, `rgba(${c},.55)`); r.addColorStop(.45, `rgba(${c},.16)`); r.addColorStop(1, `rgba(${c},0)`); x.fillStyle = r; x.fillRect(0, 0, 128, 128); return GLOW[c] = g; }
  const lamp = (x, y, r, c, a) => { cx.globalAlpha = a; cx.drawImage(glow(c), x - r, y - r, r * 2, r * 2); cx.globalAlpha = 1; };
  const WARM = '255,196,112', TEAL = '120,232,232', ROSE = '255,150,140', PALE = '255,240,214';
  const tone = (d, n) => { const m = ease(night), p = s => s.split(',').map(Number), a = p(d), b = p(n); return `rgb(${a.map((x, i) => Math.round(mix(x, b[i], m))).join()})`; };

  function cat(c, k) { // a small black cat: walks, sits, sleeps
    const s = unit() * c.size, f = step; let x = c.from, sit = c.sit, dirn = 1, walk = 0;
    if (!c.sit && !c.sleep) { const span = c.to - c.from, per = 46, q = ((T + h1(k) * 40) % (per * 2)) / per, leg = q < 1 ? q : 2 - q; dirn = q < 1 ? 1 : -1; const m = clamp((leg - .18) / .64); x = mix(c.from, c.to, m); sit = m === 0 || m === 1; walk = sit ? 0 : 1; }
    const [X, Y] = at(x, c.y); cx.save(); cx.translate(X, Y); cx.scale(s / 100 * dirn, s / 100); const ink = tone('40,38,46', '16,18,28'), rim = tone('92,86,92', '70,92,120'); cx.fillStyle = ink; cx.strokeStyle = ink; cx.lineCap = cx.lineJoin = 'round';
    cx.globalAlpha = .22; cx.beginPath(); cx.ellipse(0, 1, c.sleep ? 46 : 34, 5, 0, 0, 7); cx.fill(); cx.globalAlpha = 1; const br = Math.sin(f * .16);
    if (c.sleep) { cx.beginPath(); cx.ellipse(0, -15 - br * .5, 42, 17 + br * .6, 0, 0, 7); cx.fill(); cx.beginPath(); cx.arc(-30, -14, 14, 0, 7); cx.fill(); cx.beginPath(); cx.moveTo(-41, -21); cx.lineTo(-39, -34 - (f % 90 < 3 ? 3 : 0)); cx.lineTo(-30, -26); cx.moveTo(-28, -26); cx.lineTo(-20, -34); cx.lineTo(-18, -21); cx.fill(); cx.lineWidth = 8; cx.beginPath(); cx.moveTo(38, -10); cx.quadraticCurveTo(20, 2, -12, -3); cx.stroke(); cx.strokeStyle = rim; cx.lineWidth = 1.6; cx.beginPath(); cx.ellipse(2, -16, 38, 15, 0, 3.6, 5.6); cx.stroke(); cx.beginPath(); cx.moveTo(-37, -13); cx.quadraticCurveTo(-34, -10, -31, -13); cx.stroke(); }
    else if (sit) { const tl = Math.sin(f * .21) * 9; cx.lineWidth = 7; cx.beginPath(); cx.moveTo(-14, -6); cx.quadraticCurveTo(-40, -2, -40 + tl * .4, -20 - tl); cx.stroke(); cx.beginPath(); cx.moveTo(-20, 0); cx.quadraticCurveTo(-26, -38, -3, -56); cx.lineTo(12, -54); cx.quadraticCurveTo(17, -30, 16, 0); cx.fill(); cx.beginPath(); cx.arc(7, -64, 14.5, 0, 7); cx.fill(); cx.beginPath(); cx.moveTo(-6, -69); cx.lineTo(-5, -87); cx.lineTo(6, -77); cx.moveTo(8, -77); cx.lineTo(18, -87); cx.lineTo(20, -68); cx.fill(); cx.strokeStyle = rim; cx.lineWidth = 1.8; cx.beginPath(); cx.moveTo(-21, -14); cx.quadraticCurveTo(-21, -40, -5, -54); cx.stroke(); if (f % 70 > 3) { cx.fillStyle = tone('240,206,110', '255,226,130'); for (const e of [5, 15]) { cx.beginPath(); cx.ellipse(e, -65, 2.1, 2.9, 0, 0, 7); cx.fill(); } } }
    else { const w = f * .9, bob = Math.sin(w * 2) * 1.2; cx.lineWidth = 7.5; for (const [lx, ph] of [[-24, 0], [-18, 3.1], [16, 1.6], [22, 4.7]]) { const a = Math.sin(w + ph), up = Math.max(0, Math.cos(w + ph)) * 5; cx.beginPath(); cx.moveTo(lx, -24 + bob); cx.quadraticCurveTo(lx + a * 4 - 3, -13, lx + a * 11, -3 - up); cx.stroke(); } cx.beginPath(); cx.ellipse(-1, -31 + bob, 32, 12.5, -.04, 0, 7); cx.fill(); cx.lineWidth = 6.5; cx.beginPath(); cx.moveTo(-29, -35 + bob); cx.quadraticCurveTo(-46, -42, -46 + Math.sin(w * .5) * 5, -64); cx.stroke(); cx.beginPath(); cx.arc(33, -45 + bob, 12.5, 0, 7); cx.fill(); cx.beginPath(); cx.moveTo(22, -50 + bob); cx.lineTo(24, -66 + bob); cx.lineTo(33, -56 + bob); cx.moveTo(34, -56 + bob); cx.lineTo(42, -65 + bob); cx.lineTo(44, -48 + bob); cx.fill(); cx.strokeStyle = rim; cx.lineWidth = 1.7; cx.beginPath(); cx.moveTo(-26, -41 + bob); cx.quadraticCurveTo(0, -47 + bob, 22, -42 + bob); cx.stroke(); cx.fillStyle = tone('240,206,110', '255,226,130'); cx.beginPath(); cx.ellipse(38, -46 + bob, 1.9, 2.6, 0, 0, 7); cx.fill(); }
    cx.restore();
  }
  function person(c) { // someone looking out, coat and scarf in the wind
    const s = unit() * c.size, [X, Y] = at(c.u, c.v), f = step, w = Math.sin(f * .33), w2 = Math.sin(f * .33 + 1.3), w3 = Math.sin(f * .21 + .4), up = c.arms ? ease(clamp(.5 + 1.3 * Math.sin(T * .16))) : 0;
    cx.save(); cx.translate(X, Y); cx.scale(s / 200, s / 200); cx.lineCap = cx.lineJoin = 'round'; const coat = tone('236,214,176', '96,116,150'), shade = tone('196,164,132', '58,76,110'), hair = tone('70,52,52', '26,30,46'), scarf = tone('206,98,78', '150,92,104'), leg = tone('74,84,98', '34,44,66'), skin = tone('232,184,150', '128,122,142');
    cx.globalAlpha = .2; cx.fillStyle = '#123'; cx.beginPath(); cx.ellipse(6, 0, 42, 6, 0, 0, 7); cx.fill(); cx.globalAlpha = 1;
    cx.strokeStyle = leg; cx.lineWidth = 13; cx.beginPath(); cx.moveTo(-9, -66); cx.lineTo(-11, -5); cx.moveTo(10, -66); cx.lineTo(12, -5); cx.stroke(); cx.strokeStyle = tone('92,62,50', '36,34,48'); cx.lineWidth = 14; cx.beginPath(); cx.moveTo(-11, -9); cx.lineTo(-13, -3); cx.moveTo(12, -9); cx.lineTo(14, -3); cx.stroke();
    cx.strokeStyle = shade; cx.lineWidth = 15; const ay = mix(-84, -146 + w3 * 3, up), ax = mix(27, 72, up); cx.beginPath(); cx.moveTo(-17, -138); cx.quadraticCurveTo(-28 - up * 14, -116 - up * 26, -ax, ay); cx.moveTo(17, -138); cx.quadraticCurveTo(28 + up * 14, -116 - up * 26, ax, ay); cx.stroke(); cx.fillStyle = skin; for (const q of [-1, 1]) { cx.beginPath(); cx.arc(q * (ax + 5 * up), ay + 5 * (1 - up), 6.4, 0, 7); cx.fill(); }
    cx.fillStyle = coat; cx.beginPath(); cx.moveTo(-20, -148); cx.quadraticCurveTo(0, -158, 20, -148); cx.quadraticCurveTo(24, -110, 27 + w * 2, -62); cx.quadraticCurveTo(38 + w * 9, -50, 46 + w * 12, -38 + w2 * 6); cx.quadraticCurveTo(22 + w * 6, -36 + w2 * 3, 4, -42); cx.quadraticCurveTo(-14, -36, -28 + w * 3, -42 + w2 * 2); cx.quadraticCurveTo(-26, -104, -20, -148); cx.fill();
    cx.strokeStyle = shade; cx.lineWidth = 2.6; cx.beginPath(); cx.moveTo(1, -104); cx.quadraticCurveTo(4 + w, -70, 5 + w * 3, -43); cx.moveTo(-14, -98); cx.lineTo(-17, -62); cx.moveTo(15, -98); cx.quadraticCurveTo(20, -74, 27 + w * 4, -52); cx.moveTo(-21, -108); cx.quadraticCurveTo(0, -103, 22, -108); cx.stroke();
    cx.strokeStyle = scarf; cx.lineWidth = 11; cx.beginPath(); cx.moveTo(-12, -156); cx.quadraticCurveTo(0, -150, 13, -156); cx.stroke(); cx.lineWidth = 9; cx.beginPath(); cx.moveTo(12, -155); cx.bezierCurveTo(34, -160 + w * 6, 46, -142 + w2 * 9, 70 + w * 3, -152 + w3 * 12); cx.stroke();
    cx.fillStyle = hair; cx.beginPath(); cx.arc(0, -176, 18.5, 0, 7); cx.fill(); cx.beginPath(); cx.moveTo(-18, -180); cx.quadraticCurveTo(-22, -158, -11, -156); cx.lineTo(12, -156); cx.quadraticCurveTo(26 + w * 4, -160 + w2 * 3, 32 + w * 7, -170 + w2 * 5); cx.quadraticCurveTo(24, -172, 18, -182); cx.fill(); cx.beginPath(); cx.moveTo(8, -193); cx.quadraticCurveTo(24 + w * 3, -196, 31 + w * 5, -186 + w2 * 3); cx.quadraticCurveTo(20, -186, 12, -182); cx.fill(); cx.strokeStyle = tone('150,112,92', '88,112,146'); cx.lineWidth = 2; cx.beginPath(); cx.arc(-1, -177, 15, 3.6, 5.1); cx.stroke();
    cx.restore();
  }
  function drone(d, i) { // one small light for each agent at work
    const P = PLACES[place].drones, s = unit() * .036; const nx = P[0] + P[2] * h1(d.id * 3.3 + Math.floor(d.leg)), ny = P[1] + P[3] * h1(d.id * 7.7 + Math.floor(d.leg)); d.u = d.u === undefined ? (h1(d.id) > .5 ? 1.08 : -.08) : mix(d.u, nx, .012); d.v = d.v === undefined ? .2 : mix(d.v, ny, .012); d.leg += .0011;
    const [X, Y0] = at(d.u, d.v), Y = Y0 + Math.sin(T * 1.4 + i) * 4; d.x = X; d.y = Y; const busy = d.busy > T, c = ['120,232,232', '255,196,112', '255,150,140', '190,170,255', '160,230,150'][d.id % 5]; cx.save(); cx.globalCompositeOperation = 'lighter'; lamp(X, Y, s * (busy ? 2.7 : 1.9) * (1 + .1 * Math.sin(T * 5 + i)), c, mix(.34, .62, night)); cx.restore();
    cx.save(); cx.translate(X, Y); cx.rotate((nx - d.u) * .9); cx.scale(s / 40, s / 40); const body = tone('250,240,222', '150,168,192'), dark = tone('120,142,150', '66,84,112'); cx.strokeStyle = tone('206,160,90', '140,220,222'); cx.lineWidth = 2; cx.beginPath(); cx.ellipse(0, 0, 25, 7.5, Math.sin(T * .7 + i) * .3, 0, 7); cx.stroke(); cx.fillStyle = body; cx.beginPath(); cx.arc(0, 0, 13, 0, 7); cx.fill(); cx.fillStyle = dark; cx.beginPath(); cx.arc(0, 0, 13, .25, 2.9); cx.fill(); cx.fillStyle = `rgb(${c})`; cx.beginPath(); cx.arc(2, -1, 5, 0, 7); cx.fill(); cx.fillStyle = '#fff'; cx.beginPath(); cx.arc(3.6, -2.8, 1.6, 0, 7); cx.fill(); cx.strokeStyle = dark; cx.lineWidth = 1.6; cx.beginPath(); cx.moveTo(0, -13); cx.lineTo(0, -19); cx.stroke(); cx.fillStyle = body; cx.beginPath(); cx.ellipse(0, -20, 12 * Math.abs(Math.cos(step * 1.3)) + 2, 1.7, 0, 0, 7); cx.fill(); cx.restore();
  }

  /* the atom: claims are the core, papers go round it, links are the evidence. Certain claims sit deeper and burn brighter */
  const CERT = { high: 1, moderate: .78, low: .55, 'very low': .38 }, HUE = { supports: '132,232,214', partly: '255,214,130', against: '255,138,122', context: '190,205,230' };
  function layoutGraph() {
    if (!graph || graph.done) return; graph.done = true; const c = graph.claims, n = c.length; c.forEach((q, i) => { const a = i * 2.39996, r = n < 2 ? 0 : .32 * Math.sqrt((i + .5) / n) * (1.3 - .5 * (CERT[q.certainty] || .3)); const z = 1 - 2 * (i + .5) / n; q.p = [Math.cos(a) * r, z * .22, Math.sin(a) * r]; });
    const by = new Map(); graph.links.forEach(l => { (by.get(l.r) || by.set(l.r, []).get(l.r)).push(l); }); const ps = graph.papers; const rings = Math.min(4, Math.max(1, Math.ceil(ps.length / 14)));
    ps.forEach((q, i) => { q.links = by.get(q.id) || []; q.ring = i % rings; q.k = Math.floor(i / rings) / Math.ceil(ps.length / rings) * 6.283 + q.ring * .7; }); graph.byC = new Map(c.map(q => [q.id, q])); graph.byP = new Map(ps.map(q => [q.id, q])); graph.rings = rings;
  }
  function atom() {
    if (!graph) return; layoutGraph(); const [X, Y] = at(.5, .335, 0), R = Math.min(unit() * .30, W * .36), sp = quiet ? 0 : T * .05, ca = Math.cos(sp * .7 + px * .15), sa = Math.sin(sp * .7 + px * .15); const flat = p => { const x = p[0] * ca - p[2] * sa, z = p[0] * sa + p[2] * ca; const y = p[1] * .94 - z * .24; const k = 1 / (1 + z * .28); return [X + x * R * k, Y + y * R * k, k, z]; };
    const orb = (ring, a) => { const r = .72 + ring * .13, til = [.5, -.62, .12, 1.15][ring], ro = ring * 1.1; const x = Math.cos(a) * r, z = Math.sin(a) * r; const y = z * Math.sin(til), zz = z * Math.cos(til); return [x * Math.cos(ro) - y * Math.sin(ro) * .5, x * Math.sin(ro) * .55 + y, zz]; };
    cx.save(); cx.globalCompositeOperation = 'lighter'; const lit = mix(.55, 1, night); lamp(X, Y, R * 1.05, night > .5 ? '90,200,210' : '255,214,150', .30 * lit); lamp(X, Y, R * .5, PALE, .30 * lit); cx.globalCompositeOperation = 'source-over'; cx.lineWidth = 1.1;
    for (let r = 0; r < graph.rings; r++) { cx.strokeStyle = tone('178,128,66', '128,226,230'); cx.globalAlpha = .42; cx.beginPath(); for (let i = 0; i <= 90; i++) { const q = flat(orb(r, i / 90 * 6.283)); i ? cx.lineTo(q[0], q[1]) : cx.moveTo(q[0], q[1]); } cx.stroke(); }
    for (const q of graph.claims) q.s = flat(q.p); for (const q of graph.papers) q.s = flat(orb(q.ring, q.k + sp * (1.5 - q.ring * .22) * (q.ring % 2 ? -1 : 1)));
    const pick_ = hovered?.kind ? hovered : graph.focus; const many = pick_?.kind === 'claims' ? new Set(pick_.ids) : null, on = (c, p) => !pick_ || (many ? many.has(c) : pick_.kind === 'claim' ? pick_.id === c : pick_.id === p);
    for (const q of graph.papers) for (const l of q.links) { const c = graph.byC.get(l.c); if (!c) continue; const o = on(l.c, q.id); cx.globalAlpha = (pick_ ? (o ? .9 : .05) : .26) * mix(1, .85, night); cx.strokeStyle = `rgb(${night > .5 ? HUE[l.how] || HUE.context : { supports: '38,128,122', partly: '176,118,34', against: '190,70,54', context: '110,122,140' }[l.how] || '110,122,140'})`; cx.lineWidth = o && pick_ ? 1.8 : 1; cx.beginPath(); cx.moveTo(c.s[0], c.s[1]); cx.quadraticCurveTo(mix(c.s[0], q.s[0], .5) + (q.s[1] - c.s[1]) * .10, mix(c.s[1], q.s[1], .5) - (q.s[0] - c.s[0]) * .10, q.s[0], q.s[1]); cx.stroke(); }
    const all = [...graph.papers.map(q => [q, 0]), ...graph.claims.map(q => [q, 1])].sort((a, b) => b[0].s[3] - a[0].s[3]); const sc = R / 270;
    for (const [q, isC] of all) { const dimmed = many ? !(isC ? many.has(q.id) : q.links.some(l => many.has(l.c))) : pick_ && !(pick_.id === q.id && (pick_.kind === 'claim') === !!isC) && !(isC ? graph.byP.get(pick_.kind === 'paper' ? pick_.id : -1)?.links.some(l => l.c === q.id) : pick_.kind === 'claim' && q.links.some(l => l.c === pick_.id)); cx.globalAlpha = dimmed ? .22 : 1; const k = q.s[2]; if (isC) { const g = CERT[q.certainty] || .3, r = (9 + 9 * g) * k * sc; cx.globalCompositeOperation = 'lighter'; lamp(q.s[0], q.s[1], r * 3.4, q.status === 'approved' ? '255,206,120' : TEAL, (dimmed ? .1 : .55) * mix(.65, 1, night)); cx.globalCompositeOperation = 'source-over'; cx.globalAlpha = dimmed ? .3 : 1; const c = q.status === 'approved' ? tone('240,176,84', '255,214,140') : tone('70,158,160', '140,232,230'); cx.fillStyle = c; cx.beginPath(); cx.arc(q.s[0], q.s[1], r, 0, 7); cx.fill(); cx.fillStyle = 'rgba(255,255,255,.55)'; cx.beginPath(); cx.ellipse(q.s[0] - r * .32, q.s[1] - r * .36, r * .34, r * .22, -.6, 0, 7); cx.fill(); q.r = r; }
      else { const r = 5.4 * k * sc, c = { low: tone('74,140,112', '150,232,190'), high: tone('200,86,66', '255,150,132'), unclear: tone('204,150,60', '255,214,130') }[q.bias] || tone('104,118,134', '200,214,234'); cx.fillStyle = c; cx.beginPath(); cx.arc(q.s[0], q.s[1], r, 0, 7); cx.fill(); cx.strokeStyle = tone('255,250,240', '20,34,56'); cx.lineWidth = 1.2; cx.stroke(); q.r = r + 4; } }
    cx.restore();
    if (pick_ && !many) { const q = pick_.kind === 'claim' ? graph.byC.get(pick_.id) : graph.byP.get(pick_.id); if (q?.s && pick_ === hovered) label(pick_.kind === 'claim' ? q.text : q.label, q.s[0], q.s[1] - q.r - 10); }
  }
  function label(t, x, y) { cx.save(); cx.font = '600 13px Manrope, sans-serif'; const words = t.split(' '), ls = ['']; for (const w of words) { if ((ls[ls.length - 1] + w).length > 44) ls.push(''); ls[ls.length - 1] += w + ' '; } const L = ls.slice(0, 4), wd = Math.max(...L.map(l => cx.measureText(l).width)) + 24, hh = L.length * 18 + 14; x = clamp(x, wd / 2 + 8, W - wd / 2 - 8); y = Math.max(y, hh + 8); cx.fillStyle = tone('253,248,238', '20,33,52'); cx.globalAlpha = .94; cx.beginPath(); cx.roundRect(x - wd / 2, y - hh, wd, hh, 12); cx.fill(); cx.globalAlpha = 1; cx.fillStyle = tone('44,52,62', '232,238,246'); cx.textAlign = 'center'; L.forEach((l, i) => cx.fillText(l.trim(), x, y - hh + 21 + i * 18)); cx.restore(); }

  function constellations(ng) { if (!graph || ng < .3 || !PLACES[place].outdoor || place === 'nucleus') return; const ok = new Set(graph.claims.filter(c => c.status === 'approved').map(c => c.id)); cx.save(); cx.lineWidth = 1; for (const f of figures) { const w = ok.has(f.id); cx.strokeStyle = w ? 'rgb(255,220,160)' : 'rgb(170,220,240)'; cx.globalAlpha = (ng - .3) * (w ? .6 : .36); cx.beginPath(); f.path.forEach((q, i) => { const p = at(q[0], q[1], 0); i ? cx.lineTo(p[0], p[1]) : cx.moveTo(p[0], p[1]); }); cx.stroke(); } cx.restore(); }

  function overlay() {
    cx.setTransform(D, 0, 0, D, 0, 0); cx.clearRect(0, 0, W, H); if (!place || blend < .35) return; const P = PLACES[place], ng = ease(night), u = unit(); cx.save(); cx.globalAlpha = 1; constellations(ng); cx.globalCompositeOperation = 'lighter';
    const fl = i => 1 + .06 * Math.sin(T * 2.1 + i * 2.7) + .04 * Math.sin(T * 5.3 + i); P.lamps.forEach(([a, b, r], i) => { const [x, y] = at(a, b); lamp(x, y, u * .085 * r * fl(i), WARM, mix(.05, .50, ng)); }); P.orbs.forEach(([a, b, r], i) => { const [x, y] = at(a, b, place !== 'observatory' || a > .6); lamp(x, y, u * .055 * r * fl(i + 9), place === 'studio' ? WARM : TEAL, mix(.10, .52, ng)); });
    P.windows.slice(0, done).forEach(([a, b], i) => { const [x, y] = at(a, b, 0); lamp(x, y, u * .03 * fl(i + 20), WARM, mix(.25, .85, ng)); });
    if (place === 'observatory' && hush > T) { const [x, y] = at(.72, .46); lamp(x, y, u * .30, WARM, clamp((hush - T) / 6) * .8); }
    meteors = meteors.filter(m => T < m.t + m.d); for (const m of meteors) { const k = (T - m.t) / m.d; if (k < 0) continue; const x = m.x + m.vx * k, y = m.y + m.vy * k, g = cx.createLinearGradient(x, y, x - m.vx * .22, y - m.vy * .22); g.addColorStop(0, `rgba(255,248,226,${Math.sin(k * 3.14) * .9})`); g.addColorStop(1, 'rgba(160,220,255,0)'); cx.strokeStyle = g; cx.lineWidth = 2; cx.beginPath(); cx.moveTo(x, y); cx.lineTo(x - m.vx * .22, y - m.vy * .22); cx.stroke(); }
    sparks = sparks.filter(s => T < s.t + s.d); for (const s of sparks) { const k = (T - s.t) / s.d; if (k < 0) continue; lamp(s.x + s.vx * k, s.y + s.vy * k - 40 * k, 14 * (1 - k * .6), s.c, (1 - k) * .8); }
    cx.restore(); if (blend > .8) { if (P.person) person(P.person); cat(P.cat, place.length); } if (place === 'nucleus') atom(); let i = 0; for (const d of drones.values()) drone(d, i++);
    if (hovered?.drone) label(`${hovered.drone.name}${hovered.drone.doing ? ': ' + hovered.drone.doing : ''}`, hovered.drone.x, hovered.drone.y - 26);
  }

  /* ---------------------------------------------------------------- the clock */
  function frame(now) {
    raf = 0; if (document.hidden) return; const fast = blend < 1 || Math.abs(px - mx) > .01; if (!fast && now - last < 30) { raf = requestAnimationFrame(frame); return; }
    const dt = Math.min(.1, (now - last) / 1000); last = now; T = (now - t0) / 1000; const s12 = Math.floor(T * 12); step = quiet ? 0 : s12;
    if (!quiet) { px += (mx - px) * .05; py += (my - py) * .05; } night += clamp(wantNight - night, -dt * .28, dt * .28); dim += (wantDim - dim) * Math.min(1, dt * 5); const w = weatherNow(); const target = w === 'clear' ? 0 : w === 'breeze' ? 1 : .85; if (falling && falling !== w) { wet -= dt * .5; if (wet <= 0) { wet = 0; falling = null; } } else { if (w !== 'clear') falling = w; wet += clamp((w === 'clear' ? 0 : target) - wet, -dt * .4, dt * .3); }
    if (blend < 1) { blend = Math.min(1, blend + dt / 1.5); if (blend === 1) { prev = null; drop(); } }
    if (gl && ready) { if (prev) paint(prev, tex._A.f); paint(place, tex._B.f); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, cv.width, cv.height); gl.disable(gl.BLEND); use(prog('show', VS, SHOW, ['p']), { a: tex._A.t, b: tex._B.t, m: prev ? ease(blend) : 1, dm: dim, r: [W, H] }); quad(); }
    if (!quiet && Math.random() < dt * .012 * night) meteor(1); overlay(); document.documentElement.dataset.light = night > .5 ? 'night' : 'day'; document.documentElement.dataset.sky = night > .28 ? 'dark' : 'light';
    if (!quiet || fast || Math.abs(night - wantNight) > .01 || Math.abs(dim - wantDim) > .02) raf = requestAnimationFrame(frame);
  }
  function kick() { if (!raf && !document.hidden && cv) { last = Math.max(last, performance.now() - 33); raf = requestAnimationFrame(frame); } }
  function meteor(n = 1) { for (let i = 0; i < n; i++) meteors.push({ t: T + i * .35 + Math.random() * .4, d: .9 + Math.random() * .6, x: W * (.15 + Math.random() * .7), y: H * (.02 + Math.random() * .2), vx: -W * (.16 + .16 * Math.random()), vy: H * (.12 + .14 * Math.random()) }); }
  const hour = () => { const d = new Date(); return d.getHours() + d.getMinutes() / 60; };
  function light() { if (autoTime) { const h = hour(); wantNight = h < 5.5 || h > 20.5 ? 1 : h < 7.5 ? 1 - (h - 5.5) / 2 : h > 17.5 ? (h - 17.5) / 3 : 0; } kick(); }
  const weatherNow = () => !autoWeather ? weather : mood.flags > 0 ? 'rain' : new Date().getMonth() === 11 ? 'snow' : mood.busy ? 'breeze' : 'clear'; // rain while something serious does not add up

  /* ------------------------------------------------------------ hands on the picture */
  function find(x, y) { for (const d of drones.values()) if (Math.hypot(x - d.x, y - d.y) < 26) return { drone: d }; if (place === 'nucleus' && graph?.done) { let b = null, bd = 1e9; for (const [k, l] of [['claim', graph.claims], ['paper', graph.papers]]) for (const q of l) if (q.s) { const d = Math.hypot(x - q.s[0], y - q.s[1]); if (d < Math.max(14, q.r + 5) && d < bd) { bd = d; b = { kind: k, id: q.id }; } } return b; } return null; }

  function init(canvas, over) {
    cv = canvas; ov = over; cx = ov.getContext('2d'); quiet = still.matches; still.addEventListener('change', () => { quiet = still.matches; kick(); });
    if (location.protocol !== 'file:') try { gl = cv.getContext('webgl2', { alpha: false, antialias: false, powerPreference: 'low-power' }); } catch { gl = null; }
    if (gl) { quadB = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, quadB); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW); starB = gl.createBuffer(); dropB = gl.createBuffer(); const d = new Float32Array(2800); for (let i = 0; i < 700; i++) { d[i * 4] = h1(i); d[i * 4 + 1] = h1(i + 900); d[i * 4 + 2] = h1(i + 1900); d[i * 4 + 3] = i / 700; } gl.bindBuffer(gl.ARRAY_BUFFER, dropB); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); cv.addEventListener('webglcontextlost', e => { e.preventDefault(); gl = null; flat(); }); } else flat();
    addEventListener('resize', resize); addEventListener('pointermove', e => { mx = e.clientX / innerWidth * 2 - 1; my = e.clientY / innerHeight * 2 - 1; if (e.target === ov) { const f = find(e.clientX, e.clientY); if (f?.id !== hovered?.id || f?.drone !== hovered?.drone) { hovered = f; ov.style.cursor = f ? 'pointer' : ''; onHover?.(f); } } else hovered = null; kick(); });
    ov.addEventListener('click', e => onPick?.(find(e.clientX, e.clientY), e)); document.addEventListener('visibilitychange', () => { if (!document.hidden) { light(); kick(); } }); setInterval(light, 60000); resize(); light(); night = wantNight; setPapers([]);
  }
  function flat() { cv.style.display = 'none'; document.body.classList.add('flat-art'); if (place) go(place); } // no WebGL: the paintings themselves, standing still
  async function go(p) {
    if (!PLACES[p]) return; if (!gl) { place = p; blend = 1; const k = wantNight > .5 ? 'night' : 'day'; document.body.style.background = `url(${src(p, 'mid', k)}) center/cover, url(${src(p, 'far', k)}) center/cover`; kick(); return; }
    wish = p; if (p === place) return; await need(p).catch(e => console.warn(e)); if (wish !== p || place === p) return; const was = place; prev = quiet ? null : was; blend = prev ? 0 : 1; place = p; ready = true; hovered = null; kick();
  }
  function set(s) {
    if ('graph' in s) { graph = s.graph; if (gather() && !s.papers) setPapers(papers); } if (s.papers) setPapers(s.papers, s.news); if (s.done !== undefined) done = s.done; if (s.flags !== undefined) mood.flags = s.flags; if (s.focus !== undefined && graph) graph.focus = s.focus;
    if (s.agents) { const ids = new Set(s.agents.map(a => a.id)); for (const k of drones.keys()) if (!ids.has(k)) drones.delete(k); for (const a of s.agents) { const d = drones.get(a.id) || { id: a.id, leg: h1(a.id) * 9 }; if (d.doing !== a.doing) d.busy = T + 4; drones.set(a.id, Object.assign(d, { name: a.name, doing: a.doing })); } mood.busy = s.agents.length; } kick();
  }
  function pulse(kind, n = 1) { if (quiet) return; if (kind === 'finish') { hush = T + 14; meteor(5); } else if (kind === 'approve') { meteor(Math.min(3, n)); hush = T + 5; } else if (kind === 'spark') { const c = [TEAL, WARM, ROSE][n % 3]; for (const d of drones.values()) for (let i = 0; i < 5; i++) sparks.push({ t: T + i * .06, d: 1.2, x: d.x || W / 2, y: d.y || H / 3, vx: (Math.random() - .5) * 60, vy: (Math.random() - .5) * 40, c }); } kick(); }
  return { init, go, set, pulse, places: Object.keys(PLACES), get place() { return place; }, dim: v => { wantDim = v; kick(); }, onPick: f => onPick = f, onHover: f => onHover = f, get night() { return wantNight > .5; }, calm: v => { quiet = v || still.matches; kick(); },
    time: h => { autoTime = h === 'auto'; if (!autoTime) wantNight = { day: 0, dusk: .5, night: 1 }[h] ?? 0; light(); }, weather: w => { autoWeather = w === 'auto'; if (!autoWeather) weather = w; kick(); }, get now() { return { night, weather: weatherNow(), T, W, H, D, blend, stars: stars.n, drones: drones.size }; } };
})();
