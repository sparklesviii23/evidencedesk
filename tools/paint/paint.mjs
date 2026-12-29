// Paints the scenery: node tools/paint/paint.mjs <out folder> [scene ...] [--size 2400x1350] [--only layer] [--light day|night] [--draft]
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync, rmSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = dirname(fileURLToPath(import.meta.url)), av = process.argv.slice(2), opt = {}, names = [];
for (let i = 0; i < av.length; i++) av[i].startsWith('--') ? opt[av[i].slice(2)] = ['draft', 'layout'].includes(av[i].slice(2)) ? true : av[++i] : names.push(av[i]);
const out = names.shift(), port = 9400 + Math.floor(Math.random() * 400), dir = mkdtempSync(join(tmpdir(), 'paint-'));
mkdirSync(out, { recursive: true });
const p = spawn(process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--mute-audio', '--no-first-run', '--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist',
  '--disable-gpu-watchdog', `--remote-debugging-port=${port}`, `--user-data-dir=${dir}`, 'about:blank'], { stdio: 'ignore' });
const nap = ms => new Promise(r => setTimeout(r, ms));
let t; for (let i = 0; i < 80 && !t; i++) { await nap(200); t = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' }).then(r => r.json()).catch(() => 0); }
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r); let id = 0; const wait = new Map();
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) { wait.get(d.id)(d); wait.delete(d.id); } };
const js = async s => { const r = await new Promise(r => { const n = ++id; wait.set(n, r); ws.send(JSON.stringify({ id: n, method: 'Runtime.evaluate', params: { expression: s, awaitPromise: true, returnByValue: true } })); });
  if (r.result?.exceptionDetails) throw Error(r.result.exceptionDetails.exception?.description?.slice(0, 1400) || 'failed'); return r.result.result.value; };
try {
  for (const f of ['painter.js', 'sdf.js', 'scenes.js']) await js(readFileSync(join(here, f), 'utf8').replace(/^(class|const) (Painter|SCENES|SDF|NOISE|VS)\b/gm, (_, a, b) => a === 'class' ? `globalThis.${b} = class ${b}` : `globalThis.${b}`) + ';0');
  const [w, h] = (opt.size || '2400x1350').split('x').map(Number);
  for (const n of names.length ? names : await js('Object.keys(SCENES)')) {
    for (const layer of await js(`Object.keys(SCENES.${n}.layers)`)) {
      if (opt.only && !opt.only.split(',').includes(layer)) continue;
      for (const light of await js(`SCENES.${n}.lights || ['day','night']`)) {
        if (opt.light && opt.light !== light) continue;
        const t0 = Date.now();
        const b64 = await js(`(async()=>{ const S=SCENES.${n}, L=S.layers.${layer}, k=L.size||[1,1], P=new Painter(Math.round(${w}*k[0]),Math.round(${h}*k[1]));
          const u=await P.layout('${n}',SDF(S),{iLayer:L.id,uNight:${light === 'night' ? 1 : 0}},${opt.draft ? 2 : 6});
          const t=${opt.layout ? 'null' : `await P.paint(u,L.brush||S.brush||{})`}; const b=await P.blob(t||u.col,'image/webp',L.q||.84,!t); P.g.getExtension('WEBGL_lose_context').loseContext();
          return await new Promise(r=>{const f=new FileReader();f.onload=()=>r(f.result.split(',')[1]);f.readAsDataURL(b)}); })()`);
        const file = join(out, `${n}-${layer}${light === 'only' ? '' : '-' + light}.webp`); writeFileSync(file, Buffer.from(b64, 'base64'));
        console.log(file.split('/').pop(), Math.round(b64.length * .75 / 1024) + ' KB', ((Date.now() - t0) / 1000).toFixed(1) + ' s');
      }
    }
  }
} catch (e) { console.error(String(e.message || e)); process.exitCode = 1; }
finally { p.kill(); await nap(400); rmSync(dir, { recursive: true, force: true }); }
