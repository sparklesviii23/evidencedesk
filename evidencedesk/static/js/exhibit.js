/* Only in a recording: answers what the recorded answers do not cover word for word. Loaded before the rest of the page. */
(() => {
  const E = window.EXHIBIT, key = (n, a) => n + JSON.stringify(a), all = v => v == null || v === '';
  document.documentElement.classList.add('recorded');
  E.events = (a, d) => { const l = d.events.filter(e => e.id > (a.after || 0)); return structuredClone(a.newest ? l.slice(-(a.limit || 200)).reverse() : l); };
  E.library = (a, d) => {
    const L = d.library, q = (a.find || '').toLowerCase(), tag = { 'to screen': p => p.state === 'pending', 'with text': p => p.text, used: p => p.used, proposed: p => p.proposed, included: p => p.state === 'include', excluded: p => p.state === 'exclude' }[a.state];
    const rows = L.rows.filter(p => (!q || `${p.title} ${p.label} ${p.journal}`.toLowerCase().includes(q)) && (!tag || tag(p))); return structuredClone({ ...L, rows: rows.slice(a.offset || 0, (a.offset || 0) + (a.limit || 60)), total: rows.length });
  };
  E.what_if = (a, d) => { const f = Object.fromEntries(Object.entries(a.filters || {}).sort((x, y) => x[0] < y[0] ? -1 : 1)), r = d[key('what_if', { analysis_id: a.analysis_id, filters: f })]; if (!r) throw new Refused('This combination was not recorded. One study at a time can be left out here, or the choices above.'); return structuredClone(r); };
  E.search_library = () => []; E.list_comments = () => []; E.list_sources = () => []; E.validate_query = () => null; E.paper_text = () => ({ segments: [] }); E.get_protocol = () => null; E.screening_queue = () => []; E.row_history = () => [];
})();
