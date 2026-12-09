// x_drivehealth.js - Drive health (parts\94we_drivehealth.py, Dec 8 2026): a card on the Jobs page (CLUSTER) and a tile on the Status page.
// Every drive on every PC with green / amber / red, last checked, a small temperature trend, the warnings in plain words, which PCs
// lack smartctl (and how to add it), "Check all drives now", the nightly window and the warning limits. Read only on the PCs.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {ok: 'var(--ok,#6c6)', warn: 'var(--warn,#e8c547)', bad: 'var(--bad,#d78)', unknown: '#888'};
  const WORD = {ok: 'fine', warn: 'watch', bad: 'act now', unknown: 'no details'};
  const dot = lv => `<span title="${esc(WORD[lv] || lv)}" style="display:inline-block;width:11px;height:11px;border-radius:50%;background:${COL[lv] || '#888'};vertical-align:middle;margin-right:5px"></span>`;
  const ago = t => { if (!t) return 'never'; const s = Math.max(0, Date.now() / 1000 - t); return s < 90 ? 'just now' : s < 5400 ? Math.round(s / 60) + ' min ago' : s < 129600 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' days ago'; };
  const hr = h => { h = +h; return (h % 12 || 12) + (h < 12 ? ' AM' : ' PM'); };
  let S = null, busy = false, script = '', pick = '', dirty = false;   // pick: the PC chosen in the list; dirty: settings typed, not saved

  // a small line of the drive's temperature over its last checks (hover: each check's date and numbers); dots coloured by its level then
  function spark(tr) {
    const pts = (tr || []).filter(p => p.temp != null);
    if (pts.length < 2) return '<span class="small dim">' + (tr && tr.length ? tr.length + ' check' + (tr.length > 1 ? 's' : '') : '') + '</span>';
    const W = 90, H = 22, lo = Math.min(...pts.map(p => p.temp)) - 2, hi = Math.max(...pts.map(p => p.temp)) + 2;
    const xy = (p, i) => [Math.round(i * (W - 4) / (pts.length - 1)) + 2, Math.round(H - 2 - (H - 4) * (p.temp - lo) / Math.max(1, hi - lo))];
    const tip = pts.map(p => `${p.d}: ${Math.round(p.temp)} C${p.wear != null ? ', worn ' + Math.round(p.wear) + '%' : ''}${p.realloc ? ', ' + p.realloc + ' moved' : ''}${p.pending ? ', ' + p.pending + ' pending' : ''}`).join('\n');
    return `<svg width="${W}" height="${H}" style="vertical-align:middle"><title>${esc(tip)}</title><polyline fill="none" stroke="var(--lc-idle,#7a8fb8)" stroke-width="1.5" points="${pts.map((p, i) => xy(p, i).join(',')).join(' ')}"/>
      ${pts.map((p, i) => { const [x, y] = xy(p, i); return p.lvl && p.lvl !== 'ok' || i === pts.length - 1 ? `<circle cx="${x}" cy="${y}" r="2.5" fill="${COL[p.lvl] || '#888'}"/>` : ''; }).join('')}</svg>`;
  }

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/drivehealth', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      if (j.error) alert(j.error); return j; } catch (e) { alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function addCard() {
    const sec = $e('jobs'); if (!sec) return false;
    if (!$e('dhCard')) { const c = document.createElement('div'); c.className = 'card'; c.id = 'dhCard'; sec.appendChild(c); }
    return true;
  }
  function addTile() {
    const sec = $e('status'), top = $e('stTop'); if (!sec || !top) return false;
    if (!$e('dhTile')) { const c = document.createElement('div'); c.className = 'card'; c.id = 'dhTile'; top.parentNode.insertBefore(c, top.nextSibling); }
    return true;
  }

  function counts() {
    const c = S.counts || {};
    return `${dot('ok')}<b>${c.ok || 0}</b> fine &nbsp; ${dot('warn')}<b>${c.warn || 0}</b> to watch &nbsp; ${dot('bad')}<b>${c.bad || 0}</b> act now${c.unknown ? ` &nbsp; ${dot('unknown')}<b>${c.unknown}</b> no details` : ''}`;
  }

  function drawTile() {
    const t = $e('dhTile'); if (!t || !S) return;
    const w = S.warnings || [];
    t.style.borderColor = w.some(x => x.level === 'bad') ? 'var(--bad,#d78)' : w.length ? 'var(--warn,#e8c547)' : '';
    t.innerHTML = `<div class="acts" style="gap:12px;align-items:center;flex-wrap:wrap"><b>Drive health</b><span>${S.drives} drives: ${counts()}</span>
        <span class="small dim">last checked ${ago(S.last)}${S.running ? ' · checking ' + esc(S.step || '...') + ' now' : ''}</span>
        <button class="btn" id="dhGoJobs" style="margin-left:auto">Details on the Jobs page</button></div>
      ${w.slice(0, 4).map(x => `<div class="small" style="margin-top:4px">${dot(x.level)}<b>${esc(x.pc)}</b> · ${esc(x.drive)}: ${esc(x.text)}</div>`).join('')}
      ${w.length > 4 ? `<div class="small dim">and ${w.length - 4} more on the Jobs page</div>` : ''}`;
    $e('dhGoJobs').onclick = () => { const b = document.querySelector('nav button[data-page="jobs"]'); if (b) b.click(); setTimeout(() => { const c = $e('dhCard'); if (c) c.scrollIntoView({behavior: 'smooth'}); }, 300); };
  }

  function diskRow(d) {
    const bad = [d.realloc ? d.realloc + ' moved' : '', d.pending ? d.pending + ' pending' : '', d.unc ? d.unc + ' unfixed errors' : ''].filter(Boolean).join(', ');
    return `<tr style="border-top:1px dashed var(--line,#333)"><td style="white-space:nowrap">${dot(d.level)}</td>
      <td><b>${esc(d.model)}</b> <span class="small dim">${d.size_gb ? d.size_gb + ' GB ' : ''}${esc(d.media && d.media !== 'Unspecified' ? d.media : '')}${d.serial ? ' · ' + esc(d.serial) : ''}</span>
        ${(d.why || []).map(w => `<div class="small" style="color:${COL[d.level]}">${esc(w)}</div>`).join('')}
        ${!d.details ? '<div class="small dim">Only Windows\' basic health for this drive' + (d.health ? ': ' + esc(d.health) : '') + '.</div>' : ''}
        ${d.smart_note ? `<div class="small dim">${esc(d.smart_note)}</div>` : ''}</td>
      <td class="small">${d.temp != null ? Math.round(d.temp) + ' C' : '--'}</td><td class="small">${d.wear != null ? 'worn ' + Math.round(d.wear) + '%' : '--'}</td>
      <td class="small">${bad || (d.realloc === 0 || d.pending === 0 || d.unc === 0 ? 'no bad spots' : '--')}</td><td class="small">${d.hours ? Math.round(d.hours / 24) + ' days on' : ''}</td>
      <td>${spark(d.trend)}</td></tr>`;
  }

  function pcBox(p) {
    const st = p.state === 'ok' ? `checked ${ago(p.checked)}` : p.state === 'never' ? 'not checked yet' : `last try ${ago(p.tried)}: ${esc(p.note || p.state)}${p.checked ? ' · last answer ' + ago(p.checked) : ''}`;
    return `<div style="border:1px solid var(--line,#333);border-left:5px solid ${COL[p.level] || '#888'};border-radius:6px;padding:8px 10px">
      <div><b>${esc(p.name)}</b>${p.hub ? ' <span class="small dim">(this hub)</span>' : ''} <span class="small dim">· ${st}</span></div>
      ${p.now ? `<div class="small" style="color:var(--warn,#e8c547)">Right now: ${esc(p.now)}. It is skipped until that changes.</div>` : ''}
      ${p.hint ? `<div class="small" style="margin:4px 0;padding:4px 6px;border-radius:4px;background:rgba(232,197,71,.12)"><b>No smartctl here.</b> ${esc(p.hint)}</div>` : ''}
      ${p.admin_hint ? `<div class="small dim">${esc(p.admin_hint)}${p.smart_blocked ? ' (smartctl could not open ' + p.smart_blocked + ' drive' + (p.smart_blocked > 1 ? 's' : '') + '.)' : ''}</div>` : ''}${p.trimmed ? `<div class="small dim">This PC has so many drives that some SMART details were left out of its answer.</div>` : ''}
      ${(p.disks || []).length ? `<table style="width:100%;border-collapse:collapse;margin-top:4px"><tr class="small dim"><th></th><th style="text-align:left">drive</th><th>temp</th><th>wear</th><th>bad spots</th><th>age</th><th>trend</th></tr>${p.disks.map(diskRow).join('')}</table>` : ''}</div>`;
  }

  function drawCard() {
    const c = $e('dhCard'); if (!c || !S) return;
    const st = S.settings || {}, last = (S.runs || [])[0];
    const opts = (v) => Array.from({length: 24}, (_, h) => `<option value="${h}" ${+v === h ? 'selected' : ''}>${hr(h)}</option>`).join('');
    const keepOpen = $e('dhSet') && $e('dhSet').open, keepScript = $e('dhScr') && $e('dhScr').open;
    c.innerHTML = `<h3 style="margin-top:0">Drive health <span class="small dim" style="font-weight:normal">SMART check of every drive on every PC, read only</span></h3>
      <p class="note" style="margin:-4px 0 8px">Each PC is asked, through its Neuron, to read its drives' health: Windows' disk health (Get-PhysicalDisk, Get-StorageReliabilityCounter) and,
        where it is installed, smartctl (worn-out and unreadable spots, wear, temperature). Nothing is installed, changed or written on the PCs. Offline and paused PCs
        (a game, Unity or Blender running) are skipped and named. Trend kept in <code>Logs\\drive-health.json</code>.</p>
      ${S.error ? `<p class="small" style="color:var(--bad,#d78)">${esc(S.error)}</p>` : ''}
      <div class="acts" style="gap:12px;align-items:center;flex-wrap:wrap">
        <span>${S.drives} drives: ${counts()}</span>
        <span class="small dim">last checked ${ago(S.last)}</span>
        ${S.running ? `<span style="color:var(--heat,#f90)">Checking ${esc(S.step || '...')} now...</span>` : ''}
        <select id="dhPc" style="width:auto"><option value="">All PCs</option>${(S.pcs || []).filter(p => !p.gone).map(p => `<option value="${esc(p.name)}" ${pick === p.name ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>
        <button class="btn go" id="dhGo" ${S.running ? 'disabled' : ''}>${pick ? 'Check ' + esc(pick) + ' now' : 'Check all drives now'}</button></div>
      ${last ? `<div class="small" style="margin:6px 0">Last check (${esc(last.by)}, ${ago(last.started)}): ${esc(last.text)}</div>` : ''}
      ${(S.no_smartctl || []).length ? `<div class="small" style="margin:6px 0;color:var(--warn,#e8c547)">No smartctl on: ${S.no_smartctl.map(esc).join(', ')} (basic health only there; see each PC below for how to add it).</div>` : ''}
      <details id="dhSet" ${keepOpen ? 'open' : ''} style="margin:6px 0"><summary class="small">Nightly check and warning limits</summary>
        <div class="acts" style="gap:10px;align-items:center;flex-wrap:wrap;margin-top:6px">
          <label style="margin:0"><input type="checkbox" id="dhAuto" ${st.dh_auto ? 'checked' : ''}> Check every night</label>
          <span class="small">between <select id="dhFrom" style="width:auto">${opts(st.dh_from)}</select> and <select id="dhTo" style="width:auto">${opts(st.dh_to)}</select>, when the cluster is idle</span></div>
        <div class="acts" style="gap:10px;align-items:center;flex-wrap:wrap;margin-top:6px">
          <span class="small">Wear: amber at <input id="dhWw" type="number" min="1" max="100" style="width:60px" value="${st.dh_wear_warn}">%, red at <input id="dhWb" type="number" min="1" max="100" style="width:60px" value="${st.dh_wear_bad}">%</span>
          <span class="small">Hard disk temp: amber <input id="dhHw" type="number" min="30" max="100" style="width:60px" value="${st.dh_hdd_warn}"> red <input id="dhHb" type="number" min="30" max="100" style="width:60px" value="${st.dh_hdd_bad}"> C</span>
          <span class="small">SSD temp: amber <input id="dhSw" type="number" min="30" max="100" style="width:60px" value="${st.dh_ssd_warn}"> red <input id="dhSb" type="number" min="30" max="100" style="width:60px" value="${st.dh_ssd_bad}"> C</span>
          <button class="btn" id="dhSave">Save</button></div>
        <div class="small dim" style="margin-top:4px">Tonight: ${Object.entries(S.night_done || {}).filter(([, v]) => v === S.tonight).map(([k]) => esc(k)).join(', ') || 'no PC checked yet'}${S.idle_why ? ' · waiting: ' + esc(S.idle_why) : ''}</div></details>
      <details id="dhScr" ${keepScript ? 'open' : ''} style="margin:6px 0"><summary class="small">Show the exact script each PC runs</summary><pre class="small" style="max-height:260px;overflow:auto;white-space:pre-wrap">${esc(script || 'loading...')}</pre></details>
      <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:10px;margin-top:8px">${(S.pcs || []).map(pcBox).join('')}</div>`;
    $e('dhGo').onclick = async () => { const pc = $e('dhPc').value; const j = await post({action: 'check', pc}); if (j.text) { const b = $e('dhGo'); b.disabled = true; b.textContent = 'Checking...'; } setTimeout(load, 1500); };
    $e('dhPc').onchange = () => { pick = $e('dhPc').value; $e('dhGo').textContent = pick ? 'Check ' + pick + ' now' : 'Check all drives now'; };
    $e('dhSet').querySelectorAll('input,select').forEach(x => x.addEventListener('input', () => { dirty = true; }));
    $e('dhSave').onclick = async () => {
      const n = id => +$e(id).value;
      const j = await post({action: 'settings', settings: {dh_auto: $e('dhAuto').checked, dh_from: n('dhFrom'), dh_to: n('dhTo'), dh_wear_warn: n('dhWw'), dh_wear_bad: n('dhWb'),
                                                          dh_hdd_warn: n('dhHw'), dh_hdd_bad: n('dhHb'), dh_ssd_warn: n('dhSw'), dh_ssd_bad: n('dhSb')}});
      if (j.ok) { dirty = false; $e('dhSave').textContent = 'Saved'; setTimeout(load, 500); }
    };
    $e('dhScr').ontoggle = async () => { if ($e('dhScr').open && !script) { try { const r = await fetch('/api/x/drivehealth?script=1'); script = (await r.json()).script || ''; drawCard(); } catch (e) {} } };
  }

  const showing = id => { const s = $e(id); return s && s.classList.contains('show'); };
  async function load() {
    if (busy) return; busy = true;
    try { const r = await fetch('/api/x/drivehealth'); if (r.ok) { S = await r.json(); addCard(); addTile(); drawTile();
      const c = $e('dhCard'), editing = c && c.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName);
      if (!editing && !dirty) drawCard(); } } catch (e) {}           // never wipe settings that are typed but not saved yet
    busy = false;
  }
  const t = setInterval(() => { if (addCard() && addTile()) { clearInterval(t); load(); } }, 700); setTimeout(() => clearInterval(t), 30000);
  let lastAt = 0;              // Jobs or Status open: every 5 s (every 2 s while a check runs); otherwise once a minute
  setInterval(() => { if (document.hidden) return; const open = showing('jobs') || showing('status'); const every = !open ? 60000 : S && S.running ? 2000 : 5000;
    if (Date.now() - lastAt >= every) { lastAt = Date.now(); load(); } }, 1000);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav button[data-page="jobs"], nav button[data-page="status"]'); if (b) setTimeout(load, 100); });
})();
