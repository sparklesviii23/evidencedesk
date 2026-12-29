/* Shared by every screen: talking to the engine, building markup safely, where we are, and what is happening live. */
const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const raw = s => new Raw(s ?? ''), put = v => v == null || v === false || v === true ? '' : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(put).join('') : esc(v);
const html = (st, ...v) => raw(st.reduce((o, s, i) => o + s + (i < v.length ? (typeof v[i] === 'boolean' && s.endsWith('="') ? String(v[i]) : put(v[i])) : ''), '')); // everything put into the page is escaped here
const n1 = (n, one, many) => `${Number(n).toLocaleString('en-GB')} ${n === 1 ? one : many || one + 's'}`, pct = (x, d = 0) => x == null ? '–' : (x * 100).toFixed(d) + '%', cut = (s, n) => (s = String(s ?? '')).length > n ? s.slice(0, s.lastIndexOf(' ', n) > n * .6 ? s.lastIndexOf(' ', n) : n) + '…' : s;
const who = a => ({ user: 'a person', agent: 'an agent', system: 'EvidenceDesk' })[a] || (a || '').replace(/^(agent|system):/, '') || 'someone', num = r => +String(r).match(/(\d+)$/)?.[1], kindOf = r => String(r).split('-')[0];
const when = t => { if (!t) return ''; const d = new Date(t), s = (Date.now() - d) / 1000; return s < 60 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 && d.getDate() === new Date().getDate() ? d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' }); };
const store = { get(k, d) { try { const v = localStorage.getItem('ed.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } }, set(k, v) { try { localStorage.setItem('ed.' + k, JSON.stringify(v)); } catch { /* private window */ } } };

const S = { rid: null, place: 'observatory', view: 'now', item: null, scene: null, home: null, agents: [], runs: [], event: -1, stack: [], bare: false };
const TOKEN = document.querySelector('meta[name=token]')?.content || '', EXHIBIT = window.EXHIBIT || null;

/* ------------------------------------------------------------------------------------------------ the engine */
class Refused extends Error { constructor(m, more) { super(m); this.more = more; } }
const plainError = m => String(m || 'Something went wrong').replace(/^(ValueError|KeyError|TypeError): /, '').replace(/^'(.*)'$/, '$1');
const headers = () => ({ 'x-evidencedesk-token': TOKEN, 'x-evidencedesk-name': encodeURIComponent(store.get('name', '')) });
async function op(name, args = {}) {
  if (EXHIBIT) return exhibit(name, args);
  let r; try { r = await fetch('/api/op/' + name, { method: 'POST', headers: { ...headers(), 'content-type': 'application/json' }, body: JSON.stringify(args) }); } catch { throw new Refused('EvidenceDesk is not running. Start it again with “evidencedesk serve”; nothing is lost.'); }
  const j = await r.json().catch(() => ({ error: `The engine answered ${r.status}` })); if (!r.ok || j.ok === false) throw new Refused(plainError(j.error), j.syntax_error); return 'result' in j ? j.result : j;
}
const rop = (name, args = {}) => op(name, { review_id: S.rid, ...args });
function exhibit(name, args) { const { review_id, ...a } = args, d = EXHIBIT.data, k = name + JSON.stringify(a); if (k in d) return structuredClone(d[k]); if (name in d && !Object.values(a).some(v => v != null && v !== '' && v !== 0)) return structuredClone(d[name]); if (EXHIBIT[name]) return EXHIBIT[name](a, d); throw new Refused('This is a recording, so nothing can be changed here. Everything can be opened and read.'); }
async function send(path, form) { if (EXHIBIT) throw new Refused('This is a recording, so nothing can be added here.'); const f = new FormData(); for (const k in form) f.append(k, form[k]); const r = await fetch(path, { method: 'POST', headers: headers(), body: f }); const type = r.headers.get('content-type') || ''; if (type.includes('json')) { const j = await r.json(); if (!r.ok || j.ok === false) throw new Refused(plainError(j.error)); return j.result; } if (!r.ok) throw new Refused(`The engine answered ${r.status}`); return saveBlob(await r.blob(), (r.headers.get('content-disposition') || '').match(/filename\*?="?(?:utf-8'')?([^";]+)/i)?.[1] || 'file'); }
function saveBlob(b, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = decodeURIComponent(name); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 9000); return name; }
async function fetchFile(path) { if (EXHIBIT) throw new Refused('This is a recording; files can be made in EvidenceDesk itself.'); const r = await fetch(path, { headers: headers() }); if (!r.ok) throw new Refused(plainError((await r.json().catch(() => ({}))).error)); return saveBlob(await r.blob(), (r.headers.get('content-disposition') || '').match(/filename\*?="?(?:utf-8'')?([^";]+)/i)?.[1] || path.split('/').pop().split('?')[0]); }

