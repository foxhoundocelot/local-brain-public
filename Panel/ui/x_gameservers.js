// x_gameservers.js - "Game servers" on the Jobs page (parts\94wg_gameservers.py, Dec 8): a playtest server on an idle PC.
// 3-step wizard (type -> build + port/map/players -> PC), the running list (address + copy, uptime, players, Stop), history, settings.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let S = null, step = 1, W = {}, builds = null, preview = null, busy = false, starting = false;

  function addCard() {
    if ($e('gsCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'gsCard';
    c.innerHTML = `<h3 style="margin-top:0">Game servers <span class="small dim" style="font-weight:normal">a playtest server on a PC nobody is using</span></h3>
      <p class="note" style="margin:-4px 0 10px">Pick a server type, a build and a free PC. Local-Brain starts the server there, holds that PC on the Callosum board while it runs,
        shows the address to give your players, and stops it by itself when nobody plays for a while, when the PC's owner starts using it, or after the time limit.</p>
      <div id="gsErr"></div><div id="gsRun"></div>
      <div style="border:1px solid var(--line,#333);border-radius:8px;padding:10px;margin:10px 0"><div id="gsWiz"></div></div>
      <details><summary class="small">History and settings</summary><div id="gsHist"></div><div id="gsSet" style="margin-top:8px"></div></details>`;
    sec.appendChild(c);
    return true;
  }

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/gameservers', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it to start or stop game servers:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      return j; } catch (e) { return {ok: false, error: 'Local-Brain did not answer: ' + e}; }
  }
  const copy = t => { try { navigator.clipboard.writeText(t); } catch (e) { prompt('Copy this address:', t); } };
  const ago = m => m == null ? '--' : m < 60 ? `${Math.round(m)} min` : `${Math.floor(m / 60)} h ${Math.round(m % 60)} min`;
  const type = () => (S.types || []).find(t => t.type === W.type);

  function drawRun() {
    $e('gsErr').innerHTML = (S.error ? `<p class="small" style="color:var(--bad,#d78)">${esc(S.error)}</p>` : '') +
      (S.nodes_on ? '' : '<p class="small" style="color:var(--warn,#e8c547)">Neurons are switched off (Neurons page): no game server can start.</p>');
    const run = S.running || [];
    if (!run.length) { $e('gsRun').innerHTML = '<p class="small dim">No game server running.</p>'; return; }
    $e('gsRun').innerHTML = `<table class="small" style="width:100%"><tr><th>Server</th><th>PC</th><th>Address for players</th><th>Up</th><th>Players</th><th>Auto-stop</th><th></th></tr>` +
      run.map(s => `<tr><td><b>${esc(s.title || s.type)}</b><div class="dim">${esc(s.state)}${s.note && s.note !== 'running' ? ' - ' + esc(s.note) : ''}</div></td><td>${esc(s.pc)}</td>
        <td>${s.address ? `<code>${esc(s.address)}</code> <button class="btn" data-copy="${esc(s.address)}">Copy</button>` : '--'}
            ${s.ts_address ? `<div>away: <code>${esc(s.ts_address)}</code> <button class="btn" data-copy="${esc(s.ts_address)}">Copy</button></div>` : ''}
            <div class="dim">${esc(s.protocol)} port ${esc(s.port)}</div></td>
        <td>${ago(s.uptime_min)}</td><td>${s.players == null ? '--' : s.players === 'traffic' ? 'someone<div class="dim">(guessed from traffic)</div>' : s.players === 'none' ? 'nobody<div class="dim">(guessed from traffic)</div>' : esc(s.players)}${s.idle_for_min > 1 ? `<div class="dim">nobody for ${ago(s.idle_for_min)}</div>` : ''}</td>
        <td class="dim">${esc(s.auto)}</td><td><button class="btn" data-stop="${esc(s.id)}">${s.state === 'running' ? 'Stop' : 'Clear'}</button></td></tr>
        <tr><td colspan="7" class="dim">runs: <code>${esc(s.command)}</code> · holds ${esc((s.holds || []).join(', '))}</td></tr>`).join('') + '</table>';
    $e('gsRun').querySelectorAll('[data-copy]').forEach(b => b.onclick = () => { copy(b.dataset.copy); b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy', 1500); });
    $e('gsRun').querySelectorAll('[data-stop]').forEach(b => b.onclick = async () => {
      if (!confirm('Stop this game server? Players on it are dropped.')) return;
      b.disabled = true; b.textContent = 'Stopping...';
      const j = await post({action: 'stop', id: b.dataset.stop}); if (!j.ok && j.error) alert(j.error); load(true); });
  }

  function stepHead() {
    const n = ['Server type', 'Build and settings', 'PC and start'];
    return `<div class="acts" style="gap:6px;margin-bottom:8px">${n.map((t, i) => `<span class="small" style="padding:2px 10px;border-radius:9px;${i + 1 === step ? 'background:var(--heat,#f90);color:#000;font-weight:600' : 'border:1px solid var(--line,#444)'}">${i + 1}. ${t}</span>`).join('')}</div>`;
  }

  function drawWiz() {
    const box = $e('gsWiz'); if (!box) return;
    if (document.activeElement && box.contains(document.activeElement) && document.activeElement.tagName !== 'BUTTON') return;   // don't redraw under the cursor
    const T = type();
    if (step === 1) {
      const ts = S.types || [];
      box.innerHTML = stepHead() + (ts.length ? ts.map(t => `<label style="display:block;margin:4px 0"><input type="radio" name="gsT" value="${esc(t.type)}" ${W.type === t.type ? 'checked' : ''}>
          <b>${esc(t.title)}</b> <span class="small dim">${esc(t.protocol)}, port ${t.port}</span><div class="small dim" style="margin-left:22px">${esc(t.what)}</div></label>`).join('') : '<p class="small">No server types: add a file to Panel\\gameservers.</p>') +
        `<div class="acts"><button class="btn" id="gsN1" ${W.type ? '' : 'disabled'}>Next</button></div>`;
      box.querySelectorAll('input[name=gsT]').forEach(r => r.onchange = () => { W = {type: r.value}; builds = null; drawWiz(); });
      const n = $e('gsN1'); if (n) n.onclick = () => { step = 2; loadBuilds(); drawWiz(); };
      return;
    }
    if (step === 2) {
      const fs = (builds && builds.files) || [];
      box.innerHTML = stepHead() + `<p class="small" style="margin:0 0 6px">Build files from <code>${esc((builds && builds.folder) || S.builds_folder || 'no builds folder set')}</code></p>
        ${builds && builds.note ? `<p class="small" style="color:var(--warn,#e8c547)">${esc(builds.note)}</p>` : ''}
        ${builds ? '' : '<p class="small dim">Looking in the folder...</p>'}
        ${fs.length ? `<select id="gsB" style="min-width:320px"><option value="">-- pick a build --</option>${fs.map(f => `<option value="${esc(f.file)}" ${W.build === f.file ? 'selected' : ''}>${esc(f.file)} (${f.size_mb} MB, ${esc(f.date)})</option>`).join('')}</select>` : ''}
        ${T && T.allow_pc_path ? `<div class="small" style="margin-top:6px">or a build already on that PC: <input id="gsP" placeholder="D:\\Servers\\MyGame\\Server.exe" style="width:300px" value="${esc(W.pc_path || '')}"></div>` : ''}
        <div class="acts" style="gap:12px;margin-top:8px;flex-wrap:wrap">
          ${!T || T.uses.includes('port') ? `<label class="small">Port <input id="gsPort" type="number" min="1024" max="65535" style="width:90px" value="${esc(W.port ?? (T ? T.port : 7777))}"></label>` : ''}
          ${!T || T.uses.includes('maxplayers') ? `<label class="small">Max players <input id="gsMax" type="number" min="1" max="${T ? T.maxplayers_cap : 64}" style="width:70px" value="${esc(W.maxplayers ?? (T ? T.maxplayers : 8))}"></label>` : ''}
          ${T && T.uses.includes('map') ? (T.maps.length ? `<label class="small">Map <select id="gsMap"><option value="">(the game's default)</option>${T.maps.map(m => `<option ${W.map === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select></label>`
              : `<label class="small">Map <input id="gsMap" placeholder="(the game's default)" style="width:140px" value="${esc(W.map ?? T.map)}"></label>`) : ''}
        </div>
        <div class="acts" style="margin-top:8px"><button class="btn" id="gsBk">Back</button> <button class="btn" id="gsN2">Next</button></div>`;
      const g = id => $e(id) ? $e(id).value.trim() : undefined;
      const keep = () => { W.build = g('gsB') || ''; W.pc_path = g('gsP') || ''; W.port = g('gsPort'); W.maxplayers = g('gsMax'); W.map = g('gsMap'); };
      ['gsB', 'gsP', 'gsPort', 'gsMax', 'gsMap'].forEach(id => { const el = $e(id); if (el) { el.oninput = keep; el.onchange = keep; } });
      $e('gsBk').onclick = () => { keep(); step = 1; drawWiz(); };
      $e('gsN2').onclick = () => { keep(); if (!W.build && !W.pc_path) { alert('Pick a build (or give a path on the PC).'); return; } step = 3; preview = null; drawWiz(); doPreview(); };
      return;
    }
    const pcs = S.pcs || [], idle = pcs.filter(p => p.idle), not = pcs.filter(p => !p.idle);
    box.innerHTML = stepHead() + (S.nodes_on ? '' : '<p class="small" style="color:var(--warn,#e8c547)">Neurons are switched off (Neurons page): no PC can host until they are on.</p>') + `<label class="small">PC <select id="gsPc"><option value="">-- pick a free PC --</option>${idle.map(p => `<option value="${esc(p.name)}" ${W.pc === p.name ? 'selected' : ''}>${esc(p.label)} (${esc(p.ip)})</option>`).join('')}</select></label>
      ${idle.length ? '' : '<span class="small" style="color:var(--warn,#e8c547)"> No PC is free right now.</span>'}
      ${T && T.gpu_choice ? `<label class="small" style="margin-left:12px"><input type="checkbox" id="gsGpu" ${W.gpu ? 'checked' : ''}> it uses the graphics card (hold the PC's cards too)</label>` : ''}
      ${not.length ? `<div class="small dim" style="margin-top:6px">Not free: ${not.map(p => `${esc(p.label)} (${esc(p.why)})`).join(' · ')}</div>` : ''}
      <div id="gsPrev" class="small" style="margin-top:8px"></div>
      <div class="acts" style="margin-top:8px"><button class="btn" id="gsBk">Back</button> <button class="btn" id="gsGo" ${W.pc && preview && preview.ok && !preview.why ? '' : 'disabled'}>${starting ? 'Starting...' : 'Start the server'}</button></div>`;
    drawPrev();
    $e('gsPc').onchange = () => { W.pc = $e('gsPc').value; doPreview(); };
    if ($e('gsGpu')) $e('gsGpu').onchange = () => { W.gpu = $e('gsGpu').checked; doPreview(); };
    $e('gsBk').onclick = () => { step = 2; drawWiz(); };
    $e('gsGo').onclick = async () => {
      starting = true; drawWiz();
      const j = await post(Object.assign({action: 'start'}, W));
      starting = false;
      if (!j.ok) { if (j.error) alert(j.error); drawWiz(); return; }
      step = 1; W = {}; preview = null; load(true);
      alert(`Started on ${j.pc}. Players connect to ${j.address}${j.ts_address ? ' (away from home: ' + j.ts_address + ')' : ''}.`);
    };
  }

  function drawPrev() {
    const b = $e('gsPrev'); if (!b) return;
    if (!preview) { b.innerHTML = '<span class="dim">Checking...</span>'; return; }
    if (preview.error) { b.innerHTML = `<span style="color:var(--bad,#d78)">${esc(preview.error)}</span>`; return; }
    b.innerHTML = `<b>What will run</b>${preview.pc ? ` on <b>${esc(preview.pc)}</b>` : ''}: <code>${esc(preview.command)}</code>
      <div class="dim">${esc(preview.protocol)} port ${esc(preview.port)} · ${preview.src === 'share' ? 'from the builds folder' : 'from that PC\'s own drive'} ·
        stops after ${Math.round(preview.idle_min)} min without players or ${preview.max_hours} h${preview.holds ? ' · holds ' + esc(preview.holds.join(', ')) + ' on the board' : ''}</div>
      ${preview.why ? `<div style="color:var(--warn,#e8c547)">${esc(preview.pc)} is not free: ${esc(preview.why)}</div>` : ''}
      <div class="dim">The first time, Windows on that PC may ask to let the server through its firewall: say yes there.</div>`;
    const go = $e('gsGo'); if (go) go.disabled = !(W.pc && preview.ok && !preview.why) || starting;
  }

  async function doPreview() { preview = null; drawPrev(); preview = await post(Object.assign({action: 'preview'}, W)); drawPrev(); }
  async function loadBuilds() {
    builds = null;
    try { const r = await fetch('/api/x/gameservers?builds=' + encodeURIComponent(W.type)); builds = await r.json(); } catch (e) { builds = {files: [], note: 'Local-Brain did not answer'}; }
    if (step === 2) drawWiz();
  }

  function drawHist() {
    const h = S.history || [];
    $e('gsHist').innerHTML = h.length ? `<table class="small" style="width:100%"><tr><th>When</th><th>Server</th><th>PC</th><th>Ran</th><th>How it ended</th></tr>` +
      h.map(s => `<tr><td>${esc(s.started_at)}</td><td>${esc(s.title || s.type)}</td><td>${esc(s.pc)}</td><td>${ago(s.uptime_min)}</td><td>${esc(s.state)}: ${esc(s.note)}</td></tr>`).join('') + '</table>'
      : '<p class="small dim">No game servers yet.</p>';
    const st = S.settings || {}, box = $e('gsSet');
    if (box.contains(document.activeElement)) return;
    box.innerHTML = `<div class="acts small" style="gap:12px;flex-wrap:wrap;align-items:center">
      <label>Stop after <input id="gsSi" type="number" min="1" style="width:60px" value="${esc(st.idle_min)}"> min without players</label>
      <label>Never longer than <input id="gsSh" type="number" min="0.1" step="0.5" style="width:60px" value="${esc(st.max_hours)}"> h</label>
      <label><input type="checkbox" id="gsSk" ${st.stop_on_input ? 'checked' : ''}> also stop when someone uses that PC's keyboard / mouse</label>
      <label>Builds folder <input id="gsSb" style="width:260px" placeholder="${esc(S.builds_folder || '\\\\PC\\share\\GameServers')}" value="${esc(st.builds)}"></label>
      <button class="btn" id="gsSs">Save</button></div>`;
    $e('gsSs').onclick = async () => { const j = await post({action: 'settings', idle_min: $e('gsSi').value, max_hours: $e('gsSh').value, stop_on_input: $e('gsSk').checked, builds: $e('gsSb').value.trim()});
      if (j.error) alert(j.error); load(true); };
  }

  async function load(force) {
    if (!addCard()) return;
    const sec = $e('jobs'); if (!sec || (!force && !sec.classList.contains('show')) || busy) return;
    busy = true;
    try { const r = await fetch('/api/x/gameservers'); if (r.ok) { S = await r.json(); drawRun(); if (step !== 2 || !$e('gsB')) drawWiz(); drawHist(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addCard()) { clearInterval(t); load(true); } }, 700); setTimeout(() => clearInterval(t), 30000);
  setInterval(load, 5000);
})();
