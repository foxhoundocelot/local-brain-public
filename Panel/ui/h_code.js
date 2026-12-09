/* Code tab (parts\90d_code.py): Claude Code and OpenCode in real terminals, one tab per session. This PC only. */
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const tell = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const T = {loaded: false, cur: null, terms: {}, st: null};
  if (document.documentElement.classList.contains('lb-embed')) return;          // not in chat-only windows (Neuron Chat tabs)

  function addPage() {
    if ($('code')) return true;
    const nav = document.querySelector('nav'), main = document.querySelector('main'); if (!nav || !main) return false;
    const b = document.createElement('button'); b.dataset.page = 'code'; b.textContent = 'Code';
    const after = nav.querySelector('button[data-page="projects"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'code';
    s.innerHTML = `<h2>Code</h2>
      <p class="note" style="margin:-4px 0 10px">Claude Code (your Claude plan) and OpenCode (open source, runs on Minerva and the Neurons' models) in real terminals, in one of your project folders. They ask before they change anything, the same as in a normal terminal. This PC only.</p>
      <div class="card" id="codeBar" style="display:flex;flex-wrap:wrap;gap:10px;align-items:end">
        <div><label for="codeTool" style="margin-top:0">Program</label><select id="codeTool" style="width:auto"><option value="claude">Claude Code</option><option value="opencode">OpenCode (local models)</option></select></div>
        <div style="flex:1;min-width:260px"><label for="codeFolder" style="margin-top:0">Project folder</label><select id="codeFolder"></select></div>
        <button type="button" class="btn go" id="codeStart">Start</button>
        <div id="codeNote" class="note" style="flex-basis:100%;margin:0"></div>
      </div>
      <div id="codeTabs" class="tabs" role="tablist" style="margin:0 0 6px"></div>
      <div id="codeWrap" style="background:#000;border:2px solid var(--line);border-radius:12px;padding:6px;min-height:420px;height:calc(100vh - 330px)">
        <div id="codeEmpty" class="dim" style="padding:20px">No session yet. Pick a program and a project folder, then Start.</div></div>`;
    main.appendChild(s);
    $('codeStart').onclick = start;
    addEventListener('resize', () => fit(T.cur));
    return true;
  }
  const api = async (b) => { const r = await fetch('/api/x/code', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; };
  function loadLib() {
    if (T.loaded) return Promise.resolve(); T.loaded = true;
    const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/h/xterm.css'; document.head.appendChild(l);
    const add = src => new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = no; document.head.appendChild(s); });
    return add('/h/xterm.js').then(() => add('/h/xterm-fit.js'));
  }
  async function state() {
    let j; try { j = await fetch('/api/x/code').then(r => r.json()); } catch (e) { return; }
    if (j.error) { $('codeNote').textContent = j.error; return; }
    T.st = j; const sel = $('codeFolder'), keep = sel.value;
    const sig = (j.folders || []).join('|'); if (sel.dataset.sig !== sig) { sel.innerHTML = (j.folders || []).map(f => `<option value="${esc(f)}">${esc(f)}</option>`).join('') || '<option value="">No project folders (add some under C:\\LocalAI\\Projects)</option>'; sel.dataset.sig = sig; if (keep) sel.value = keep; }
    const miss = [];
    if (!j.pty) miss.push('the terminal part (pywinpty)');
    if (!j.tools.claude) miss.push('Claude Code');
    if (!j.tools.opencode) miss.push('OpenCode');
    $('codeNote').innerHTML = miss.length ? `Not installed yet: ${esc(miss.join(', '))}. Double-click <b>${esc(j.install)}</b> once (OpenCode goes to ${esc(j.opencode_dir)}), then come back here.`
      : 'Both programs are ready. OpenCode starts on Minerva; pick a Neuron\'s model inside it with /models.';
    (j.sessions || []).forEach(s => { if (!T.terms[s.id]) open(s); });
    tabs();
  }
  function tabs() {
    const ids = Object.keys(T.terms);
    $('codeTabs').innerHTML = ids.map(id => { const x = T.terms[id]; return `<button type="button" data-id="${id}" class="${id === T.cur ? 'on' : ''}" aria-selected="${id === T.cur}">${esc(x.title)} · ${esc(x.folder.split(/[\\/]/).pop())}${x.ended ? ' (ended)' : ''} <span data-close="${id}" title="Close" style="margin-left:6px">✕</span></button>`; }).join('');
    $('codeTabs').querySelectorAll('button[data-id]').forEach(b => b.onclick = e => { const c = e.target.closest('[data-close]'); if (c) { close(c.dataset.close); return; } show(b.dataset.id); });
    $('codeEmpty').hidden = ids.length > 0;
  }
  function show(id) {
    T.cur = id; Object.entries(T.terms).forEach(([k, x]) => { x.el.style.display = k === id ? 'block' : 'none'; });
    tabs(); setTimeout(() => { fit(id); const x = T.terms[id]; if (x) x.term.focus(); }, 30);
  }
  function fit(id) {
    const x = T.terms[id]; if (!x || x.el.style.display === 'none') return;
    try { x.fit.fit(); } catch (e) { return; }
    const c = x.term.cols, r = x.term.rows; if (c !== x.c || r !== x.r) { x.c = c; x.r = r; api({action: 'resize', id, cols: c, rows: r}).catch(() => {}); }
  }
  async function open(s) {
    await loadLib();
    const el = document.createElement('div'); el.style.cssText = 'height:100%;display:none'; $('codeWrap').appendChild(el);
    const term = new Terminal({cursorBlink: true, fontFamily: 'Cascadia Mono, Consolas, monospace', fontSize: 14, scrollback: 5000,
      theme: {background: '#000000', foreground: '#E8E4F0', cursor: '#FF9900', selectionBackground: '#CC99CC66'}});
    const fitA = new FitAddon.FitAddon(); term.loadAddon(fitA); term.open(el);
    const x = T.terms[s.id] = {term, fit: fitA, el, title: s.title, folder: s.folder, since: 0, ended: false, c: 0, r: 0};
    term.onData(d => api({action: 'input', id: s.id, data: d}).catch(e => term.write('\r\n\x1b[31m' + e.message + '\x1b[0m\r\n')));
    show(s.id);
    (async function loop() {
      while (T.terms[s.id]) {
        try { const j = await fetch('/api/x/code/out?id=' + encodeURIComponent(s.id) + '&since=' + x.since).then(r => r.json());
          if (j.error) { x.ended = true; tabs(); break; }
          if (j.data) term.write(j.data); x.since = j.seq; if (j.ended) { x.ended = true; tabs(); break; }
        } catch (e) { await new Promise(ok => setTimeout(ok, 1500)); }
      }
    })();
  }
  async function start() {
    const btn = $('codeStart'); btn.disabled = true;
    try { await loadLib(); const w = $('codeWrap');
      const cols = Math.max(80, Math.floor((w.clientWidth - 20) / 8.4)), rows = Math.max(20, Math.floor((w.clientHeight - 20) / 17));
      const r = await api({action: 'start', tool: $('codeTool').value, folder: $('codeFolder').value, cols, rows});
      tell(r.message); await open({id: r.id, title: $('codeTool').value === 'claude' ? 'Claude Code' : 'OpenCode', folder: $('codeFolder').value});
    } catch (e) { tell(e.message || String(e), true); } finally { btn.disabled = false; }
  }
  async function close(id) {
    const x = T.terms[id]; if (!x) return;
    if (!x.ended && !confirm('Close this ' + x.title + ' session? Anything it is doing stops.')) return;
    try { await api({action: 'close', id}); } catch (e) {}
    x.term.dispose(); x.el.remove(); delete T.terms[id];
    const left = Object.keys(T.terms); T.cur = null; if (left.length) show(left[left.length - 1]); else tabs();
  }
  function boot() {
    if (!addPage()) { setTimeout(boot, 500); return; }
    document.addEventListener('click', e => { if (e.target.closest('nav button[data-page="code"]')) setTimeout(() => { state(); fit(T.cur); }, 100); });
    setInterval(() => { const s = $('code'); if (s && s.classList.contains('show')) state(); }, 5000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