/* ------------------------------------------------------------------------------- small words that come and go */
let sayT; function say(t, bad, act) { const e = $('#say'); e.className = 'on' + (bad ? ' bad' : ''); e.innerHTML = put(html`<span>${t}</span>${act && html`<button data-do="${act[1]}">${act[0]}</button>`}`); clearTimeout(sayT); sayT = setTimeout(() => e.className = '', bad ? 9000 : act ? 7000 : 3600); }
let whisperT; function whisper(t) { if (S.bare) return; const e = $('#whisper'); e.textContent = t; e.classList.add('on'); clearTimeout(whisperT); whisperT = setTimeout(() => e.classList.remove('on'), 5200); }
async function guard(fn) { try { return await fn(); } catch (e) { if (!(e instanceof Refused)) console.error(e); say(e.message, true); return undefined; } }

/* ---------------------------------------------------------------------------------------- one small question */
function ask({ title, text, field, value = '', yes = 'Save', no = 'Not now', area, danger, options, body }) { // resolves to the answer, true, or null
  return new Promise(res => { const d = $('#ask'), back = document.activeElement; let done = false; d.innerHTML = put(html`<form method="dialog"><h3>${title}</h3>${text && html`<p>${text}</p>`}${body}${field && (area ? html`<label>${field}<textarea name="v" rows="4">${value}</textarea></label>` : options ? html`<label>${field}<select name="v">${options.map(o => html`<option value="${o[0]}" ${o[0] === value && raw('selected')}>${o[1]}</option>`)}</select></label>` : html`<label>${field}<input name="v" value="${value}" autocomplete="off"></label>`)}<div class="row end"><button type="button" class="quiet" data-no>${no}</button><button class="${danger ? 'warn' : 'main'}" value="ok">${yes}</button></div></form>`);
    const fin = v => { if (done) return; done = true; d.close(); back?.focus?.(); res(v); }; $('form', d).onsubmit = e => { e.preventDefault(); const f = new FormData(e.target); fin(body ? Object.fromEntries(f) : field ? f.get('v').trim() || null : true); }; $('[data-no]', d).onclick = () => fin(null); d.oncancel = e => { e.preventDefault(); fin(null); }; d.onclick = e => { if (e.target === d) fin(null); }; d.showModal(); (d.querySelector('input,textarea,select') || $('button[value]', d)).focus(); });
}
async function me() { let n = store.get('name', ''); if (n) return n; n = await ask({ title: 'Whose name should stand under this?', text: 'Decisions are signed, so that anyone can see who made them. The name can be changed under Settings.', field: 'Name', yes: 'Sign' }); if (n) store.set('name', n); return n; }

