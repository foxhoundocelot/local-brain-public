// x_unityci.js - "Build & test runner" card on the Jobs page (parts\94wa_unityci.py, Dec 8 2026): watched Unity project repos,
// a build + EditMode / PlayMode tests after each new commit (or by hand), green / red results with test counts.
// Every change asks the hub (POST /api/x/unityci); the command lines are shown before anything runs.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {passed: 'var(--ok,#6c6)', failed: 'var(--bad,#d78)', error: 'var(--bad,#d78)', waiting: '#b0a0d8', sent: 'var(--heat,#f90)', cancelled: '#888'};
  const WORD = {passed: 'passed', failed: 'failed', error: 'did not run', waiting: 'waiting', sent: 'running', cancelled: 'cancelled'};
  const pill = s => `<span style="display:inline-block;min-width:80px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#888'};color:#000;font-weight:600;font-size:12px">${esc(WORD[s] || s || 'never run')}</span>`;
  let S = null, busy = false, branches = null, openRun = new Set(), openCmd = new Set(), openDet = new Set();

  function addCard() {
    if ($e('uciCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'uciCard';
    c.innerHTML = `<h3 style="margin-top:0">Build &amp; test runner <span class="small dim" style="font-weight:normal">Unity projects: a build and the tests after every new commit</span></h3>
      <p class="note" style="margin:-4px 0 10px">Pick a Unity project folder and the branch to watch. When that branch gets a new commit (a merge or a commit),
        Local-Brain builds the game and runs its EditMode and PlayMode tests on the PC the folder is on, in a free Unity slot of the task runner,
        and holds that PC's Unity on the Callosum board while it runs. Watched builds wait until that PC is idle. Nothing is pulled or switched in the folder:
        it builds what is checked out there. Results stay in Logs\\unity-ci.jsonl and the last line shows on the wall panel's Task runner tile.</p>
      <div id="uciErr"></div><div id="uciTop"></div>
      <h4 style="margin:12px 0 6px">Watched projects</h4><div id="uciRepos"></div>
      <details id="uciAddBox" style="margin-top:10px"><summary><b>Watch a project</b></summary><div id="uciAdd" style="margin-top:8px"></div></details>
      <h4 style="margin:14px 0 6px">Last results</h4><div id="uciHist"></div>`;
    const after = sec.querySelector('#glNew') ? sec.querySelector('#glNew').closest('.card') : null;
    if (after && after.nextSibling) sec.insertBefore(c, after.nextSibling); else sec.appendChild(c);
    drawAdd(true);
    $e('uciAddBox').addEventListener('toggle', () => { if ($e('uciAddBox').open) drawAdd(true); });      // the PC list as it is now
    return true;
  }

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, again) {
    try { const r = await fetch('/api/x/unityci', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {
        const v = prompt('This workspace has a PIN. Enter it to change the build & test runner:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, true);
      }
      if (j.error) alert(j.error); return j; } catch (e) { alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function drawTop() {
    $e('uciErr').innerHTML = (S.ok ? '' : `<p class="small" style="color:var(--warn,#e8c547)">Not ready: ${esc(S.why)}</p>`) +
      (S.error ? `<p class="small" style="color:var(--bad,#d78)">${esc(S.error)}</p>` : '') +
      (S.board ? '' : '<p class="small dim">The Callosum board is not here: builds run without a board hold.</p>');
    const run = (S.runs || []).filter(r => r.state === 'sent').length, wait = (S.runs || []).filter(r => r.state === 'waiting').length;
    $e('uciTop').innerHTML = `<div class="acts" style="gap:14px;align-items:center;flex-wrap:wrap">
      <label style="margin:0"><input type="checkbox" id="uciWatch" ${S.watch ? 'checked' : ''}> Watch for new commits</label>
      <label style="margin:0">look every <select id="uciPoll">${[2, 5, 10, 15, 30, 60].map(m => `<option value="${m}" ${m === S.poll_min ? 'selected' : ''}>${m} min</option>`).join('')}</select></label>
      <label style="margin:0">stop a run after <select id="uciTo">${[15, 30, 45, 60].map(m => `<option value="${m}" ${m === S.timeout_min ? 'selected' : ''}>${m} min</option>`).join('')}</select></label>
      <span><b>${run}</b> running · <b>${wait}</b> waiting</span>
      <button class="btn" id="uciCheck" title="Look at every watched branch now">Look for new commits now</button></div>
      <div class="small dim" style="margin-top:4px">Results folder on each PC: <code>${esc(S.out_root)}</code> · PCs with Unity: ${(S.pcs || []).map(p => esc(p.label) + ' (' + esc((p.unity || []).join(', ') || 'set in settings') + ')').join(' · ') || 'none yet'}</div>`;
    $e('uciWatch').onchange = e => post({action: 'watch', on: e.target.checked}).then(load);
    $e('uciPoll').onchange = e => post({action: 'watch', poll_min: +e.target.value}).then(load);
    $e('uciTo').onchange = e => post({action: 'watch', timeout_min: +e.target.value}).then(load);
    $e('uciCheck').onclick = () => { $e('uciCheck').textContent = 'Looking...'; post({action: 'check'}).then(load); };
  }

  function steps(r) {
    return [r.build === 'win64' ? 'Windows build' : r.build === 'method' ? 'build via ' + r.method : '', r.edit ? 'EditMode tests' : '', r.play ? 'PlayMode tests' : ''].filter(Boolean).join(' + ');
  }
  function drawRepos() {
    const R = S.repos || [];
    if (!R.length) { $e('uciRepos').innerHTML = '<p class="small dim">Nothing watched yet. Open "Watch a project" below.</p>'; return; }
    $e('uciRepos').innerHTML = `<div style="overflow-x:auto"><table class="tbl" style="width:100%"><tr><th>Project</th><th>Branch</th><th>PC</th><th>Does</th><th>Last result</th><th></th></tr>` + R.map(r => {
      const l = r.last || {}, a = (r.active || [])[0], c = r.command || {};
      const res = a ? pill(a.state) + `<div class="small dim">${esc(a.wait_why || a.why || '')}</div>`
        : pill(l.result) + (l.finished ? `<div class="small dim">${esc(l.finished)} · ${l.passed ?? 0}/${l.total ?? 0} tests passed${l.error ? ' · ' + esc(l.error) : ''}</div>` : '');
      return `<tr><td><b>${esc(r.path.split('\\').pop())}</b><div class="small dim">${esc(r.path)}</div>${r.watch_error ? `<div class="small" style="color:var(--warn,#e8c547)">${esc(r.watch_error)}</div>` : ''}</td>
        <td>${esc(r.branch)}<div class="small dim">${r.watch ? 'watched' : 'not watched'}${r.last_seen ? ' · at ' + esc(r.last_seen.slice(0, 8)) : ''}</div></td>
        <td>${esc(r.pc === 'hub' ? 'this PC' : r.pc)}</td><td class="small">${esc(steps(r))}<div class="dim">Unity: ${esc(r.unity || "the project's own")}</div></td>
        <td>${res}</td>
        <td><div style="display:flex;flex-wrap:wrap;gap:4px;max-width:240px"><button class="btn" style="padding:4px 9px" data-go="${esc(r.id)}" ${a ? 'disabled' : ''}>Build + test now</button>
          <button class="btn" style="padding:4px 9px" data-cmd="${esc(r.id)}">${openCmd.has(r.id) ? 'Hide' : 'What will run'}</button>
          <button class="btn" style="padding:4px 9px" data-w="${esc(r.id)}">${r.watch ? 'Stop watching' : 'Watch'}</button>
          <button class="btn" style="padding:4px 9px" data-rm="${esc(r.id)}">Remove</button></div></td></tr>` +
        (openCmd.has(r.id) ? `<tr><td colspan="6"><div class="small">${cmdHtml(c)}</div></td></tr>` : '');
    }).join('') + '</table></div>';
    const box = $e('uciRepos');
    box.querySelectorAll('[data-go]').forEach(b => b.onclick = async () => {
      const r = R.find(x => x.id === b.dataset.go), c = r.command || {};
      if (!confirm(`Build + test ${r.path} (${r.branch}) on ${c.pc}?\n\nIt will run, one after the other:\n\n${(c.lines || []).join('\n\n')}\n\nUnity: ${c.unity_why}\nBoard: ${c.board}`)) return;
      b.disabled = true; b.textContent = 'Queued...'; const j = await post({action: 'start', repo: r.id}); if (j.run && j.run.note) alert('Already ' + j.run.note.replace(/^already /, '') + '.'); load();
    });
    box.querySelectorAll('[data-cmd]').forEach(b => b.onclick = () => { const k = b.dataset.cmd; openCmd.has(k) ? openCmd.delete(k) : openCmd.add(k); drawRepos(); });
    box.querySelectorAll('[data-w]').forEach(b => b.onclick = () => { const r = R.find(x => x.id === b.dataset.w); post({action: 'set', repo: r.id, watch: !r.watch}).then(load); });
    box.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => { if (confirm('Stop watching this project? Its past results stay in the log.')) post({action: 'remove', repo: b.dataset.rm}).then(load); });
  }
  function cmdHtml(c) {
    if (c.error) return `<span style="color:var(--bad,#d78)">${esc(c.error)}</span>`;
    return `<div>On <b>${esc(c.pc)}</b>. Unity: ${esc(c.unity_why)}.</div><div>Board: ${esc(c.board)}. Git: ${esc(c.git)}.</div><div>Results in <code>${esc(c.out)}</code></div>
      <pre style="white-space:pre-wrap;margin:6px 0;font-size:11px">${esc((c.lines || []).join('\n'))}</pre>`;
  }

  function drawAdd(force) {
    const box = $e('uciAdd'); if (!box || (!force && box.contains(document.activeElement))) return;
    const P = (S && S.pcs) || [];
    const v = (id, d) => $e(id) ? $e(id).value : d, ck = (id, d) => $e(id) ? $e(id).checked : d;
    const cur = {path: v('uciPath', ''), pc: v('uciPc', '') || (P[0] || {}).pc || 'hub', unity: v('uciUnity', ''), build: v('uciBuild', 'win64'),
                 method: v('uciMethod', ''), edit: ck('uciEdit', true), play: ck('uciPlay', true)};
    if (P.length && !P.some(p => p.pc === cur.pc)) cur.pc = P[0].pc;          // the first draw (before the PC list came) said "hub"
    const pcInfo = P.find(p => p.pc === cur.pc) || {};
    box.innerHTML = `<div class="acts" style="gap:10px;flex-wrap:wrap;align-items:flex-end">
      <label>Project folder<input type="text" id="uciPath" style="width:360px" placeholder="D:\\Projects\\MyGame" value="${esc(cur.path)}"></label>
      <label>It is on<select id="uciPc">${P.length ? P.map(p => `<option value="${esc(p.pc)}" ${p.pc === cur.pc ? 'selected' : ''}>${esc(p.label)}</option>`).join('') : '<option value="hub">this PC (no Unity found yet)</option>'}</select></label>
      <button class="btn" id="uciFind">Find branches</button>
      <label>Branch<select id="uciBranch">${branches ? branches.branches.map(b => `<option ${b === branches.current ? 'selected' : ''}>${esc(b)}</option>`).join('') : '<option value="">(find branches first)</option>'}</select></label>
      <label>Unity<select id="uciUnity"><option value="">the project's own version</option>${(pcInfo.unity || []).map(x => `<option ${x === cur.unity ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label></div>
      <div class="acts" style="gap:14px;flex-wrap:wrap;align-items:center;margin-top:8px">
      <label style="margin:0">Build<select id="uciBuild">${[['win64', 'Windows player'], ['method', 'my build method'], ['none', 'no build']].map(o => `<option value="${o[0]}" ${o[0] === cur.build ? 'selected' : ''}>${o[1]}</option>`).join('')}</select></label>
      <input type="text" id="uciMethod" placeholder="MyBuild.PerformBuild" style="width:200px;display:${cur.build === 'method' ? '' : 'none'}" value="${esc(cur.method)}">
      <label style="margin:0"><input type="checkbox" id="uciEdit" ${cur.edit ? 'checked' : ''}> EditMode tests</label>
      <label style="margin:0"><input type="checkbox" id="uciPlay" ${cur.play ? 'checked' : ''}> PlayMode tests</label>
      <button class="btn" id="uciAddGo">Watch it</button><span class="small dim" id="uciAddMsg"></span></div>
      <p class="small dim" style="margin:6px 0 0">The first look only notes where the branch is; the first build comes with the next new commit, or press Build + test now.</p>`;
    $e('uciPc').onchange = () => { branches = null; drawAdd(true); };
    $e('uciBuild').onchange = e => { $e('uciMethod').style.display = e.target.value === 'method' ? '' : 'none'; };
    $e('uciFind').onclick = async () => {
      const path = $e('uciPath').value.trim(); if (!path) { alert('Type the project folder first.'); return; }
      $e('uciAddMsg').textContent = 'Asking git on that PC...';
      const j = await post({action: 'branches', pc: $e('uciPc').value, path}); $e('uciAddMsg').textContent = '';
      if (j.branches) { branches = j; drawAdd(true); }
    };
    $e('uciAddGo').onclick = async () => {
      const b = {action: 'add', path: $e('uciPath').value.trim(), pc: $e('uciPc').value, branch: $e('uciBranch').value, unity: $e('uciUnity').value,
                 build: $e('uciBuild').value, method: $e('uciMethod').value.trim(), edit: $e('uciEdit').checked, play: $e('uciPlay').checked};
      if (!b.branch) { alert('Press "Find branches" and pick one.'); return; }
      const j = await post(b); if (j.repo) { branches = null; $e('uciPath').value = ''; $e('uciAddBox').open = false; drawAdd(true); load(); }
    };
  }

  function drawHist() {
    const H = S.history || [];
    if (!H.length) { $e('uciHist').innerHTML = '<p class="small dim">No runs yet.</p>'; return; }
    $e('uciHist').innerHTML = `<div style="overflow-x:auto"><table class="tbl" style="width:100%"><tr><th>When</th><th>Project</th><th>Result</th><th>Tests</th><th>Build</th><th>Commit</th><th>Took</th></tr>` + H.map(h => {
      const t = h.tests || {}, tl = Object.keys(t).map(k => `${k === 'editmode' ? 'EditMode' : 'PlayMode'} ${t[k].passed}/${t[k].total}`).join(' · ');
      const row = `<tr data-h="${esc(h.id)}" style="cursor:pointer"><td>${esc(h.finished)}</td><td>${esc(h.name)} <span class="dim small">${esc(h.branch)} · ${esc(h.pc)}</span></td>
        <td>${pill(h.result)}</td><td>${h.total ? `<b>${h.passed}</b>/${h.total} passed${h.failed ? ` · <span style="color:var(--bad,#d78)">${h.failed} failed</span>` : ''}<div class="small dim">${esc(tl)}</div>` : '<span class="dim">--</span>'}</td>
        <td>${h.build ? (h.build.code === 0 ? 'ok' : `<span style="color:var(--bad,#d78)">exit ${esc(h.build.code)}</span>`) : '<span class="dim">--</span>'}</td>
        <td><code>${esc((h.commit || '').slice(0, 8))}</code></td><td>${Math.round((h.secs || 0) / 60)} min</td></tr>`;
      if (!openRun.has(h.id)) return row;
      return row + `<tr><td colspan="7" class="small">${h.error ? `<div style="color:var(--bad,#d78)">${esc(h.error)}</div>` : ''}
        <div>Why: ${esc(h.why)} · results: <code>${esc(h.out)}</code>${h.build && h.build.out ? ` · build: <code>${esc(h.build.out)}</code>` : ''}</div>
        ${(h.failures || []).length ? '<div><b>Failed tests</b><ul style="margin:2px 0">' + h.failures.map(f => `<li>${esc(f.platform)}: ${esc(f.name)}<div class="dim">${esc(f.message)}</div></li>`).join('') + '</ul></div>' : ''}
        ${(h.not_run || []).length ? `<div style="color:var(--bad,#d78)">Did not run: ${esc(h.not_run.join(', '))}</div>` : ''}
        ${(h.notes || []).map(n => `<div class="dim">${esc(n)}</div>`).join('')}
        <details data-d="${esc(h.id)}:ran" ${openDet.has(h.id + ':ran') ? 'open' : ''}><summary>What ran</summary><pre style="white-space:pre-wrap;font-size:11px">${esc((h.command || []).join('\n'))}</pre></details>
        <details data-d="${esc(h.id)}:log" ${openDet.has(h.id + ':log') ? 'open' : ''}><summary>End of the Unity logs</summary><pre style="white-space:pre-wrap;font-size:11px">${esc((h.log_tail || []).join('\n'))}</pre></details></td></tr>`;
    }).join('') + '</table></div>';
    $e('uciHist').querySelectorAll('details[data-d]').forEach(d => d.addEventListener('toggle', () => { d.open ? openDet.add(d.dataset.d) : openDet.delete(d.dataset.d); }));
    $e('uciHist').querySelectorAll('[data-h]').forEach(r => r.onclick = () => { const k = r.dataset.h; openRun.has(k) ? openRun.delete(k) : openRun.add(k); drawHist(); });
  }

  async function load() {
    if (!addCard()) return;
    const sec = $e('jobs'); if (!sec || !sec.classList.contains('show') || busy) return;
    busy = true;
    try { const r = await fetch('/api/x/unityci'); if (r.ok) { S = await r.json(); drawTop(); drawRepos(); if (!$e('uciAddBox').open) drawAdd(); drawHist(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addCard()) { clearInterval(t); load(); } }, 700); setTimeout(() => clearInterval(t), 60000);
  setInterval(load, 6000);
  document.addEventListener('click', e => { if (e.target && e.target.dataset && e.target.dataset.page === 'jobs') setTimeout(load, 80); });
})();
