// x_glia.js - the Jobs page under CLUSTER (parts\89zzzzz_glia.py, Glia Phase 1, Nov 26 2026): non-AI work on the cluster PCs.
// New job (kind from Panel\glia\recipes, its settings as plain fields), the queue (click a column to sort, click a job for its parts),
// one lane per PC (why it is or isn't taking jobs, tools, live CPU / GPU graph, power in W and A), today's energy and cost.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const money = v => v == null ? '--' : '$' + (v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2));
  const wa = (w, a) => w == null ? '--' : `${Math.round(w)} W · ${a != null ? a.toFixed(2) : (w / 120).toFixed(2)} A`;
  const COL = {running: 'var(--heat,#f90)', queued: 'var(--lc-idle,#7a8fb8)', sending: 'var(--heat,#f90)', done: 'var(--ok,#6c6)', partial: 'var(--warn,#e8c547)',
               failed: 'var(--bad,#d78)', cancelled: '#888', empty: '#888', waiting: '#b0a0d8'};
  const pill = s => `<span style="display:inline-block;min-width:70px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#888'};color:#000;font-weight:600;font-size:12px">${esc(s)}</span>`;
  const bar = p => p == null ? '<span class="dim">--</span>' : `<div title="${p}%" style="height:8px;width:100px;border-radius:4px;background:var(--line,#333);overflow:hidden;display:inline-block;vertical-align:middle"><div style="height:100%;width:${Math.max(0, Math.min(100, p))}%;background:var(--heat,#f90)"></div></div> <span class="small">${p}%</span>`;
  let S = null, sortK = 'created', sortDir = -1, open = new Set(), busy = false;

  function addPage() {
    if ($e('jobs')) return true;
    const nav = document.querySelector('nav'); const main = document.querySelector('main');
    if (!nav || !main) return false;
    const b = document.createElement('button'); b.dataset.page = 'jobs'; b.textContent = 'Jobs';
    const after = nav.querySelector('button[data-page="neurons"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    // the new look puts it in its group from the list in ui\h_shell.js ('jobs' is in CLUSTER)
    b.addEventListener('click', () => setTimeout(load, 50));
    const s = document.createElement('section'); s.id = 'jobs';
    s.innerHTML = `<h2>Jobs <span class="small dim" style="font-weight:normal">Glia: work for the cluster that isn't AI</span></h2>
      <p class="note" style="margin:-4px 0 12px">Renders, encodes, compiles and chores, split over the other PCs. A PC only takes a part when it is online, not paused for a game / Unity / Blender,
        not on battery, cool enough, inside its hours and not held by a chat on the Callosum board. Heavy parts and Blender builds share one slot per PC. The Dell takes none.
        Results go to <code id="glOut">N:\\Glia</code>. Power: what each PC reports itself (Neuron 2.14+: its CPU + cards + the rest of the PC); a PC with an older Neuron uses the guess under Limits and power.</p>
      <div id="glErr"></div>
      <div class="card" id="glTop"></div>
      <div class="card"><h3 style="margin-top:0">New job</h3><div id="glNew"></div></div>
      <div class="card"><h3 style="margin-top:0">Queue <span class="small dim" style="font-weight:normal">(click a column to sort, a job to see its parts)</span></h3><div id="glQ"></div></div>
      <div class="card"><h3 style="margin-top:0">PC lanes</h3><div id="glPcs" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px"></div></div>`;
    main.appendChild(s);
    return true;
  }

  // the workspace and PIN go with every change, like the other tabs (the owner's workspace can have a PIN)
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/glia', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it to change Glia jobs:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      if (j.error) alert(j.error); return j; } catch (e) { alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function drawTop() {
    const t = S.today || {};
    $e('glOut').textContent = S.out_root || '';
    $e('glErr').innerHTML = S.error ? `<p class="small" style="color:var(--bad,#d78)">${esc(S.error)}</p>` : '';
    const run = S.jobs.filter(j => j.status === 'running').length, q = S.jobs.filter(j => j.status === 'queued').length;
    $e('glTop').innerHTML = `<div class="acts" style="gap:14px;align-items:center;flex-wrap:wrap">
      <label style="margin:0"><input type="checkbox" id="glOn" ${S.on ? 'checked' : ''}> Hand out Glia jobs</label>
      ${S.nodes_on ? '' : '<span class="small" style="color:var(--warn,#e8c547)">Neurons are switched off (Neurons page): nothing is handed out.</span>'}
      <span><b>${run}</b> running · <b>${q}</b> waiting</span>
      <span>Today: <b>${t.parts || 0}</b> parts (${t.ok || 0} ok, ${t.failed || 0} failed) · <b>${((t.wh || 0) / 1000).toFixed(3)} kWh</b> · <b>${money(t.usd || 0)}</b> <span class="small dim">at ${Math.round(S.kwh * 100)}c/kWh</span></span>
      <button class="btn" id="glCaps">Check PCs' tools</button><button class="btn" id="glClear">Clear finished</button></div>`;
    $e('glOn').onchange = e => post({action: 'on', on: e.target.checked}).then(load);
    $e('glCaps').onclick = () => post({action: 'caps', refresh: true}).then(j => { if (j.note) $e('glCaps').textContent = 'Checking...'; setTimeout(load, 4000); });
    $e('glClear').onclick = () => post({action: 'clear'}).then(load);
  }

  let newKind = null;
  function drawNew() {
    const box = $e('glNew'); if (!box) return;
    if (box.contains(document.activeElement) && box.dataset.k === newKind) return;          // don't wipe what is being typed
    const R = S.recipes || []; if (!R.length) { box.innerHTML = '<p class="small dim">No recipes in Panel\\glia\\recipes.</p>'; return; }
    if (!newKind || !R.some(r => r.kind === newKind)) newKind = (R.find(r => r.kind === 'test-hello') || R[0]).kind;
    const r = R.find(x => x.kind === newKind); box.dataset.k = newKind;
    const field = (k, p) => {
      const lbl = esc(p.label || k);
      if (p.type === 'int') return `<label>${lbl}<input type="number" data-p="${esc(k)}" value="${esc(p.default ?? '')}" min="${esc(p.min ?? '')}" max="${esc(p.max ?? '')}" style="width:110px"></label>`;
      if (p.type === 'file') return `<label>${lbl}<input type="text" data-p="${esc(k)}" value="${esc(p.default ?? '')}" style="width:380px" placeholder="${p.optional ? 'optional' : 'C:\\LocalAI\\...\\scene.blend'}"></label>`;
      if (p.type === 'choice') return `<label>${lbl}<select data-p="${esc(k)}">${(p.choices || []).map(c => `<option ${c == p.default ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></label>`;
      return `<label>${lbl}<input type="text" data-p="${esc(k)}" value="${esc(p.default ?? '')}" style="width:220px"></label>`;
    };
    const items = (r.split || {}).by === 'items';
    box.innerHTML = `<div class="acts" style="gap:10px;align-items:end;flex-wrap:wrap">
        <label>Kind<select id="glKind">${R.map(x => `<option value="${esc(x.kind)}" ${x.kind === newKind ? 'selected' : ''}>${esc(x.title || x.kind)}</option>`).join('')}</select></label>
        ${Object.entries(r.params || {}).map(([k, p]) => field(k, p)).join('')}
        <label>Name (optional)<input type="text" id="glTitle" placeholder="${esc(r.title || '')}" style="width:220px" maxlength="80"></label></div>
      <p class="small dim" style="margin:6px 0">${esc(r.about || '')} ${r.needs && r.needs.length ? 'Needs: <b>' + esc(r.needs.join(', ')) + '</b>.' : ''} Heat: ${esc(r.heat)}. ${esc(r.note || '')}</p>
      ${items ? `<label class="small">Items, one per line: <code>name | input file, input file | arg arg</code> (inputs inside C:\\LocalAI, args plain words)</label>
        <textarea id="glItems" rows="4" style="width:100%" placeholder="goat | C:\\LocalAI\\Assets\\Creator\\live_goat.fbx | live_goat.fbx out"></textarea>` : ''}
      <div class="acts" style="margin-top:8px"><button class="btn go" id="glGo">Queue it</button><span class="small dim" id="glGoNote"></span></div>`;
    $e('glKind').onchange = e => { newKind = e.target.value; box.dataset.k = ''; drawNew(); };
    $e('glGo').onclick = async () => {
      const params = {}; box.querySelectorAll('[data-p]').forEach(i => params[i.dataset.p] = i.value);
      const b = {action: 'submit', kind: newKind, params, title: $e('glTitle').value.trim()};
      if (items) b.items = $e('glItems').value.split('\n').map(l => l.trim()).filter(Boolean).map(l => { const [n, f, a] = l.split('|').map(x => (x || '').trim());
        return {name: n, inputs: f ? f.split(',').map(x => x.trim()).filter(Boolean) : [], args: a ? a.split(/\s+/).filter(Boolean) : []}; });
      const j = await post(b); if (j.ok) { $e('glGoNote').textContent = `Queued ${j.job} (${j.parts} parts).`; open.add(j.job); load(); }
    };
  }

  function drawQ() {
    const cols = [['title', 'Job'], ['kind', 'Kind'], ['status', 'Status'], ['n', 'Parts'], ['pct', 'Progress'], ['created', 'Queued'], ['wh', 'Energy'], ['usd', 'Cost']];
    const J = [...S.jobs].sort((a, b) => { const x = a[sortK], y = b[sortK]; return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
    if (!J.length) { $e('glQ').innerHTML = '<p class="small dim">No jobs yet. Queue one above (try "Test: busy CPU" first).</p>'; return; }
    const th = cols.map(([k, t]) => `<th data-s="${k}" style="cursor:pointer;text-align:left;padding:4px 6px;white-space:nowrap">${t}${sortK === k ? (sortDir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('') + '<th></th>';
    const rows = J.map(j => {
      const c = j.counts || {}; const parts = `${c.done || 0}/${j.n}` + (c.failed ? ` <span style="color:var(--bad,#d78)">${c.failed} failed</span>` : '');
      const acts = (j.status === 'running' || j.status === 'queued' ? `<button class="btn" data-a="cancel" data-j="${esc(j.id)}">Cancel</button>` : '')
                 + (c.failed || c.cancelled ? ` <button class="btn" data-a="retry" data-j="${esc(j.id)}">Retry</button>` : '');
      let h = `<tr data-open="${esc(j.id)}" style="cursor:pointer;border-top:1px solid var(--line,#333)"><td style="padding:4px 6px"><b>${esc(j.title)}</b><div class="small dim">${esc(j.id)} · by ${esc(j.by)}${j.frames ? ' · frames ' + j.frames[0] + '-' + j.frames[1] : ''}${j.blender ? ' · Blender ' + esc(j.blender) : ''}</div></td>
        <td>${esc(j.kind)}</td><td>${pill(j.status)}</td><td class="small">${parts}</td><td>${bar(j.pct)}</td><td class="small">${esc(j.at)}</td>
        <td class="small">${(j.wh / 1000).toFixed(3)} kWh</td><td class="small">${money(j.usd)}</td><td style="white-space:nowrap">${acts}</td></tr>`;
      if (open.has(j.id)) h += `<tr><td colspan="9" style="padding:2px 6px 10px 18px">${j.out ? '<div class="small">Output: <code>' + esc(j.out) + '</code></div>' : ''}
        ${(j.parts || []).map(p => `<div style="display:grid;grid-template-columns:110px 84px 120px 150px 1fr auto;gap:8px;align-items:center;padding:3px 0;border-top:1px dashed var(--line,#333)">
          <b class="small">${esc(p.name)}</b>${pill(p.state)}<span class="small">${esc(p.pc || '--')}${p.mins != null ? ' · ' + p.mins + ' min' : ''}</span>${bar(p.pct)}
          <span class="small">${esc(p.step || '')}${p.w != null ? ' · ' + wa(p.w, p.a) : ''} · ${p.wh.toFixed(1)} Wh${p.note ? '<div class="dim">' + esc(p.note) + '</div>' : ''}
            ${p.log ? '<details><summary class="dim">log</summary><pre style="white-space:pre-wrap;max-height:200px;overflow:auto;margin:0">' + esc(p.log) + '</pre></details>' : ''}</span>
          <span>${p.state === 'running' || p.state === 'sending' || p.state === 'queued' ? `<button class="btn" data-a="cancel" data-p="${esc(p.id)}">Cancel</button>` : ''}
            ${p.state === 'failed' || p.state === 'cancelled' ? `<button class="btn" data-a="retry" data-p="${esc(p.id)}">Retry</button>` : ''}</span></div>`).join('')}</td></tr>`;
      return h;
    }).join('');
    $e('glQ').innerHTML = `<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse"><thead><tr>${th}</tr></thead><tbody>${rows}</tbody></table></div>`;
    $e('glQ').querySelectorAll('th[data-s]').forEach(t => t.onclick = () => { const k = t.dataset.s; if (sortK === k) sortDir = -sortDir; else { sortK = k; sortDir = k === 'created' ? -1 : 1; } drawQ(); });
    $e('glQ').querySelectorAll('tr[data-open]').forEach(t => t.onclick = e => { if (e.target.closest('button')) return; const id = t.dataset.open; open.has(id) ? open.delete(id) : open.add(id); drawQ(); });
    $e('glQ').querySelectorAll('button[data-a]').forEach(b => b.onclick = () => post({action: b.dataset.a, job: b.dataset.j, part: b.dataset.p}).then(load));
  }

  function spark(cv, series) {
    const ctx = cv.getContext('2d'), W = cv.width = cv.clientWidth * (window.devicePixelRatio || 1), H = cv.height = 46 * (window.devicePixelRatio || 1);
    ctx.clearRect(0, 0, W, H);
    series.forEach(([v, col]) => { const pts = (v || []).map((x, i) => [i, x]).filter(p => p[1] != null); if (pts.length < 2) return;
      const n = v.length - 1 || 1; ctx.strokeStyle = col; ctx.lineWidth = 1.5 * (window.devicePixelRatio || 1); ctx.beginPath();
      pts.forEach(([i, x], k) => { const X = i / n * W, Y = H - Math.max(0, Math.min(100, x)) / 100 * (H - 2) - 1; k ? ctx.lineTo(X, Y) : ctx.moveTo(X, Y); }); ctx.stroke(); });
  }

  function drawPcs() {
    const box = $e('glPcs'); if (!box) return;
    if (box.contains(document.activeElement) && document.activeElement.matches('input')) return;
    if (!S.pcs.length) { box.innerHTML = '<p class="small dim">No accepted Neurons yet.</p>'; return; }
    box.innerHTML = S.pcs.map((p, k) => {
      const ok = p.online && !p.why;
      const dot = !p.online ? '#6E6A80' : p.running.length ? 'var(--heat,#f90)' : ok ? '#33CC66' : 'var(--warn,#e8c547)';
      const g = (p.gpus || []).map(x => `${esc(String(x.name || 'GPU').replace(/NVIDIA |GeForce |Tesla /g, ''))} ${x.util ?? '--'}%${x.watts != null ? ' ' + Math.round(x.watts) + ' W' : ''}`).join(' · ');
      return `<div style="border:1px solid var(--line,#333);border-radius:8px;padding:8px">
        <div class="acts" style="justify-content:space-between;align-items:center"><b><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${dot};margin-right:6px"></span>${esc(p.name)}</b>
          <span class="small">${wa(p.w, p.a)}${p.w != null ? ' <span class="dim">(' + (p.w_src === 'reported' ? 'reported' : 'guess') + ')</span>' : ''}${p.ac === false ? ' <b class="warnc">on battery</b>' : ''}</span></div>
        <div class="small ${ok ? '' : 'dim'}">${!p.online ? 'offline' : p.running.length ? 'running ' + p.running.length + ' part' + (p.running.length > 1 ? 's' : '') + (p.why ? ' · ' + esc(p.why) : '') : ok ? 'free: takes the next part' : esc(p.why)}</div>
        <div class="small">CPU ${p.cpu ?? '--'}%${p.temp != null ? ' · ' + p.temp + '°C' : ''}${p.threads ? ' · ' + p.threads + ' threads' : ''}${p.ram_gb ? ' · ' + p.ram_gb + ' GB' : ''}</div>
        ${g ? `<div class="small dim">${g}</div>` : ''}
        <canvas data-k="${k}" style="width:100%;height:46px;margin-top:4px"></canvas>
        <div class="small dim" style="margin-top:2px"><span style="color:#ffcc66">CPU %</span> · <span style="color:#99ccff">GPU %</span></div>
        <div class="small" style="margin-top:4px">Tools: ${p.tools.length ? p.tools.map(t => `<code>${esc(t)}</code>`).join(' ') : '<span class="dim">none found</span>'}${p.unity && p.unity.length ? ' <span class="dim">(Unity ' + esc(p.unity.join(', ')) + ')</span>' : ''}
          ${p.blender_vers && p.blender_vers.length ? '<span class="dim">· Blender ' + esc(p.blender_vers.join(', ')) + '</span>' : ''} ${p.share ? '<span class="dim">· share ok</span>' : ''}
          <span class="dim">· check: ${esc(p.probing ? 'running...' : p.caps_state + (p.caps_at ? ' ' + p.caps_at : ''))}</span>${p.caps_note ? '<div class="dim">' + esc(p.caps_note) + '</div>' : ''}</div>
        ${p.online && !(p.tools || []).includes('ffmpeg') && !/^installing/.test(p.ff_state || '') ? `<button class="btn" data-ff="${esc(p.name)}" style="margin-top:4px">Install ffmpeg</button>` : ''}
        ${p.ff_state ? '<div class="small dim">ffmpeg: ' + esc(p.ff_state) + '</div>' : ''}
        <details style="margin-top:4px"><summary class="small">Limits and power</summary>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:6px" data-pc="${esc(p.name)}">
            <label class="small">Parts at once<input type="number" min="1" max="8" data-f="max_jobs" value="${p.max_jobs}"></label>
            <label class="small">Hours (e.g. 22-07)<input type="text" data-f="hours" value="${esc(p.hours)}" placeholder="any time"></label>
            <div class="small dim" style="grid-column:1/3">The two W fields are the guess, used only while this PC's Neuron doesn't report its own watts${p.w_src === 'reported' ? ' (it does now)' : ''}.</div>
            <label class="small">Idle W<input type="number" min="0" max="2000" data-f="idle_w" value="${p.watts[0]}"></label>
            <label class="small">Extra W at 100% CPU<input type="number" min="0" max="2000" data-f="cpu_w" value="${p.watts[1]}"></label>
            <label class="small" style="grid-column:1/3">GPU cards for Glia GPU parts (e.g. 5060; empty = none)<input type="text" data-f="gpus" value="${esc(p.gpus_allowed || '')}" placeholder="none"></label>
            <button class="btn" data-save="${esc(p.name)}">Save</button></div></details></div>`;
    }).join('');
    S.pcs.forEach((p, k) => { const cv = box.querySelector(`canvas[data-k="${k}"]`); if (cv && p.hist) spark(cv, [[p.hist.cpu, '#ffcc66'], [p.hist.gpu, '#99ccff']]); });
    box.querySelectorAll('button[data-ff]').forEach(b => b.onclick = () => { b.disabled = true; b.textContent = 'Installing...'; post({action: 'install_ffmpeg', pc: b.dataset.ff}).then(load); });
    box.querySelectorAll('button[data-save]').forEach(b => b.onclick = () => { const d = b.parentNode, v = {action: 'settings', pc: b.dataset.save};
      d.querySelectorAll('[data-f]').forEach(i => v[i.dataset.f] = (i.dataset.f === 'hours' || i.dataset.f === 'gpus') ? i.value.trim() : +i.value); post(v).then(load); });
  }

  async function load() {
    if (!addPage()) return;
    const sec = $e('jobs'); if (!sec || !sec.classList.contains('show') || busy) return;
    busy = true;
    try { const r = await fetch('/api/x/glia'); if (r.ok) { S = await r.json(); drawTop(); drawNew(); drawQ(); drawPcs(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addPage()) clearInterval(t); }, 500); setTimeout(() => clearInterval(t), 30000);
  setInterval(load, 4000);

  // ---- Token log page: Glia's energy and cost as its own row in the money table (Nov 27). It is power spent on the other
  // PCs' non-AI work, so it is shown but not taken off the "saved" total above it.
  let tkBusy = false, tkLast = {at: 0, s: null};          // the Token log table redraws every 4 s: ask for the Glia totals at most every 30 s
  async function tokensRow() {
    const box = $e('tkSaved'); if (!box || tkBusy) return;
    const tb = box.querySelector('tbody'); if (!tb || tb.querySelector('#tkGlia')) return;
    tkBusy = true;
    try {
      if (!tkLast.s || Date.now() - tkLast.at > 30000) { const r = await fetch('/api/x/glia?short=1'); if (!r.ok) return; tkLast = {at: Date.now(), s: await r.json()}; }
      const s = tkLast.s, u = s.usage || {}, A = u.all || {}, T = u.today || {};
      if (!tb.isConnected || tb.querySelector('#tkGlia') || !A.parts) return;
      const m = v => '$' + (v >= 1 ? v.toFixed(2) : v.toFixed(v >= 0.01 ? 2 : 4));
      const tr = document.createElement('tr'); tr.id = 'tkGlia';
      tr.innerHTML = `<td>Glia jobs on the other PCs<div class="small dim">renders, encodes, test jobs (CLUSTER &gt; Jobs)</div></td>
        <td>${A.parts} parts (${A.ok} ok, ${A.failed} failed), ${(A.secs / 3600).toFixed(1)} h of work, ${(A.wh / 1000).toFixed(3)} kWh
          <div class="small dim">today: ${T.parts || 0} parts, ${((T.wh || 0) / 1000).toFixed(3)} kWh, ${m(T.usd || 0)}</div></td>
        <td class="err">-${m(A.usd)}</td><td class="dim small">at ${Math.round((u.kwh || 0.14) * 100)}c/kWh since ${esc(u.since || '')}; not taken off the saved total</td>`;
      tb.appendChild(tr);
    } catch (e) {} finally { tkBusy = false; }
  }
  const tkWatch = setInterval(() => { const box = $e('tkSaved'); if (!box) return; clearInterval(tkWatch);
    new MutationObserver(() => tokensRow()).observe(box, {childList: true, subtree: false}); tokensRow(); }, 700);
})();
