/* The painter. Takes a rendered layout (an "underpainting" with soft light and flat colour) and paints it again with brush strokes,
   large ones first, then smaller ones only where the picture is still wrong, each following the forms underneath.
   Everything happens on the GPU in a browser page; paint.mjs drives it and saves the layers. */
const VS = `#version 300 es
in vec2 p; out vec2 uv; void main(){ uv=p*.5+.5; gl_Position=vec4(p,0.,1.); }`;
const NOISE = `
float h11(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float h21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
vec2 h22(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
vec3 h31(float p){vec3 q=fract(vec3(p)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xxy+q.yzz)*q.zyx);}
float h33(vec3 p){p=fract(p*.1031);p+=dot(p,p.zyx+31.32);return fract((p.x+p.y)*p.z);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float n3(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(h33(i),h33(i+vec3(1,0,0)),f.x),mix(h33(i+vec3(0,1,0)),h33(i+vec3(1,1,0)),f.x),f.y),
 mix(mix(h33(i+vec3(0,0,1)),h33(i+vec3(1,0,1)),f.x),mix(h33(i+vec3(0,1,1)),h33(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm2(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n2(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}
float fbm3(vec3 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*n3(p);p=p*2.03+vec3(7.1,3.3,1.7);a*=.5;}return s;}
`;
class Painter {
  constructor(w, h) {
    this.w = w; this.h = h;
    const c = this.c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = this.g = c.getContext('webgl2', { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false, powerPreference: 'high-performance' });
    if (!g.getExtension('EXT_color_buffer_float') || !g.getExtension('OES_texture_float_linear')) throw Error('needs float textures');
    this.quad = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, this.quad); g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), g.STATIC_DRAW);
    this.progs = {};
  }
  prog(name, fs, vs = VS) {
    if (this.progs[name]) return this.progs[name];
    const g = this.g, p = g.createProgram();
    for (const [t, s] of [[g.VERTEX_SHADER, vs], [g.FRAGMENT_SHADER, fs]]) {
      const o = g.createShader(t); g.shaderSource(o, s); g.compileShader(o);
      if (!g.getShaderParameter(o, g.COMPILE_STATUS)) throw Error(name + ': ' + g.getShaderInfoLog(o).slice(0, 900));
      g.attachShader(p, o);
    }
    g.bindAttribLocation(p, 0, 'p'); g.linkProgram(p);
    if (!g.getProgramParameter(p, g.LINK_STATUS)) throw Error(name + ': ' + g.getProgramInfoLog(p));
    return this.progs[name] = p;
  }
  tex(w = this.w, h = this.h, half = true) {
    const g = this.g, t = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t);
    g.texStorage2D(g.TEXTURE_2D, 1, half ? g.RGBA16F : g.RGBA8, w, h);
    for (const [k, v] of [['TEXTURE_MIN_FILTER', g.LINEAR], ['TEXTURE_MAG_FILTER', g.LINEAR], ['TEXTURE_WRAP_S', g.CLAMP_TO_EDGE], ['TEXTURE_WRAP_T', g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, g[k], v);
    t.w = w; t.h = h; return t;
  }
  to(...ts) {
    const g = this.g, key = ts; const f = g.createFramebuffer(); g.bindFramebuffer(g.FRAMEBUFFER, f);
    key.forEach((t, i) => g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0 + i, g.TEXTURE_2D, t, 0));
    g.drawBuffers(key.map((_, i) => g.COLOR_ATTACHMENT0 + i)); g.viewport(0, 0, ts[0].w, ts[0].h); return f;
  }
  set(p, u) {
    const g = this.g; g.useProgram(p); let unit = 0;
    for (const [k, v] of Object.entries(u)) {
      const l = g.getUniformLocation(p, k); if (!l) continue;
      if (v instanceof WebGLTexture) { g.activeTexture(g.TEXTURE0 + unit); g.bindTexture(g.TEXTURE_2D, v); g.uniform1i(l, unit++); }
      else if (Array.isArray(v)) g['uniform' + v.length + 'fv'](l, v); else if (k[0] === 'i') g.uniform1i(l, v); else g.uniform1f(l, v);
    }
  }
  full() { const g = this.g; g.bindBuffer(g.ARRAY_BUFFER, this.quad); g.enableVertexAttribArray(0); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0); g.vertexAttribDivisor(0, 0); g.drawArrays(g.TRIANGLE_STRIP, 0, 4); }
  pass(name, fs, u, ...out) { const g = this.g, p = this.prog(name, fs), f = this.to(...out); this.set(p, u); g.disable(g.BLEND); this.full(); g.deleteFramebuffer(f); }

  /* the underpainting: many jittered samples of a scene, in tiles so that no single draw takes long */
  async layout(name, fs, u, spp = 6) {
    const g = this.g, sum = this.tex(), aux = this.tex(), p = this.prog(name, fs);
    let f = this.to(sum, aux); g.clearColor(0, 0, 0, 0); g.clear(g.COLOR_BUFFER_BIT); g.enable(g.SCISSOR_TEST); g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE);
    const T = 6;
    for (let s = 0; s < spp; s++) {
      const a = (s * .754877666 + .5) % 1, b = (s * .569840291 + .5) % 1;
      this.set(p, { ...u, uRes: [this.w, this.h], uJit: [a, b], uSpp: spp });
      for (let y = 0; y < T; y++) for (let x = 0; x < T; x++) {
        g.scissor(Math.floor(x * this.w / T), Math.floor(y * this.h / T), Math.ceil(this.w / T), Math.ceil(this.h / T)); this.full(); g.flush();
      }
      g.finish(); await new Promise(r => setTimeout(r));
    }
    g.disable(g.SCISSOR_TEST); g.disable(g.BLEND); g.deleteFramebuffer(f);
    return { col: sum, aux };
  }
  blur(src, r) {
    const fs = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s; uniform vec2 d; uniform float r;
void main(){ vec4 a=vec4(0); float w=0.; for(int i=-10;i<=10;i++){ float x=float(i)/10.; float k=exp(-3.*x*x); a+=texture(s,uv+d*x*r)*k; w+=k; } o=a/w; }`;
    const a = this.tex(src.w, src.h), b = this.tex(src.w, src.h);
    this.pass('blur', fs, { s: src, d: [1 / src.w, 0], r }, a); this.pass('blur', fs, { s: a, d: [0, 1 / src.h], r }, b); this.g.deleteTexture(a); return b;
  }
  /* which way a brush would move: along edges where there are some, else along the surface */
  flow(ref, aux, r) {
    const t = this.tex(), o = this.tex();
    this.pass('tensor', `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s; uniform vec2 px;
float l(vec2 q){ vec4 c=texture(s,q); return dot(c.rgb,vec3(.4,.8,.3))+c.a*.6; }
void main(){ vec2 e=px*1.5; float x=l(uv+vec2(e.x,0))-l(uv-vec2(e.x,0)), y=l(uv+vec2(0,e.y))-l(uv-vec2(0,e.y)); o=vec4(x*x,y*y,x*y,1.); }`, { s: ref, px: [1 / this.w, 1 / this.h] }, t);
    const b = this.blur(t, r * 2.2);
    this.pass('flow', `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s,a; uniform vec2 res;${NOISE}
void main(){ vec3 t=texture(s,uv).xyz; float an=.5*atan(2.*t.z,t.x-t.y)+1.5708; float st=length(vec2(t.x-t.y,2.*t.z));
 vec4 x=texture(a,uv); vec2 q=uv*res; float base=x.x+(n2(q*.012)-.5)*1.1; float k=smoothstep(.00002,.0006,st);
 vec2 v=mix(vec2(cos(2.*base),sin(2.*base)),vec2(cos(2.*an),sin(2.*an)),k); float f=.5*atan(v.y,v.x); o=vec4(cos(f),sin(f),k,x.y); }`, { s: b, a: aux, res: [this.w, this.h] }, o);
    this.g.deleteTexture(t); this.g.deleteTexture(b); return o;
  }
  strokes(canvas, ref, flow, { r, thresh, long = 3.4, step = .8, vary = .05, seed = 1, all = false, opacity = .95 }) {
    const g = this.g, copy = this.tex();
    this.pass('copy', `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s; void main(){ o=texture(s,uv); }`, { s: canvas }, copy);
    const soft = this.blur(copy, Math.max(1, r * .6));
    const gx = Math.ceil(this.w / (r * step)), gy = Math.ceil(this.h / (r * step)), n = gx * gy;
    let prime = 7368787; while (n % prime === 0) prime += 2;
    const p = this.prog('stroke', `#version 300 es
precision highp float; in vec2 q; in vec4 vc; in vec2 vs; out vec4 o; uniform float op;${NOISE}
void main(){ float hair=n2(vec2(q.y*9.+vs.x*40.,q.x*1.6+vs.y*9.)), fine=n2(vec2(q.y*26.+vs.y*70.,q.x*3.+vs.x*5.));
 float end=1.-smoothstep(.55+.4*hair,1.,abs(q.x)); float side=1.-smoothstep(.62+.25*fine,.98,abs(q.y)+.12*q.x*q.x);
 float a=end*side*mix(.72,1.,hair)*op; if(a<.02||vc.a<=0.) discard; vec3 c=vc.rgb*(1.+(fine-.5)*.07+(hair-.5)*.05); o=vec4(c*a,a); }`, `#version 300 es
precision highp float; precision highp int; in vec2 p; out vec2 q; out vec4 vc; out vec2 vs; uniform sampler2D ref,cur,flow; uniform vec2 res; uniform float r,thresh,lng,stp,vary,seed,all; uniform int igx,igy,iprime;${NOISE}
void main(){ int n=igx*igy; int k=int((uint(gl_InstanceID)*uint(iprime))%uint(n)); vec2 cell=vec2(float(k%igx),float(k/igx)); vec2 j=h22(cell+seed*17.3);
 vec2 at=(cell+j)*r*stp; vec2 u=at/res; vec4 c=texture(ref,u), now=texture(cur,u), f=texture(flow,u);
 vec3 rgb=c.a>.001?c.rgb/c.a:vec3(0); float err=length(now.rgb-c.rgb)+.6*abs(now.a-c.a);
 bool go=c.a>.3&&(all>.5||err>thresh*(.7+.6*h21(cell+seed*3.1)));
 vec3 v=h31(float(k)+seed*991.); float lum=(v.x-.5)*2.*vary; rgb*=1.+lum; rgb+=(vec3(v.y,v.z,1.-v.y)-.5)*vary*.55*(.3+dot(rgb,vec3(.33)));
 vec2 d=normalize(f.xy+vec2(1e-4,0)); float ang=(v.z-.5)*.5*(1.-.7*f.z); d=mat2(cos(ang),sin(ang),-sin(ang),cos(ang))*d;
 float L=r*lng*(.6+.7*v.y)*mix(1.,.75,f.z), W=r*(.75+.5*v.x);
 vec2 e=p*vec2(1.02); q=e; vs=vec2(v.x,v.z); vc=vec4(rgb,1.); float bend=(v.y-.5)*.35*L; vec2 off=d*e.x*L*.5+vec2(-d.y,d.x)*(e.y*W*.5+bend*(e.x*e.x-.5)*.5);
 gl_Position=go?vec4((at+off)/res*2.-1.,0.,1.):vec4(2.,2.,2.,1.); }`);
    const f = this.to(canvas); this.set(p, { ref, cur: soft, flow, res: [this.w, this.h], r, thresh, lng: long, stp: step, vary, seed, all: all ? 1 : 0, op: opacity, igx: gx, igy: gy, iprime: prime });
    g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA); g.bindBuffer(g.ARRAY_BUFFER, this.quad); g.enableVertexAttribArray(0); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
    g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, n); g.disable(g.BLEND); g.finish(); g.deleteFramebuffer(f); g.deleteTexture(copy); g.deleteTexture(soft);
  }
  /* large brush to small; `levels` = [[radius, how wrong a place must be before it is painted again], ...] */
  async paint({ col, aux }, { levels, vary = .05, edge = 1.6 } = {}) {
    const g = this.g, canvas = this.tex(); let f = this.to(canvas); g.clearColor(0, 0, 0, 0); g.clear(g.COLOR_BUFFER_BIT); g.deleteFramebuffer(f);
    levels ||= [[60, 0], [30, .05], [15, .045], [8, .04], [4.6, .038], [2.8, .042]];
    let i = 0;
    for (const [r, thresh] of levels) {
      const ref = this.blur(col, r * .55), fl = this.flow(ref, aux, Math.max(3, r));
      this.strokes(canvas, ref, fl, { r, thresh, all: i === 0, seed: ++i, vary: vary * (i < 3 ? 1 : .8), long: r > 20 ? 3 : r > 6 ? 3.6 : 4.2, step: r > 20 ? .55 : .75 });
      g.deleteTexture(ref); g.deleteTexture(fl); await new Promise(r => setTimeout(r));
    }
    const out = this.tex(), a = this.blur(col, edge);
    this.pass('finish', `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s,a; uniform vec2 res;${NOISE}
void main(){ vec4 c=texture(s,uv); vec2 q=uv*res; float want=texture(a,uv).a; vec3 rgb=c.a>.002?c.rgb/c.a:texture(a,uv).rgb/max(want,.002);
 float rag=(n2(q*.35)-.5)*.35+(n2(q*.09)-.5)*.2; float al=smoothstep(.32,.62,want+rag*step(.01,want)*step(want,.99)); al=max(al*min(1.,c.a*1.4),want>.995?1.:0.);
 float grain=(h21(q)-.5)*.016+(n2(q*vec2(.5,.35))-.5)*.022; rgb+=grain; o=vec4(clamp(rgb,0.,1.),al); }`, { s: canvas, a, res: [this.w, this.h] }, out);
    g.deleteTexture(canvas); g.deleteTexture(a); return out;
  }
  async blob(tex, type = 'image/webp', q = .86, raw = false) {
    const g = this.g, p = this.prog('show' + raw, `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D s; void main(){ o=texture(s,uv); ${raw ? 'if(o.a>.001) o.rgb/=o.a; o.a=1.;' : ''} }`);
    g.bindFramebuffer(g.FRAMEBUFFER, null); g.viewport(0, 0, this.w, this.h); this.set(p, { s: tex }); g.disable(g.BLEND); this.full(); g.finish();
    return new Promise(r => this.c.toBlob(r, type, q));
  }
  free(...t) { t.forEach(x => this.g.deleteTexture(x)); }
}