/* ------------------------------------------------------------------------------------------------ marks and words */
const CERTS = ['very low', 'low', 'moderate', 'high'], certain = c => html`<span class="cert" data-c="${c || 'none'}" title="${c ? `Certainty: ${c}` : 'Certainty not judged yet'}">${CERTS.map((x, i) => html`<i class="${c && i <= CERTS.indexOf(c) ? 'on' : ''}"></i>`)}<b>${c || 'not judged'}</b></span>`;
const HOWS = { supports: 'Speaks for it', partly: 'Speaks for part of it', against: 'Speaks against it', context: 'Background' }, STATUS = { proposed: 'proposed', confirmed: 'checked', approved: 'approved', rejected: 'sent back', draft: 'draft', submitted: 'waits for approval' };
const status = s => html`<span class="st" data-s="${s}">${STATUS[s] || s}</span>`, bias = b => b ? html`<span class="bias" data-b="${b}" title="Risk of bias: ${b}"></span>` : '';
const found = v => v === 1 || v === true ? html`<span class="ok" title="These words were found in the stored text of the paper">in the text</span>` : v === 0 || v === false ? html`<span class="no" title="These words were not found in the stored text">not found in the text</span>` : html`<span class="un" title="There is no stored text to look in">nothing to check against</span>`;
const ref = (r, t, c = '') => html`<button class="ref ${c}" data-do="open:${r}">${t || r}</button>`;
function valueOf(f) { if (f.kind === 'accuracy') { const s = f.tp + f.fn, p = f.tn + f.fp; return `${s ? `finds ${f.tp} of ${s}` : ''}${s && p ? ', ' : ''}${p ? `clears ${f.tn} of ${p}` : ''}`; } if (f.kind === 'proportion') return `${f.events} of ${f.total}`; if (f.value == null) return ''; const u = f.value_unit === '%' ? '%' : f.value_unit ? ' ' + f.value_unit : ''; return `${+(+f.value).toPrecision(6)}${u}${f.low != null && f.high != null ? ` (${f.low} to ${f.high})` : ''}`; }
const ORIGIN = { calculated: 'worked out from the paper', figure_derived: 'read off a figure', author_provided: 'given by the authors' };
const nothing = (t, more) => html`<div class="none"><p>${t}</p>${more}</div>`, wait = html`<div class="wait" aria-label="Loading"><i></i><i></i><i></i></div>`;

/* ----------------------------------------------------------------------------------------------- where we are */
const PLACES = { // `word` is what the button says; `name` is the painted place behind it
  observatory: { word: 'Overview', name: 'Observatory', what: 'The question, the steps and what waits for a person', views: { now: 'Start', waiting: 'To check', question: 'Question', plan: 'Steps', history: 'History', versions: 'Versions' } },
  archive: { word: 'Papers', name: 'Archive', what: 'Every paper, and the searches that found it', views: { papers: 'All papers', searches: 'Searches', duplicates: 'Duplicates', standouts: 'What stands out' } },
  nucleus: { word: 'Evidence', name: 'Nucleus', what: 'What can be said, and how surely', views: { atom: 'At a glance', claims: 'Claims', gaps: 'Gaps', readiness: 'Ready for use?', overlap: 'Shared patients' } },
  laboratory: { word: 'Numbers', name: 'Laboratory', what: 'Studies weighed together', views: { results: 'Pooled results', bias: 'Risk of bias', doubts: 'Does not add up', readers: 'Agents’ record' } },
  studio: { word: 'Writing', name: 'Studio', what: 'Documents tied to the evidence', views: { documents: 'Documents', manuscripts: 'Check a manuscript', files: 'Export' } },
};
const OPEN_ART = { observatory: 'now', nucleus: 'atom' }; // the places whose first view is the painting itself
const go = (place, view, item, extra) => { const r = S.rid || 0; location.hash = `#${r}/${place || S.place}/${view || Object.keys(PLACES[place || S.place].views)[0]}${item ? '/' + encodeURIComponent(item) : ''}${extra ? '?' + extra : ''}`; };
const words1 = s => { try { return decodeURIComponent(s); } catch { return s; } };
function where() { const [p, q] = location.hash.slice(1).split('?'), [r, place, view, ...it] = p.split('/'); return { rid: +r || null, place: PLACES[place] ? place : 'observatory', view: view || null, item: words1(it.join('/')) || null, q: new URLSearchParams(q || '') }; }

/* The way back. Every step gets a number in the browser's own history, so that the button here, the browser's button and a swipe all do the same thing, and the button can say where it leads. */
const Trail = (() => {
  let at = -1, list = []; try { list = JSON.parse(sessionStorage.getItem('ed.trail')) || []; } catch { /* starts empty */ }
  const keep = () => { try { sessionStorage.setItem('ed.trail', JSON.stringify(list)); } catch { /* private window */ } }, bare = h => h.split('?')[0], looks = h => /[?&]i=/.test(h);
  return {
    leave(y) { if (list[at]) list[at].y = y; },
    arrive() { let n = history.state?.n; if (n == null || !list[n]) { if (n == null) n = at + 1; if (!n) list = []; list.length = n; history.replaceState({ n }, ''); } at = n; list[at] = { ...list[at], h: location.hash }; keep(); return list[at].y; },
    push(h) { list.length = ++at; list[at] = { h }; history.pushState({ n: at }, '', h); keep(); },
    swap(h) { history.replaceState(history.state, '', h); if (list[at]) list[at].h = h; keep(); },
    name(l) { if (list[at]) { list[at].l = l; keep(); } },
    base() { const b = bare(location.hash); for (let k = at - 1; k >= 0 && list[k] && bare(list[k].h) === b; k--) if (!looks(list[k].h)) return k - at; return 0; }, // steps back to this same view with nothing open beside it
    get prev() { return at > 0 ? list[at - 1] || null : null; },
  };
})();

