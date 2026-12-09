// x_codechecks.js - the Code Inspector card on the Jobs page (parts\94wf_codechecks.py, code-checks workload, Dec 8).
// Last run of each check (green / amber / red / grey = tool missing), counts, details you can open, history, "Run checks now",
// the nightly hours, and which tools are missing with how to install them. It only reads the code; it never changes a file.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {green: 'var(--ok,#6c6)', amber: 'var(--warn,#e8c547)', red: 'var(--bad,#d78)', error: 'var(--bad,#d78)', grey: '#888'};
  const WORD = {green: 'fine', amber: 'warnings', red: 'problems', error: 'check failed', grey: 'tool missing'};
  const dot = (s, t) => `<span title="${esc(t || WORD[s] || s || 'not run')}" style="display:inline-block;width:12px;height:12px;border-radius:6px;background:${COL[s] || '#555'};vertical-align:middle"></span>`;
  const pill = s => `<span style="display:inline-block;min-width:84px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#555'};color:#000;font-weight:600;font-size:12px">${esc(WORD[s] || s || 'not run yet')}</span>`;
  const ORDER = ['lint', 'tests', 'deps', 'secrets'];
  const SHORT = {lint: 'Lint', tests: 'Tests', deps: 'Packages', secrets: 'Secrets'};
  const COUNT = {files: 'files', errors: 'errors', warnings: 'warnings', total: 'tests', ran: 'ran', passed: 'passed', failed: 'failed',
                 skipped: 'left out', packages: 'packages', vulns: 'security holes', sources: 'package lists', findings: 'possible secrets'};
  const TOOL = {py_compile: 'Python compile check', patterns: 'pattern scan', 'run_all_tests.py': 'Run-All-Tests'};
  const took = s => (s || 0) < 60 ? `${Math.round(s || 0)} s` : `${Math.round(s / 60)} min`;
  let S = null, busy = false, open = new Set(), openSkip = new Set(), tilesSig = '';

  function addCard() {
    if ($e('ccCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;               // the Jobs page is made by ui\x_glia.js
    const d = document.createElement('div'); d.className = 'card'; d.id = 'ccCard';
    d.innerHTML = `<h3 style="margin-top:0">Code Inspector <span class="small dim" style="font-weight:normal">nightly checks on Local-Brain's own code. It only reads; it never changes a file.</span></h3>
      <div id="ccTop"></div><div id="ccMiss"></div><div id="ccTiles" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:10px;margin-top:8px"></div>
      <details style="margin-top:10px"><summary>History</summary><div id="ccHist"></div></details>
      <details style="margin-top:6px"><summary>What runs, exactly</summary><div id="ccWhat" class="small"></div></details>`;
    sec.appendChild(d);
    d.addEventListener('click', ev => {
      const t = ev.target.closest('[data-cc]'); if (!t) return;
      const a = t.dataset.cc;
      if (a === 'run') run(t.dataset.checks);
      if (a === 'open') { const k = t.dataset.k; open.has(k) ? open.delete(k) : open.add(k); draw(); }
    });
    d.addEventListener('toggle', ev => { const k = ev.target.dataset && ev.target.dataset.skip; if (k) ev.target.open ? openSkip.add(k) : openSkip.delete(k); }, true);
    d.addEventListener('change', ev => {
      const t = ev.target;
      if (t.id === 'ccNight') post({action: 'settings', nightly: t.checked});
      if (t.id === 'ccFrom' || t.id === 'ccTo') post({action: 'settings', from: +$e('ccFrom').value, to: +$e('ccTo').value});
      if (t.id === 'ccLimit') post({action: 'settings', test_limit_min: +t.value});
    });
    return true;
  }

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/codechecks', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it to run code checks:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      if (j.error) alert(j.error); setTimeout(load, 300); return j; } catch (e) { alert('Local-Brain did not answer: ' + e); return {}; }
  }
  async function run(which) {
    const quick = which === 'quick';
    const msg = quick ? 'Run the quick checks now (lint, package security, secret scan; no test suite)? Nothing is changed.'
                      : 'Run all code checks now? The test suite runs in a throw-away copy and can take a while. Nothing is changed.';
    if (!confirm(msg)) return;
    const j = await post({action: 'run', checks: quick ? ['lint', 'deps', 'secrets'] : ORDER});
    if (j.text && j.already) alert(j.text);
  }

  const hours = (sel) => Array.from({length: 24}, (_, h) => `<option value="${h}" ${h === sel ? 'selected' : ''}>${String(h).padStart(2, '0')}:00</option>`).join('');
  function drawTop() {
    const n = S.nightly || {};
    let st;
    if (S.running) st = `<b>Running:</b> ${esc(S.text || S.step)} ${S.pct != null ? '(' + S.pct + '%)' : ''} <span class="small dim">since ${new Date(S.started * 1000).toLocaleTimeString()}; the Callosum board shows lb-codechecks holding ${esc(S.board_hold)}</span>`;
    else if (!n.on) st = '<span class="dim">Nightly runs are off.</span>';
    else if (n.ran_today) st = 'Tonight\'s run is done.';
    else if (!n.in_window) st = `Next nightly run: between ${String(n.from).padStart(2, '0')}:00 and ${String(n.to).padStart(2, '0')}:00, when the hub is idle.`;
    else st = n.idle_why ? `Nightly run is waiting: ${esc(n.idle_why)}` : 'Nightly run starts within a few minutes.';
    $e('ccTop').innerHTML = `<div class="acts" style="gap:12px;align-items:center;flex-wrap:wrap">
      <button class="btn" data-cc="run" ${S.running || !S.tool_ok ? 'disabled' : ''}>Run checks now</button>
      <button class="btn" data-cc="run" data-checks="quick" ${S.running || !S.tool_ok ? 'disabled' : ''} title="Lint, package security and secret scan, without the test suite">Quick check</button>
      <label style="margin:0"><input type="checkbox" id="ccNight" ${n.on ? 'checked' : ''}> Every night between</label>
      <select id="ccFrom" style="width:auto;display:inline-block;margin:0">${hours(n.from)}</select> and <select id="ccTo" style="width:auto;display:inline-block;margin:0">${hours(n.to)}</select>
      <label style="margin:0" title="The test suite is stopped after this long">test time limit <select id="ccLimit" style="width:auto;display:inline-block;margin:0">${[30, 60, 90, 120, 180].map(m => `<option value="${m}" ${m === +n.test_limit_min ? 'selected' : ''}>${m} min</option>`).join('')}</select></label></div>
      <p class="small" style="margin:6px 0 0">${st}</p>
      ${S.error ? `<p class="small" style="color:var(--bad,#d78)">Last run: ${esc(S.error)}</p>` : ''}
      ${S.tool_ok ? '' : '<p class="small" style="color:var(--bad,#d78)">Tools\\code_checks.py is missing, so nothing can run.</p>'}`;
  }
  function drawMiss() {
    const m = S.missing || [];
    $e('ccMiss').innerHTML = !m.length ? '' : `<div class="note small" style="margin-top:8px"><b>Tools not installed</b> (the checks still run, with less):
      <ul style="margin:4px 0 0 18px">${m.map(x => `<li><b>${esc(x.tool)}</b> (for ${esc(x.for)}): ${esc(x.hint)}</li>`).join('')}</ul></div>`;
  }
  function itemsTable(c, d) {
    const it = (d && d.items) || [];
    if (!it.length) return '<p class="small dim">Nothing to list.</p>';
    let head, row;
    if (c === 'lint') { head = '<th>File</th><th>Line</th><th>What</th>'; row = x => `<td>${esc(x.file)}</td><td>${x.line}</td><td>${x.level === 'error' ? '<b style="color:var(--bad,#d78)">error</b> ' : ''}${esc(x.code)} ${esc(x.msg)}</td>`; }
    else if (c === 'tests') { head = '<th>Test</th><th>Result</th><th>Why</th>'; row = x => `<td>${esc(x.test)}</td><td>${x.ok ? 'pass' : '<b style="color:var(--bad,#d78)">FAIL</b>'} <span class="dim">${x.secs}s</span></td><td>${esc(x.why)}</td>`; }
    else if (c === 'deps') { head = '<th>Package</th><th>Problem</th><th>Fixed in</th>'; row = x => `<td>${esc(x.package)} ${esc(x.version)}</td><td>${esc(x.id)} <span class="dim">${esc(x.msg)}</span></td><td>${esc(x.fix)}</td>`; }
    else { head = '<th>File</th><th>Line</th><th>Looks like</th>'; row = x => `<td>${esc(x.file)}</td><td>${x.line}</td><td>${esc(x.rule)} <code>${esc(x.masked)}</code></td>`; }
    return `<div style="max-height:260px;overflow:auto"><table class="small" style="width:100%"><tr>${head}</tr>${it.map(x => `<tr>${row(x)}</tr>`).join('')}</table></div>` +
      (d.more ? `<p class="small dim">...and ${d.more} more in the report file.</p>` : '');
  }
  function drawTiles() {
    const per = S.per_check || {}, det = S.details || {};
    // redraw only when something changed, so open lists keep their place and scroll (the page asks every 5 s)
    const sig = JSON.stringify([per, Object.keys(det), S.running, S.step, [...open].sort()]);
    if (sig === tilesSig && $e('ccTiles').innerHTML) return;
    tilesSig = sig;
    $e('ccTiles').innerHTML = ORDER.map(c => {
      const r = per[c], d = det[c] || {};
      const cnt = r ? Object.entries(r.counts || {}).filter(([k]) => k !== 'files_copied').map(([k, v]) => `${esc(COUNT[k] || k)} <b>${v}</b>`).join(' · ') : '';
      const running = S.running && (S.checks_running || []).includes(c);
      return `<div style="border:1px solid var(--line,#333);border-radius:8px;padding:8px">
        <div style="display:flex;justify-content:space-between;align-items:center"><b>${esc(S.names[c] || c)}</b>${running && S.step === c ? '<span class="small" style="color:var(--heat,#f90)">running now</span>' : pill(r && r.state)}</div>
        <p class="small" style="margin:6px 0">${r ? esc(r.summary) : '<span class="dim">Not run yet.</span>'}</p>
        ${cnt ? `<p class="small dim" style="margin:0">${cnt}</p>` : ''}
        ${r ? `<p class="small dim" style="margin:2px 0">${esc(r.when)}${r.tool ? ' · ' + esc(TOOL[r.tool] || r.tool) : ''}</p>` : ''}
        ${d.note ? `<p class="small dim" style="margin:2px 0">${esc(d.note)}</p>` : ''}
        ${r ? `<button class="btn small" data-cc="open" data-k="${c}">${open.has(c) ? 'Hide details' : 'Details'}</button>` : ''}
        ${open.has(c) ? itemsTable(c, d) + (c === 'tests' && d.skipped && d.skipped.length ? `<details class="small" data-skip="${c}" ${openSkip.has(c) ? 'open' : ''}><summary>${d.skipped.length} left out on purpose</summary>${d.skipped.map(s => esc(s.test) + (s.why ? ' <span class="dim">(' + esc(s.why) + ')</span>' : '')).join('<br>')}</details>` : '')
          + (c === 'tests' && d.log ? `<p class="small dim">Full test output: <code>${esc(d.log)}</code></p>` : '') : ''}
      </div>`;
    }).join('');
  }
  function drawHist() {
    const h = S.history || [];
    $e('ccHist').innerHTML = !h.length ? '<p class="small dim">No runs yet.</p>' : `<table class="small" style="width:100%"><tr><th>When</th><th>Started by</th>${ORDER.map(c => `<th>${esc(SHORT[c])}</th>`).join('')}<th>Took</th></tr>` +
      h.map(e => `<tr><td>${esc(e.started)}</td><td>${esc(e.by)}${e.why === 'nightly' ? '' : ''}</td>${ORDER.map(c => { const r = (e.checks || {})[c]; return `<td>${r ? dot(r.state, r.summary) : '<span class="dim">-</span>'}</td>`; }).join('')}<td>${took(e.secs)}${e.error ? ' <span style="color:var(--bad,#d78)">' + esc(e.error) + '</span>' : ''}</td></tr>`).join('') + '</table>';
  }
  function drawWhat() {
    const det = S.details || {};
    const plan = S.plan || {};
    const planList = ORDER.map(c => `<li><b>${esc(S.names[c] || c)}</b>: ${esc(plan[c] || '')}</li>`).join('');
    const cmds = ORDER.map(c => (det[c] && det[c].commands || []).map(x => `<li><b>${esc(SHORT[c])}</b>: <code>${esc(x)}</code></li>`).join('')).join('');
    $e('ccWhat').innerHTML = `<p>On this PC only (the hub), in the folder <code>${esc(S.repo)}</code>. Lint now uses <b>${esc(TOOL[S.lint_tool] || S.lint_tool)}</b>.
      The tests run in a throw-away copy of the git-tracked files, so the live queue, logs and settings are never touched.
      The secret scan reads only git-tracked files, skips Keys\\, panel-config.json, remote.json and nodes.json, and never shows a value.
      Reports: Logs\\code-checks\\. You can also double-click <code>Tools\\Run-Code-Checks.bat</code>.</p><p>Next run:</p><ul>${planList}</ul>${cmds ? '<p>Last run, exact commands:</p><ul>' + cmds + '</ul>' : ''}`;
  }
  function draw() { if (!S || !addCard()) return; drawTop(); drawMiss(); drawTiles(); drawHist(); drawWhat(); }

  async function load() {
    const sec = $e('jobs'); if (!sec || !sec.classList.contains('show') || busy) return;
    const card = $e('ccCard');
    if (card && card.contains(document.activeElement) && document.activeElement.matches('select')) return;   // don't redraw a dropdown being used
    busy = true;
    try { const r = await fetch('/api/x/codechecks'); if (r.ok) { S = await r.json(); draw(); } } catch (e) {} finally { busy = false; }
  }
  const t = setInterval(() => { if (addCard()) { clearInterval(t); const b = document.querySelector('nav button[data-page="jobs"]'); if (b) b.addEventListener('click', () => setTimeout(load, 80)); } }, 700);
  setTimeout(() => clearInterval(t), 60000);
  setInterval(load, 5000);
})();
