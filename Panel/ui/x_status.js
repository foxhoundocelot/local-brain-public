// x_status.js - Status page under CLUSTER + progress bars on the NODES tiles (parts\89zzzzzz_status.py, Nov 27 2026).
// Which PC is doing what: each job with its model, card, %, time so far and about how long is left; each card's use;
// the engines' models; who holds the PC on the Callosum board; power in W and A. Read only (GET /api/x/status, no PIN).
// "about" = an estimate from how long that PC took last time; numbers without it are reported by the work itself.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const mins = m => m == null ? '' : m < 1 ? 'under a minute' : m < 90 ? Math.round(m) + ' min' : (m / 60).toFixed(1) + ' h';
  const pctTxt = j => j.pct == null ? '' : (j.est ? 'about ' : '') + j.pct + '%';
  const leftTxt = j => j.left_min != null ? 'about ' + mins(j.left_min) + ' left' : j.est && j.usual_min ? 'running late (usually ' + mins(j.usual_min) + ')' : '';
  const bar = j => `<div style="height:8px;border-radius:4px;background:var(--line,#333);overflow:hidden;margin:3px 0">
      ${j.pct == null ? '<div style="height:100%;width:30%;background:var(--lc-idle,#7a8fb8);opacity:.6"></div>'
                      : `<div style="height:100%;width:${Math.max(2, Math.min(100, j.pct))}%;background:${j.est ? 'repeating-linear-gradient(45deg,var(--heat,#f90) 0 6px,#c70 6px 12px)' : 'var(--heat,#f90)'}"></div>`}</div>`;
  let S = null, busy = false;

  function addPage() {
    if ($e('status')) return true;
    const nav = document.querySelector('nav'), main = document.querySelector('main');
    if (!nav || !main) return false;
    const b = document.createElement('button'); b.dataset.page = 'status'; b.textContent = 'Status';
    const after = nav.querySelector('button[data-page="neurons"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    // the new look puts it in its group from the list in ui\h_shell.js ('status' is in CLUSTER)
    b.addEventListener('click', () => setTimeout(load, 50));
    const s = document.createElement('section'); s.id = 'status';
    s.innerHTML = `<h2>Cluster activity <span class="small dim" style="font-weight:normal">which PC is doing what, right now</span></h2>
      <p class="note" style="margin:-4px 0 12px">Every job on every PC with its model, how far along it is and about how long is left. A plain % is reported by the job itself;
        "about" and a striped bar are estimates from how long that PC took last time. Updates every 3 seconds.
        Scripts a chat or a scheduled task started show too, with who started them; register your own with <code>Tools\\activity.py</code>.</p>
      <div class="card" id="stTop"></div>
      <div class="card" id="stRoll" style="display:none;border-color:var(--warn,#e8c547)"></div>
      <div id="stPcs" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:10px"></div>`;
    main.appendChild(s);
    return true;
  }

  function job(j) {
    const sub = [j.mins != null ? mins(j.mins) + ' so far' : '', leftTxt(j)].filter(Boolean).join(' · ');
    return `<div style="padding:5px 0;border-top:1px dashed var(--line,#333)">
      <div style="display:flex;justify-content:space-between;gap:8px"><span><b>${esc(j.kind)}</b> ${esc(j.name)}</span><span class="small"><b>${esc(pctTxt(j))}</b>${j.stop ? ` <button class="btn sm stUStop" style="margin-left:6px;border-color:var(--bad,#d78);color:var(--bad,#d78)" data-pc="${esc(j.stop.pc)}" data-pid="${esc(j.stop.pid)}" data-name="${esc(j.name)}" title="Stops this Unity build and the processes it started. An open Unity editor is not touched; its build claim is let go">Stop build</button>` : ''}</span></div>
      ${bar(j)}
      <div class="small">${j.model ? '<code>' + esc(j.model) + '</code> ' : ''}${j.card != null ? '<span class="dim">card ' + j.card + '</span> ' : ''}${esc(j.step || '')}${j.extra ? ' · ' + esc(j.extra) : ''}</div>
      ${sub ? '<div class="small dim">' + esc(sub) + '</div>' : ''}</div>`;
  }

  const board_free = p => ((p.parts && p.parts.free) || []).join(', ');
  function pc(p) {
    const jobs = p.jobs || [];
    const dot = !p.online ? '#6E6A80' : jobs.length ? 'var(--heat,#f90)' : p.paused ? 'var(--warn,#e8c547)' : '#33CC66';
    const state = !p.online ? 'offline' : p.paused ? p.paused : p.on_battery ? 'on battery' : jobs.length ? jobs.length + ' job' + (jobs.length > 1 ? 's' : '') : 'idle';
    const cards = (p.cards || []).map(c => `<div class="small" style="display:flex;justify-content:space-between;gap:6px"><span>${esc(c.name)}${c.use ? ': <b>' + esc(c.use) + '</b>' : ''}</span>
        <span class="dim">${c.util ?? '--'}%${c.mem_total ? ' · ' + (c.mem / 1024).toFixed(1) + '/' + Math.round(c.mem_total / 1024) + ' GB' : ''}${c.watts != null ? ' · ' + Math.round(c.watts) + ' W' : ''}</span></div>`).join('');
    const eng = (p.engines || []).filter(e => e.model || e.state).map(e => `<span class="small" style="margin-right:10px">${esc(e.role)}: ${esc(e.engine || '')} <span class="dim">${esc(e.state || '')}</span>${e.model ? ' <code>' + esc(e.model) + '</code>' : ''}</span>`).join('');
    // Dec 8 (per-part bookings): a chat books PARTS of a PC; say which, and what is still free, so nobody reads the PC as taken
    const whole = p.parts && p.parts.state === 'whole';
    const board = (p.board || []).filter(h => !h.panel_job).map(h => `<div class="small" style="color:${whole ? 'var(--warn,#e8c547)' : 'inherit'}">${whole ? 'Whole PC booked by' : 'In use by'} <b>${esc(h.chat)}</b>: ${esc(h.holds.map(x => x.split(':').slice(1).join(':')).join(', '))}${h.doing ? ' <span class="dim">(' + esc(h.doing) + ')</span>' : ''}</div>`).join('')
      + (p.parts && p.parts.state === 'partly' && board_free(p) ? `<div class="small" style="color:var(--ok,#33CC66)">Still free to book: ${esc(board_free(p))}</div>` : '');
    // Dec 8 (89zzzzzza_activity.py): things that run but are not work (a chat's wait loop, an open editor, a server left running
    // for days) and the always-on programs, so nothing on the PC is hidden and the PC is still "idle" when only these run
    const also = (p.also || []).length ? `<div class="small dim" style="padding:4px 0;border-top:1px dashed var(--line,#333)">Also running, not counted as work: ${p.also.map(esc).join(' · ')}</div>` : '';
    const svc = (p.services || []).length ? `<div class="small dim" style="padding:2px 0" title="Programs that are always on. They are never shown as jobs.">Always on: ${p.services.map(esc).join(', ')}</div>` : '';
    return `<div class="card" style="margin:0">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><b><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${dot};margin-right:6px"></span>${esc(p.label || p.name)}</b>
        <span class="small">${p.w != null ? Math.round(p.w) + ' W · ' + (p.a ?? p.w / 120).toFixed(2) + ' A' : ''}</span></div>
      <div class="small dim">${esc(p.name)} · ${esc(state)}${p.online && p.cpu != null ? ' · CPU ' + Math.round(p.cpu) + '%' : ''}${p.temp != null ? ' · ' + Math.round(p.temp) + '°C' : ''}</div>
      ${p.error ? '<div class="small" style="color:var(--bad,#d78)">' + esc(p.error) + '</div>' : ''}
      ${board}
      ${jobs.map(job).join('') || (p.online ? '<div class="small dim" style="padding:5px 0;border-top:1px dashed var(--line,#333)">Nothing running.</div>' : '')}
      ${also}${svc}
      ${cards ? '<div style="margin-top:6px">' + cards + '</div>' : ''}
      ${eng ? '<div style="margin-top:4px">' + eng + '</div>' : ''}</div>`;
  }

  // Neuron rollout (Nov 27): a new Neuron goes to one PC first; this shows it and the button that sends it to every PC
  let R = null, rAt = 0;
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function roll() {
    const box = $e('stRoll'); if (!box) return;
    if (Date.now() - rAt > 15000) { rAt = Date.now(); try { const r = await fetch('/api/x/status/rollout'); if (r.ok) R = await r.json(); } catch (e) {} }
    if (!R || !R.held) { box.style.display = 'none'; return; }
    box.style.display = '';
    box.innerHTML = `<b>Neuron auto-update is off.</b> ${R.older.length} PC${R.older.length > 1 ? 's are' : ' is'} on an older Neuron than ${esc(R.package)} (${R.older.map(esc).join(', ')}).
      A new Neuron goes to one PC first; when it works there, send it on.
      <button class="btn go" id="stRollGo" style="margin-left:8px">Send ${esc(R.package)} to all PCs</button>`;
    $e('stRollGo').onclick = async () => {
      if (!confirm('Turn Neuron auto-update back on? Every PC updates to ' + R.package + ' when it is idle.')) return;
      let b = {action: 'rollout', user: ws().user, pin: ws().pin}, r = await fetch('/api/x/status', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}), j = await r.json();
      if (j.error && /PIN/i.test(j.error)) { const v = prompt('This workspace has a PIN. Enter it:'); if (v === null) return; b.pin = v;
        try { if (typeof WS !== 'undefined') WS.pin = v; } catch (x) {} r = await fetch('/api/x/status', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); j = await r.json(); }
      if (j.error) alert(j.error); else { R = j.rollout; roll(); }
    };
  }

  // Dec 1: Stop build on a Unity build / batch job row (POST /api/x/unitystop, owner only, PIN like the rollout button)
  async function unityStop(bt) {
    if (!confirm('Stop the Unity build "' + (bt.dataset.name || '?') + '"' + (bt.dataset.pc === 'hub' ? ' on the Dell' : ' on ' + bt.dataset.pc) + '?\nOnly the build and the processes it started are stopped; an open Unity editor is not touched. Its build claim is let go.')) return;
    bt.disabled = true; bt.textContent = 'Stopping...';
    const post = b => fetch('/api/x/unitystop', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}).then(r => r.json());
    try {
      let b = {pc: bt.dataset.pc, pid: +bt.dataset.pid || 0, user: ws().user, pin: ws().pin}, j = await post(b);
      if (j.error && /PIN/i.test(j.error)) { const v = prompt('This workspace has a PIN. Enter it:'); if (v === null) { bt.disabled = false; bt.textContent = 'Stop build'; return; } b.pin = v;
        try { if (typeof WS !== 'undefined') WS.pin = v; } catch (x) {} j = await post(b); }
      alert(j.error || j.message || 'Done.');
    } catch (e) { alert('Could not stop: ' + e); }
    busy = false; load();
  }
  document.addEventListener('click', e => { const bt = e.target.closest && e.target.closest('button.stUStop'); if (bt && !bt.disabled) unityStop(bt); });

  function draw() {
    roll();
    if (!S || !$e('stTop')) return;
    const w = Object.entries(S.waiting || {}).filter(([, n]) => n).map(([k, n]) => `${esc(k)} <b>${n}</b>`).join(' · ');
    $e('stTop').innerHTML = `<b>${S.working}</b> of ${S.online} PCs working · <b>${S.jobs}</b> job${S.jobs === 1 ? '' : 's'} running · waiting: ${w || 'nothing'} <span class="small dim">(${esc(S.at)})</span>`;
    $e('stPcs').innerHTML = (S.pcs || []).map(pc).join('');
  }

  // ---- NODES tiles: a thin bar and a hover line for each busy PC
  function tiles() {
    const r = $e('lbRail'); if (!r || !S) return;
    r.querySelectorAll('button.tile').forEach(t => {
      const id = t.dataset.n === '' ? 'hub' : t.dataset.n;
      const p = (S.pcs || []).find(x => x.id === id); let bar = t.querySelector('.stBar');
      const jobs = (p && p.jobs) || [];
      if (!jobs.length) { if (bar) bar.remove(); if (t.dataset.stTitle) { t.title = t.dataset.stTitle; delete t.dataset.stTitle; } return; }
      const j = jobs.find(x => x.pct != null) || jobs[0];
      if (!bar) { bar = document.createElement('span'); bar.className = 'stBar';
        bar.style.cssText = 'position:absolute;left:3px;right:3px;bottom:2px;height:4px;border-radius:2px;background:rgba(255,255,255,.55);overflow:hidden;pointer-events:none';
        bar.innerHTML = '<span style="display:block;height:100%"></span>'; if (getComputedStyle(t).position === 'static') t.style.position = 'relative'; t.appendChild(bar); }
      const fill = bar.firstChild; fill.style.width = (j.pct == null ? 100 : Math.max(4, j.pct)) + '%';
      fill.style.background = '#10161d'; fill.style.opacity = j.pct == null ? '.35' : j.est ? '.7' : '1';      /* dark on the light tile colours */
      if (!t.dataset.stTitle) t.dataset.stTitle = t.title || '';
      t.title = (p.label || p.name) + ' - ' + jobs.map(x => [x.kind + ' ' + x.name, x.model, pctTxt(x), leftTxt(x)].filter(Boolean).join(' · ')).join('\n');
    });
  }

  async function load() {
    if (busy) return; busy = true;
    try { const r = await fetch('/api/x/status'); if (r.ok) { S = await r.json(); tiles(); const sec = $e('status'); if (sec && sec.classList.contains('show')) draw(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addPage()) clearInterval(t); }, 500); setTimeout(() => clearInterval(t), 30000);
  const watchRail = setInterval(() => { const r = $e('lbRail'); if (!r) return; clearInterval(watchRail); new MutationObserver(() => tiles()).observe(r, {childList: true}); }, 700);
  let last = 0;                                  // page open: every 3 s; otherwise every 6 s for the tiles
  setInterval(() => { if (document.hidden) return; const sec = $e('status'); if ((sec && sec.classList.contains('show')) || Date.now() - last > 6000) { last = Date.now(); load(); } }, 3000); setTimeout(load, 800);
})();
