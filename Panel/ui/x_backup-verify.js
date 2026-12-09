// x_backup-verify.js - the Backup Checker card on the Jobs page under CLUSTER (parts\94wd_backupverify.py, Dec 8).
// Last result, "Check N files now", nightly settings (on/off, files per night, hours), history (click a run for its files).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {pass: 'var(--ok,#6c6)', fail: 'var(--bad,#d78)', error: 'var(--warn,#e8c547)', match: 'var(--ok,#6c6)', readable: '#9fd3a8', FAILED: 'var(--bad,#d78)', running: 'var(--heat,#f90)'};
  const WORD = {pass: 'all good', fail: 'FAILED', error: 'could not run', match: 'same', readable: 'changed, opens fine', FAILED: 'FAILED', running: 'checking'};
  const pill = s => `<span style="display:inline-block;min-width:80px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#888'};color:#000;font-weight:600;font-size:12px">${esc(WORD[s] || s)}</span>`;
  const hours = sel => Array.from({length: 24}, (_, h) => `<option value="${h}" ${h === sel ? 'selected' : ''}>${h}:00</option>`).join('');
  let S = null, busy = false, openRun = '', drawnCfg = '', drawnItems = '';

  function addCard() {
    if ($e('bvCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'bvCard';
    c.innerHTML = `<h3 style="margin-top:0">Backup Checker <span class="small dim" style="font-weight:normal">does the nightly backup really open?</span></h3>
      <p class="note" id="bvPlan" style="margin:-4px 0 10px"></p>
      <div id="bvNow"></div>
      <div class="acts" style="gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0">
        <label style="margin:0">How many files <input id="bvN" type="number" min="1" max="200" value="10" style="width:60px"></label>
        <button class="btn" id="bvGo">Check 10 files now</button>
        <span class="small dim">Restores random files to a temp folder on this PC, compares them, deletes the temp folder. Takes a minute or two.</span></div>
      <details style="margin:6px 0"><summary>Nightly settings</summary><div id="bvCfg" style="margin:8px 0"></div></details>
      <div id="bvItems"></div>
      <h4 style="margin:12px 0 4px">History <span class="small dim" style="font-weight:normal">(click a recent run to see its files)</span></h4>
      <div id="bvHist"></div>`;
    sec.appendChild(c);
    $e('bvGo').onclick = () => { $e('bvGo').disabled = true; post({action: 'run', files: +$e('bvN').value || 10}).then(() => load(true)); };
    return true;
  }

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/backupverify', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it to start a backup check:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      if (j.error) alert(j.error); return j; } catch (e) { alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function goText() { const n = Math.max(1, Math.min(200, +$e('bvN').value || 10)); $e('bvGo').textContent = `Check ${n} file${n === 1 ? '' : 's'} now`; }

  function drawNow() {
    $e('bvPlan').textContent = S.plan + ' ' + S.never;
    const L = S.last;
    let h = '';
    if (S.running) h += `<p>${pill('running')} <b>${S.done}</b> of <b>${S.total || '?'}</b> files: ${esc(S.step)}</p>`;
    if (L) h += `<p>${pill(L.outcome)} <b>Last check ${esc(L.at)}</b> (${esc(L.why)}): ${esc(L.text)}</p>`;
    else if (!S.running) h += '<p class="dim">No check has run yet.</p>';
    if (!S.target) h += '<p class="small" style="color:var(--warn,#e8c547)">No backup location yet: set one on the Backups card first.</p>';
    const wait = S.waiting || (S.idle_why ? 'tonight it would wait: ' + S.idle_why : '');
    if (wait && !S.running) h += `<p class="small dim">${esc(wait)}</p>`;
    $e('bvNow').innerHTML = h;
    $e('bvGo').disabled = !!S.running || !S.target;
  }

  function drawCfg() {
    const c = S.cfg, sig = JSON.stringify(c);
    if (sig === drawnCfg && $e('bvCfg').innerHTML) return;          // don't redraw under the user's fingers
    drawnCfg = sig;
    if (!$e('bvN').dataset.touched) { $e('bvN').value = c.files; goText(); }
    $e('bvCfg').innerHTML = `<div class="acts" style="gap:14px;align-items:center;flex-wrap:wrap">
      <label style="margin:0"><input type="checkbox" id="bvOn" ${c.on ? 'checked' : ''}> Check every night</label>
      <label style="margin:0">Files per night <input id="bvFiles" type="number" min="1" max="200" value="${c.files}" style="width:60px"></label>
      <label style="margin:0">Between <select id="bvFrom">${hours(c.from)}</select> and <select id="bvTo">${hours(c.to)}</select></label>
      <button class="btn" id="bvSave">Save</button> <span class="small" id="bvSaved"></span></div>
      <p class="small dim" style="margin:6px 0 0">The same hour twice means: any hour, once a night.</p>
      <p class="small dim" style="margin:6px 0 0">It only starts when the cluster is idle: no backup running, no runner task, no Glia job, and no chat holding a part of the hub on the Callosum board. While it runs it holds the hub's CPU on the board.</p>`;
    $e('bvSave').onclick = () => post({action: 'settings', on: $e('bvOn').checked, files: +$e('bvFiles').value, from: +$e('bvFrom').value, to: +$e('bvTo').value})
      .then(j => { if (j.ok) { drawnCfg = ''; load(true).then(() => { const m = $e('bvSaved'); if (m) m.textContent = j.text || 'Saved.'; }); } });
  }

  function itemsTable(run) {
    const it = run.items || [];
    if (!it.length) return '';
    return `<table class="small" style="width:100%;border-collapse:collapse;margin-top:6px"><tr><th align="left">File</th><th align="left">Backup</th><th align="left">Result</th><th align="left">Why</th></tr>` +
      it.map(x => `<tr style="border-top:1px solid var(--line,#333)"><td>${esc(x.name)}</td><td class="dim">${esc(x.set)}</td><td>${pill(x.result)}</td><td>${esc(x.why)}</td></tr>`).join('') + '</table>';
  }

  function drawItems() {
    const L = S.last, sig = L ? L.id + '|' + L.outcome : '';
    if (sig === drawnItems) return;
    drawnItems = sig;
    $e('bvItems').innerHTML = L && L.items && L.items.length ? `<details ${L.outcome === 'fail' ? 'open' : ''}><summary>Files in the last check (${L.items.length})</summary>${itemsTable(L)}</details>` : '';
  }

  function drawHist() {
    const H = S.history || [];
    if (!H.length) { $e('bvHist').innerHTML = '<p class="dim small">Nothing yet.</p>'; return; }
    $e('bvHist').innerHTML = `<table class="small" style="width:100%;border-collapse:collapse"><tr><th align="left">When</th><th align="left">Result</th><th>Checked</th><th>Same</th><th>Changed</th><th>Failed</th><th align="left">Started</th><th>Took</th></tr>` +
      H.map(r => `<tr data-run="${esc(r.id)}" style="border-top:1px solid var(--line,#333);cursor:pointer"><td>${esc(r.at)}</td><td>${pill(r.outcome)}</td><td align="center">${r.checked}</td><td align="center">${r.match}</td><td align="center">${r.readable}</td><td align="center">${r.failed ? '<b style="color:var(--bad,#d78)">' + r.failed + '</b>' : 0}</td><td>${esc(r.why)}</td><td align="center">${r.secs}s</td></tr>` +
        (openRun === r.id ? `<tr><td colspan="8" id="bvRun"><span class="dim">loading...</span></td></tr>` : '')).join('') + '</table>';
    $e('bvHist').querySelectorAll('tr[data-run]').forEach(tr => tr.onclick = () => { openRun = openRun === tr.dataset.run ? '' : tr.dataset.run; drawHist(); });
    runDetail();
  }

  async function runDetail() {
    const box = $e('bvRun'); if (!box || !openRun) return;
    let j = {};
    try { const q = await fetch('/api/x/backupverify?run=' + encodeURIComponent(openRun)); j = await q.json(); } catch (e) {}
    const r = j.run;
    if (!$e('bvRun')) return;
    $e('bvRun').innerHTML = r ? (`<div>${esc(r.text)}</div>` + (r.items ? itemsTable(r) : '<div class="dim">(only the newest runs keep their file list)</div>')) : '<span class="dim">not found</span>';
  }

  async function load(force) {
    if (!addCard()) return;
    const sec = $e('jobs'); if (!sec || (!force && !sec.classList.contains('show')) || busy) return;
    busy = true;
    try { const r = await fetch('/api/x/backupverify'); if (r.ok) { const n = await r.json(); const histSig = JSON.stringify(n.history.map(x => x.id));
        const redrawHist = !S || histSig !== JSON.stringify(S.history.map(x => x.id)); S = n; drawNow(); drawCfg(); drawItems(); if (redrawHist) drawHist(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addCard()) { clearInterval(t); $e('bvN').addEventListener('input', e => { e.target.dataset.touched = '1'; goText(); }); load(true); } }, 700);
  setTimeout(() => clearInterval(t), 60000);
  setInterval(load, 5000);
})();