/* ------------------------------------------------------------------------------------------------------- live */
const TOUCH = [[/claim|grade|gap|adopt/, 'nucleus'], [/analys|flag|discrep|apprais|script/, 'laboratory'], [/document|manuscript|checklist|comment|assert/, 'studio'], [/report|record|search|import|fulltext|screen|decision|dedup|citation|watch|fact|finding|extraction/, 'archive']];
let refreshT; const refresh = () => { clearTimeout(refreshT); refreshT = setTimeout(async () => { await loadScene(); if (!$('#desk').contains(document.activeElement) || !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) redraw(true); }, 450); };
function happened(evs) {
  S.event = Math.max(S.event, ...evs.map(e => e.id)); const mine = evs.filter(e => !e.review_id || e.review_id === S.rid); if (evs.some(e => e.op === 'create_review' || e.op === 'import_project')) loadHome(); if (!mine.length) return;
  const told = mine.filter(e => e.summary && e.status !== 'failed'); if (!told.length) return refresh(); const last = told[told.length - 1]; whisper(`${who(last.actor)}: ${plain(last.summary)}`); World.pulse('spark', TOUCH.findIndex(([r]) => r.test(last.op)) + 1); Sound.note(last.op); if (mine.some(e => e.op === 'settle' && /^Approved/.test(e.summary))) World.pulse('approve', 1); refresh();
}
async function live() {
  if (EXHIBIT) return; for (let nap = 800; ; nap = Math.min(nap * 1.6, 15000)) {
    try { const r = await fetch(`/api/live?after=${S.event}`, { headers: headers() }); if (!r.ok) throw 0; const rd = r.body.pipeThrough(new TextDecoderStream()).getReader(); let b = ''; nap = 800; for (;;) { const { value, done } = await rd.read(); if (done) break; b += value; let k; while ((k = b.indexOf('\n\n')) >= 0) { const m = b.slice(0, k); b = b.slice(k + 2); const ev = m.match(/^event: (.*)$/m)?.[1], data = m.match(/^data: (.*)$/m)?.[1]; if (!ev || !data) continue; const d = JSON.parse(data); if (ev === 'happened') happened(d); else working(d); } } } catch { /* the engine stopped or the machine slept; try again */ }
    await new Promise(r => setTimeout(r, nap));
  }
}
function working(d) { S.agents = d.agents; const busy = S.runs.length; S.runs = d.runs; World.set({ agents: d.agents.filter(a => !a.review_id || a.review_id === S.rid) }); if (S.place === 'observatory' && S.view === 'now' || busy !== d.runs.length) redraw(true); }
async function loadHome() { S.home = await op('overview'); World.set({ done: S.home.reviews.filter(r => r.claims && !r.waiting).length * 3 }); return S.home; }
let skyOf = null; async function loadScene() {
  if (!S.rid) { S.scene = null; $('#lamp').hidden = true; World.set({ papers: [], graph: null, flags: 0 }); skyOf = null; return; }
  const [sc, sk, g] = await Promise.all([rop('scene'), rop('sky'), rop('graph')]); const was = S.scene; S.scene = sc; S.event = Math.max(S.event, sc.event); S.sky = sk.papers; S.graph = g; if (skyOf !== S.rid) World.set({ papers: [] }); skyOf = S.rid;
  if (!S.replay) World.set({ papers: sk.papers.map(p => ({ id: p[0], used: !!p[1] })), graph: structuredClone(g), flags: sc.waiting.filter(w => w.serious && w.kind === 'flag').length });
  if (was && was.review.id === sc.review.id && was.waiting.length && !sc.waiting.length) { World.pulse('finish'); Sound.note('finish'); } $('#lamp').hidden = !sc.waiting.length; $('#lamp b').textContent = sc.waiting.length.toLocaleString('en-GB'); $('#lamp').title = `${n1(sc.waiting.length, 'thing')} waiting for a person`; return sc;
}
