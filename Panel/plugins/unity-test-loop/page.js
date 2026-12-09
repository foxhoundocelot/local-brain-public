// Game tests tab (unity-test-loop plug-in): pick a game, tick steps, Run, watch the steps, read the report.
(function () {
  const ID = 'plugin-unity-test-loop-testloop', API = '/api/p/unity-test-loop/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const MARK = {done: '✓', failed: '✗', running: '…', waiting: '○', skipped: '–'};
  const COL = {done: '#6fd3a0', failed: '#f07a7a', running: '#f2d06b', waiting: '#888', skipped: '#666'};
  let ST = null, pick = '', watch = null, timer = null;
  const get = async u => (await fetch(API + u)).json();
  const post = async b => (await fetch(API + 'do', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)})).json();

  function chart(series) {
    if (!series || series.length < 2) return '';
    const W = 560, H = 140, xs = series.map(p => p[0]), ys = series.map(p => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs) || 1, y1 = Math.max(60, ...ys);
    const pts = series.map(p => `${((p[0] - x0) / (x1 - x0 || 1) * (W - 40) + 35).toFixed(1)},${(H - 20 - p[1] / y1 * (H - 30)).toFixed(1)}`).join(' ');
    const y30 = (H - 20 - 30 / y1 * (H - 30)).toFixed(1);
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;background:rgba(0,0,0,.15);border-radius:6px">
      <line x1="35" x2="${W - 5}" y1="${y30}" y2="${y30}" stroke="#f07a7a" stroke-dasharray="4 4"/><text x="2" y="${y30}" fill="#f07a7a" font-size="10">30</text>
      <text x="2" y="14" fill="#aaa" font-size="10">${Math.round(y1)} fps</text><text x="${W - 60}" y="${H - 4}" fill="#aaa" font-size="10">${Math.round(x1)} s</text>
      <polyline points="${pts}" fill="none" stroke="#6fb1ff" stroke-width="1.5"/></svg>`;
  }

  function report(R) {
    const r = R.report || {};
    if (!r.exists) return `<div class="card">No results folder yet (${esc(r.folder || R.results)}).</div>`;
    const checks = r.checks || [], fails = checks.filter(c => !c.ok);
    let h = `<div class="card"><h3 style="margin-top:0">Result: <span style="color:${r.verdict === 'PASS' ? '#6fd3a0' : r.verdict === 'FAIL' ? '#f07a7a' : '#f2d06b'}">${
      r.verdict === 'PASS' ? 'everything passed' : r.verdict === 'FAIL' ? 'something failed' : 'look at the pictures'}</span></h3>
      ${(r.summary || []).map(s => `<div class="small">${esc(s)}</div>`).join('')}
      <div class="small">Results folder: ${esc(r.folder)}</div></div>`;
    if (checks.length) h += `<div class="card"><h3 style="margin-top:0">Checks (${checks.length - fails.length} passed, ${fails.length} failed)</h3>
      ${fails.concat(checks.filter(c => c.ok)).map(c => `<div style="color:${c.ok ? '#6fd3a0' : '#f07a7a'}">${c.ok ? '✓' : '✗'} ${esc(c.what)}</div>`).join('')}</div>`;
    if ((r.buildlog || []).length) h += `<div class="card"><h3 style="margin-top:0">Build problems</h3>${r.buildlog.map(b => `<div style="color:#f07a7a">${b.shader ? '<b>Shader:</b> ' : ''}${esc(b.line)}</div>`).join('')}</div>`;
    const f = r.fps || {};
    if ((f.series || []).length > 1 || Object.keys(f.numbers || {}).length) h += `<div class="card"><h3 style="margin-top:0">Speed (frames per second)</h3>
      ${Object.entries(f.numbers || {}).map(([k, v]) => `<span class="small" style="margin-right:12px">${esc(k)}: <b>${v}</b></span>`).join('')}
      ${chart(f.series)}<div class="small">Under the red line (30) feels choppy.</div></div>`;
    const m = r.findings;
    if (m && m.total) h += `<div class="card"><h3 style="margin-top:0">Map problems found: ${m.total}</h3>
      <table class="small"><tr><th>Town</th><th>Must fix</th><th>Should fix</th><th>Look at</th></tr>
      ${Object.entries(m.by_town).map(([t, n]) => `<tr><td>${esc(t)}</td><td>${n[0]}</td><td>${n[1]}</td><td>${n[2]}</td></tr>`).join('')}</table>
      <details><summary class="small">Every problem, worst first</summary>${m.rows.map(x => `<div class="small">${'!'.repeat(x.sev)} ${esc(x.town)}: ${esc(x.type)}, ${esc(x.what)} - ${esc(x.detail)}
      ${x.shot ? `<a href="${API}file?id=${encodeURIComponent(R.id)}&f=${encodeURIComponent(x.shot)}" target="_blank">picture</a>` : ''}</div>`).join('')}</details></div>`;
    const v = r.video;
    if (v && v.flags.length) h += `<div class="card"><h3 style="margin-top:0">Video check flags (${v.flags.length})</h3>
      ${v.flags.map((x, i) => `<div style="margin:4px 0"><b>${esc(x.time)}</b> ${esc(x.what)} <span class="small">${esc(x.sure)} · ${esc(x.section)}</span>
        ${x.log ? `<button class="btn sm" data-frame="${i}">See the frame</button>` : ''}<div id="utlFr${i}"></div></div>`).join('')}</div>`;
    else if (v) h += `<div class="card">Video check: nothing flagged.</div>`;
    if ((r.shots || []).length) h += `<div class="card"><h3 style="margin-top:0">Pictures (${r.shots.length})</h3><div style="display:flex;flex-wrap:wrap;gap:6px">
      ${r.shots.map(s => `<a href="${API}file?id=${encodeURIComponent(R.id)}&f=${encodeURIComponent(s)}" target="_blank"><img loading="lazy" style="width:180px;border-radius:4px" title="${esc(s)}" src="${API}file?id=${encodeURIComponent(R.id)}&f=${encodeURIComponent(s)}"></a>`).join('')}</div></div>`;
    return h;
  }

  async function showRun(id) {
    const el = document.getElementById('utlRun'); if (!el) return;
    const R = await get('run?id=' + encodeURIComponent(id));
    if (R.error) { el.innerHTML = `<div class="card">${esc(R.error)}</div>`; return; }
    const live = !['done', 'failed', 'stopped', 'PC busy'].includes(R.status);
    el.innerHTML = `<div class="card"><h3 style="margin-top:0">${esc(R.name)} <span class="small">${esc(R.started)} · ${esc(R.status)}</span></h3>
      ${R.steps.map(s => `<div><span style="color:${COL[s.state]};display:inline-block;width:1.4em">${MARK[s.state] || '?'}</span>${esc(s.title)} <span class="small">${esc(s.note || '')}</span>
        ${s.out ? `<details><summary class="small">what it said</summary><pre style="white-space:pre-wrap;max-height:240px;overflow:auto">${esc(s.out)}</pre></details>` : ''}</div>`).join('')}
      ${live ? `<div class="acts"><button class="btn sm" id="utlStop">Stop after this step</button></div>` : ''}
      <details><summary class="small">Log</summary><pre style="white-space:pre-wrap;max-height:200px;overflow:auto">${esc((R.log || []).join('\n'))}</pre></details></div>
      ${live ? '' : report(R)}`;
    const sb = el.querySelector('#utlStop'); if (sb) sb.onclick = async () => { const r = await post({action: 'stop', id}); alert(r.message || r.error); };
    el.querySelectorAll('button[data-frame]').forEach(b => b.onclick = async () => {
      const x = R.report.video.flags[+b.dataset.frame];
      const fr = await get(`frame?id=${encodeURIComponent(id)}&dir=${encodeURIComponent(x.dir || '.')}&t=${encodeURIComponent(x.log)}`);
      const box = el.querySelector('#utlFr' + b.dataset.frame);
      box.innerHTML = fr.error ? esc(fr.error) : `<img style="max-width:480px;border-radius:4px" src="${API}file?id=${encodeURIComponent(id)}&f=${encodeURIComponent(fr.f)}">
        <div class="small">${esc(fr.f)} · ${esc(fr.real)} s${fr.scene ? ' · ' + esc(fr.scene) : ''}</div>`;
    });
    clearTimeout(timer); if (live && document.getElementById(ID)) timer = setTimeout(() => showRun(id), 4000);
  }

  function profBox(p) {
    if (!p) return '';
    return `<div class="note" style="margin:6px 0">${esc(p.what)}</div>
      <div class="small">${p.pc ? 'Runs on <b>' + esc(p.pc) + '</b>' : 'Runs on this hub'}${p.holds.length ? ' · books ' + esc(p.holds.join(', ')) + ' on the board first (waits if someone else has it)' : ''} · from ${esc(p.source)}</div>
      ${p.inputs.map(i => `<div style="margin:4px 0"><label class="small">${esc(i.label)}<br><input data-in="${esc(i.id)}" value="${esc(i.default || '')}" style="width:100%;max-width:520px"></label></div>`).join('')}
      <div style="margin:6px 0">${p.steps.map(s => `<label style="display:block"><input type="checkbox" data-step="${esc(s.id)}" ${s.default ? 'checked' : ''}> ${esc(s.title)}
        ${s.warn ? `<span class="small" style="color:#f5a04a">⚠ ${esc(s.warn)}</span>` : ''}${s.what ? `<span class="small"> - ${esc(s.what)}</span>` : ''}</label>`).join('')}</div>`;
  }

  async function draw() {
    const el = document.getElementById(ID); if (!el) return;
    ST = await get('state');
    if (!pick && ST.profiles.length) pick = ST.profiles[0].id;
    const P = ST.profiles.find(p => p.id === pick);
    el.innerHTML = `
      <div class="card"><p style="margin-top:0">Let a game test itself: it plays on its own, films itself if it can, and you get one report with what passed, what failed, how fast it ran and the pictures.</p>
        <label>Game: <select id="utlPick">${ST.profiles.map(p => `<option value="${esc(p.id)}" ${p.id === pick ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
        <div id="utlProf">${profBox(P)}</div>
        <div class="acts"><button class="btn go" id="utlGo" style="font-size:1.1em;padding:8px 22px">▶ Run</button><span class="small" id="utlSay"></span></div>
        ${ST.video_check ? '' : '<div class="small" style="color:#f5a04a">The video checker is not installed on this hub, so the video step will say so and the rest still runs.</div>'}
        ${ST.running.length ? '<div class="small">Running now: ' + ST.running.map(r => `<a href="#" data-run="${esc(r.id)}">${esc(r.name)} (${esc(r.status)})</a>`).join(', ') + '</div>' : ''}</div>
      <div id="utlRun"></div>
      <div class="card"><h3 style="margin-top:0">Earlier runs</h3>${ST.runs.length ? ST.runs.map(r => `<div><a href="#" data-run="${esc(r.id)}">${esc(r.name)}</a> <span class="small">${esc(r.started)} · ${esc(r.status)} ${r.verdict ? '· ' + esc(r.verdict) : ''}</span></div>`).join('') : '<span class="small">None yet.</span>'}</div>
      <details class="card"><summary><b>Add a game</b> (any game that can test itself from a command line)</summary>
        ${[['name', 'Name'], ['pc', 'PC it runs on (as the Neurons page names it)'], ['exe', 'The game file on that PC (…\\Game.exe)'],
           ['args', 'Test switches ({out} = the results folder), e.g. -selftest -shots {out}'], ['work', 'A folder on that PC for results'],
           ['hub', 'The same folder as this hub sees it (e.g. a share path)'], ['holds', 'Board parts to book, comma separated (e.g. pc:unity, pc:card1)'], ['minutes', 'Longest a run takes (minutes)']]
          .map(([k, l]) => `<div style="margin:4px 0"><label class="small">${esc(l)}<br><input data-add="${k}" style="width:100%;max-width:520px"></label></div>`).join('')}
        <label class="small"><input type="checkbox" data-add="video"> also run the video check</label>
        <div class="acts"><button class="btn" id="utlAdd">Add it</button><span class="small" id="utlAddSay"></span></div></details>`;
    el.querySelector('#utlPick').onchange = e => { pick = e.target.value; el.querySelector('#utlProf').innerHTML = profBox(ST.profiles.find(p => p.id === pick)); };
    el.querySelector('#utlGo').onclick = async () => {
      const inputs = {}, steps = [];
      el.querySelectorAll('#utlProf [data-in]').forEach(i => inputs[i.dataset.in] = i.value);
      el.querySelectorAll('#utlProf [data-step]').forEach(c => { if (c.checked) steps.push(c.dataset.step); });
      el.querySelector('#utlSay').textContent = 'Starting…';
      const r = await post({action: 'start', profile: pick, inputs, steps});
      el.querySelector('#utlSay').textContent = r.message || r.error;
      if (r.run) { watch = r.run; showRun(r.run); }
    };
    el.querySelectorAll('a[data-run]').forEach(a => a.onclick = e => { e.preventDefault(); watch = a.dataset.run; showRun(watch); });
    el.querySelector('#utlAdd').onclick = async () => {
      const b = {action: 'add_game'};
      el.querySelectorAll('[data-add]').forEach(i => b[i.dataset.add] = i.type === 'checkbox' ? i.checked : i.value);
      const r = await post(b); el.querySelector('#utlAddSay').textContent = r.message || r.error; if (r.id) { pick = r.id; draw(); }
    };
    if (watch) showRun(watch);
  }
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="p_testloop"]')) setTimeout(draw, 30); });
})();
