// g_pchelp.js - the PC help tab (parts\89k_pchelp.py) and the Unity compile loop (parts\89l_unityloop.py).
// The local AI uses apps on a PC (the hub or any Neuron 2.9) only after someone AT that PC switches PC help on.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  // the workspace and PIN go with every request, like the other tabs (the owner's workspace can have a PIN)
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const wsq = () => 'user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin);
  const askPin = () => { const v = prompt('This workspace has a PIN. Enter it to use PC help:'); if (v === null) return false;
    try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} return true; };
  const send = async (url, b, again) => { const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && /PIN/i.test(j.error || '') && !again && askPin()) return send(url, b, true);
    if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; };
  const post = b => send('/api/g/pchelp', b), upost = b => send('/api/g/unityloop', b);
  const go = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) say(r.message); return r; } catch (e) { say(e.message || String(e), true); } finally { if (btn) btn.disabled = false; poll(); } };
  const MODE = {off: 'Off', watch: 'On while someone watches', away: 'Approved tasks only (nobody watching)', unavailable: 'Not available', 'n/a': 'Needs Neuron 2.9'};
  const COL = {off: 'var(--dim)', watch: 'var(--bad)', away: '#ff9900'};
  let S = {}, openTasks = new Set();

  function addPage() {
    if ($e('pchelp')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'pchelp'; b.textContent = 'PC help';
    const after = nav.querySelector('button[data-page="browser"]') || nav.querySelector('button[data-page="chat"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'pchelp';
    s.innerHTML = `<h2>PC help</h2>
      <p class="note" style="margin:-4px 0 12px">The local AI uses apps on a PC for you: it reads the window, looks at a picture of it when there is nothing to read, then clicks, types and presses keys,
        one step at a time. <b>Nothing happens until someone at that PC switches it on</b> (Neuron window &gt; PC help; for ${'<span id="pcHubN">this PC</span>'}: below, on its own screen).
        A red bar shows on that screen while it works and <b>Pause/Break</b> stops it. Honest limit: a local model is much slower and less sure than Claude at this; Blender and Unity draw their
        own controls, so there it works from pictures and shortcuts.</p>
      <div class="card" id="pcHubCard"></div>
      <div class="card"><h3 style="margin-top:0">PCs</h3><div id="pcPcs" class="small"></div></div>
      <div class="card"><h3 style="margin-top:0">Ask for help</h3>
        <div class="acts" style="margin:0 0 8px;gap:8px;align-items:center"><label style="margin:0">On <select id="pcAskPc" style="width:auto;min-width:200px"></select></label>
          <span class="small dim" id="pcAskNote"></span></div>
        <textarea id="pcAskGoal" rows="3" placeholder="e.g. In Blender, open D:\\Models\\crate.blend and export it as FBX to the work folder. Tell me if anything in the export window looks wrong."></textarea>
        <div class="acts" style="margin-top:8px"><button class="btn go" id="pcAskGo">Start</button><span class="small dim">It runs as the "PC Helper" agent (local models only, at most 25 steps).</span></div></div>
      <div class="card"><h3 style="margin-top:0">Tasks</h3><div id="pcTasks" class="small"></div></div>
      <div class="card"><h3 style="margin-top:0">Approved tasks <span class="small dim">(the only ones that run while nobody watches a PC)</span></h3>
        <div id="pcAppr" class="small"></div>
        <details style="margin-top:8px"><summary class="small">Add an approved task</summary>
          <div style="display:grid;grid-template-columns:1fr 200px 110px;gap:8px;margin-top:8px">
            <input type="text" id="paTitle" placeholder="Short title, e.g. Nightly FBX export" maxlength="60">
            <select id="paPc"></select>
            <input type="text" id="paAt" placeholder="daily at (optional)" maxlength="5"></div>
          <textarea id="paGoal" rows="3" style="margin-top:8px" placeholder="Exactly what it does, step by step if you can. It runs word for word."></textarea>
          <div class="acts" style="margin-top:8px"><button class="btn go sm" id="paAdd">Add to the approved list</button>
            <span class="small dim">Even approved, it never sends, deletes, installs, buys or closes anything while nobody watches.</span></div></details></div>
      <div class="card" id="pcUnity"><h3 style="margin-top:0">Unity compile loop</h3>
        <p class="note" style="margin:0 0 8px">The "Unity Coder" agent writes C# into an approved project on this PC, Unity compiles it in batch mode, and the errors go back to the model until it builds
          (at most <span id="ulMax">8</span> compiles). Only under Assets\\, only .cs / .asmdef files; every file it touches is copied first so <b>Undo</b> puts the project back. Close the project in the Unity editor first.</p>
        <div id="ulProjs" class="small"></div>
        <div class="acts" style="margin:6px 0 10px;gap:6px"><input type="text" id="ulPath" placeholder="Unity project folder, e.g. D:\\Unity\\RedPoint" style="flex:1;min-width:260px"><button class="btn sm" id="ulAdd">Approve project</button></div>
        <div class="acts" style="margin:0 0 6px;gap:6px;align-items:center"><label style="margin:0">Project <select id="ulProj" style="width:auto;min-width:200px"></select></label></div>
        <textarea id="ulGoal" rows="3" placeholder="e.g. Add an editor window (Tools > Asset Checker) that lists every prefab in Assets/Prefabs with no collider."></textarea>
        <div class="acts" style="margin-top:8px"><button class="btn go" id="ulGo">Write and compile</button><span class="small dim" id="ulInfo"></span></div>
        <div id="ulTasks" class="small" style="margin-top:10px"></div></div>
      <div class="card"><h3 style="margin-top:0">Files and log</h3>
        <p class="small" style="margin:0 0 6px">It may <b>read</b> files anywhere it is allowed (never key, password or browser files) but <b>change</b> files only in one work folder per PC.
          Neurons: set on the Neurons page (AI file access). <span id="pcHubW"></span></p>
        <div class="acts" style="margin:0 0 6px;gap:6px"><input type="text" id="pcWork" placeholder="work folder on this PC" style="flex:1;min-width:260px"><button class="btn sm" id="pcWorkSet">Set</button></div>
        <details><summary class="small dim">What it did (last 40 steps)</summary><pre id="pcLog" style="font-size:12px;max-height:260px;overflow:auto;margin:6px 0 0"></pre></details></div>`;
    document.querySelector('main').appendChild(s);
    $e('pcAskGo').onclick = go(async () => {
      const pc = $e('pcAskPc').value, p = (S.pcs || []).find(x => (x.hub ? 'hub' : x.name) === pc);
      if (!$e('pcAskGoal').value.trim()) throw new Error('Say what it should do first.');
      if (p && !['watch', 'away'].includes(p.help)) {               // help is off there: ask before starting a task that can only fail
        if (p.hub && S.local) {
          if (!confirm('PC help is off on ' + p.name + '. Switch it on for 15 minutes (help while you watch) and start?')) return {};
          await post({action: 'hub_start', mode: 'watch', minutes: 15});
        } else if (!confirm('PC help is off on ' + p.name + '. Switch it on at that PC first (Neuron window > PC help), or the task stops at its first step. Start anyway?')) return {};
      }
      const r = await post({action: 'ask', pc, goal: $e('pcAskGoal').value}); $e('pcAskGoal').value = ''; openTasks.add(r.id); return r;
    }, $e('pcAskGo'));
    $e('paAdd').onclick = go(() => post({action: 'approve_add', title: $e('paTitle').value, pc: $e('paPc').value, at: $e('paAt').value, goal: $e('paGoal').value})
      .then(r => { $e('paTitle').value = $e('paGoal').value = $e('paAt').value = ''; return r; }), $e('paAdd'));
    $e('ulAdd').onclick = go(() => upost({action: 'add', path: $e('ulPath').value}).then(r => { $e('ulPath').value = ''; return r; }), $e('ulAdd'));
    $e('ulGo').onclick = go(() => upost({action: 'start', path: $e('ulProj').value, goal: $e('ulGoal').value}).then(r => { $e('ulGoal').value = ''; return r; }), $e('ulGo'));
    $e('pcWorkSet').onclick = go(() => post({action: 'work_dir', path: $e('pcWork').value}), $e('pcWorkSet'));
    b.addEventListener('click', () => setTimeout(poll, 30));
  }

  function hubCard() {
    const h = S.hub || {}, m = h.mode || 'off', name = esc(S.hub_name || 'this PC');
    if (!h.ready && !h.mode) return `<h3 style="margin-top:0">${name} (this hub)</h3><p class="small warnc">${esc(h.error || 'PC help is not available here.')}</p>`;
    const left = h.secs_left != null ? ' — ' + Math.ceil(h.secs_left / 60) + ' min left' : '';
    const apps = (h.apps || []).map(a => `<span class="tag" style="margin:2px 4px 2px 0;padding:2px 8px">${esc(a.name)}${S.local ? ` <a href="#" data-rm="${esc(a.exe)}" title="Remove" style="color:var(--dim);text-decoration:none">✕</a>` : ''}</span>`).join('') || '<span class="dim">none</span>';
    const run = (h.running || []).map(r => `<option value="${esc(r.exe)}" data-p="${esc(r.path)}">${esc(r.exe)}</option>`).join('');
    return `<h3 style="margin-top:0">${name} (this hub)</h3>
      <div style="font-size:18px;color:${COL[m] || 'var(--text)'}">${esc(MODE[m] || m)}${esc(left)}</div>
      <p class="small dim" style="margin:2px 0 8px">${h.paused_s ? 'Paused ' + h.paused_s + ' s: someone used the mouse. ' : ''}${h.busy ? 'Working: ' + esc(h.last_op || '') + '. ' : ''}${m === 'off' && h.ended ? 'Last session ended: ' + esc(h.ended) + '.' : ''}</p>
      ${S.local ? `<div class="acts" style="margin:0 0 8px;gap:6px">
          <button class="btn sm" data-st="watch" data-min="15" style="border-color:var(--bad)">Help while I watch: 15 min</button><button class="btn sm" data-st="watch" data-min="30">30</button><button class="btn sm" data-st="watch" data-min="60">60</button>
          <button class="btn sm" data-st="away" style="border-color:#ff9900">Approved tasks, even when I'm away</button><button class="btn sm go" id="pcHubOff">Switch off</button>
          <button class="btn sm quiet" id="pcSelf">Self-check</button></div>`
        : `<p class="small" style="margin:0 0 8px">You are not at ${name}'s own screen, so you can only switch it <b>off</b> from here. <button class="btn sm go" id="pcHubOff">Switch off</button></p>`}
      <div class="small">Apps it may use here: ${apps}</div>
      ${S.local ? `<div class="acts" style="margin:6px 0 0;gap:6px"><select id="pcRun" style="width:auto;min-width:220px"><option value="">Add a program that is open now…</option>${run}</select><button class="btn sm" id="pcRunAdd">Add</button>
        <label class="chk small" style="margin:0"><input type="checkbox" id="pcShots" ${h.keep_shots === false ? '' : 'checked'}> keep a picture before and after each step</label></div>
      <div class="acts" style="margin:6px 0 0;gap:6px"><label class="chk small" style="margin:0"><input type="checkbox" id="pcCons" ${h.consoles_s ? 'checked' : ''}> let the AI use terminals in ${esc((h.console_apps || ['VS Code', 'Blender', 'Fusion']).join(', '))} while nobody is watching, for</label>
        <select id="pcConsDays" style="width:auto"><option value="1">1 day</option><option value="7">1 week</option><option value="31">1 month</option></select>
        <span class="small dim">${h.consoles_s ? 'on, ' + Math.ceil(h.consoles_s / 3600) + ' h left. Everything typed there is logged; Pause/Break switches it off.' : 'off'}</span></div>` : ''}
      <pre id="pcSelfOut" class="small" style="display:none;margin:8px 0 0;white-space:pre-wrap"></pre>`;
  }

  function wireHub() {
    const c = $e('pcHubCard');
    c.querySelectorAll('button[data-st]').forEach(b => b.onclick = go(() => post({action: 'hub_start', mode: b.dataset.st, minutes: +(b.dataset.min || 15)}), b));
    if ($e('pcHubOff')) $e('pcHubOff').onclick = go(() => post({action: 'hub_stop'}), $e('pcHubOff'));
    c.querySelectorAll('a[data-rm]').forEach(a => a.onclick = ev => { ev.preventDefault(); go(() => post({action: 'hub_remove_app', exe: a.dataset.rm}))(); });
    if ($e('pcRunAdd')) $e('pcRunAdd').onclick = () => { const o = $e('pcRun').selectedOptions[0]; if (!o || !o.value) return say('Pick a program first.', true); go(() => post({action: 'hub_add_app', exe: o.value, path: o.dataset.p}))(); };
    if ($e('pcShots')) $e('pcShots').onchange = go(() => post({action: 'hub_keep_shots', on: $e('pcShots').checked}));
    if ($e('pcCons')) $e('pcCons').onchange = go(() => post({action: 'hub_consoles', on: $e('pcCons').checked, days: +$e('pcConsDays').value}));
    if ($e('pcSelf')) $e('pcSelf').onclick = go(() => post({action: 'selfcheck'}).then(r => { const o = $e('pcSelfOut'); o.style.display = 'block'; o.textContent = JSON.stringify(r.check, null, 1); S.selfOut = o.textContent; return r; }), $e('pcSelf'));
  }

  function draw() {
    if (!$e('pcHubCard')) return;
    const busyHub = document.activeElement && $e('pcHubCard').contains(document.activeElement) && document.activeElement.tagName === 'SELECT';
    if (!busyHub) { $e('pcHubCard').innerHTML = hubCard(); wireHub(); if (S.selfOut) { $e('pcSelfOut').style.display = 'block'; $e('pcSelfOut').textContent = S.selfOut; } }
    $e('pcHubN').textContent = S.hub_name || 'this PC';
    const pcs = S.pcs || [];
    $e('pcPcs').innerHTML = `<table style="width:100%;border-collapse:collapse"><tr class="dim"><th align="left">PC</th><th align="left">PC help</th><th align="left">Apps</th><th align="left">Neuron</th><th align="left">Last step</th></tr>` +
      pcs.map(p => `<tr style="border-top:1px solid var(--line)"><td>${esc(p.name)}${p.hub ? ' <span class="tag">hub</span>' : ''}${p.online === false ? ' <span class="tag">offline</span>' : ''}</td>
        <td style="color:${COL[p.help] || 'var(--dim)'}">${esc(MODE[p.help] || p.help)}${p.secs_left != null && p.help === 'watch' ? ' (' + Math.ceil(p.secs_left / 60) + ' min)' : ''}</td>
        <td>${esc((p.apps || []).join(', '))}</td><td>${esc(p.hub ? 'built in' : p.version)}${p.note ? ' <span class="warnc">' + esc(p.note) + '</span>' : ''}</td><td>${esc(p.busy ? 'working: ' + (p.last_op || '') : p.last_op || '')}</td></tr>`).join('') + '</table>';
    const opts = pcs.filter(p => p.online !== false).map(p => `<option value="${esc(p.hub ? 'hub' : p.name)}">${esc(p.name)} — ${esc(MODE[p.help] || p.help)}</option>`).join('');
    ['pcAskPc', 'paPc'].forEach(id => { const el = $e(id); if (document.activeElement === el) return; const keep = el.value;
      el.innerHTML = (id === 'paPc' ? '<option value="any">any PC</option>' : '') + opts; if (keep && [...el.options].some(o => o.value === keep)) el.value = keep; });
    const sel = pcs.find(p => (p.hub ? 'hub' : p.name) === $e('pcAskPc').value);
    $e('pcAskNote').textContent = !sel ? '' : sel.help === 'watch' ? 'Help is on there: someone is watching.' : sel.help === 'away' ? 'Only approved tasks run there right now.' : 'Help is off there: the task will stop at its first step until someone at that PC switches it on.';
    // tasks
    const ts = S.tasks || [];
    $e('pcTasks').innerHTML = ts.length ? ts.map(t => `<div style="border-top:1px solid var(--line);padding:6px 0">
        <div style="display:flex;gap:8px;align-items:baseline;flex-wrap:wrap"><b>${esc(t.status)}</b><span class="dim">${esc(t.id)} · ${esc(t.pc || '?')} · ${t.steps_n} step(s)</span>
          ${t.approved ? '<span class="tag">approved: ' + esc(t.approved_title) + '</span>' : ''}
          <span style="flex:1"></span>${t.status === 'running' || t.status === 'approved' ? `<button class="btn sm" data-stop="${esc(t.id)}">Stop</button>` : `<button class="btn sm quiet" data-del="${esc(t.id)}">Remove</button>`}
          <button class="btn sm quiet" data-open="${esc(t.id)}">${openTasks.has(t.id) ? 'Hide steps' : 'Steps'}</button></div>
        <div>${esc(t.goal)}</div>${t.result ? `<div class="dim" style="white-space:pre-wrap;margin-top:4px">${esc(t.result)}</div>` : ''}
        ${openTasks.has(t.id) ? '<ol style="margin:6px 0 0;padding-left:20px">' + t.steps.map(s => `<li style="margin:3px 0"><span class="dim">${esc(s.thought)}</span>${s.tool ? ` <code>${esc(s.tool)}</code> <span class="dim">${esc(JSON.stringify(s.args || {}))}</span>
          <div style="font-size:12px;opacity:.85;white-space:pre-wrap">${esc(s.result)}</div>${s.pic ? `<a href="${esc(s.pic + '&' + wsq())}" target="_blank"><img src="${esc(s.pic + '&' + wsq())}" alt="what it saw" style="max-width:320px;margin-top:3px;border:1px solid var(--line);border-radius:4px"></a>` : ''}` : ''}</li>`).join('') + '</ol>' : ''}</div>`).join('')
      : '<span class="dim">No PC help tasks yet.</span>';
    $e('pcTasks').querySelectorAll('[data-stop]').forEach(b => b.onclick = go(() => post({action: 'stop_task', id: b.dataset.stop}), b));
    $e('pcTasks').querySelectorAll('[data-del]').forEach(b => b.onclick = go(() => post({action: 'delete_task', id: b.dataset.del}), b));
    $e('pcTasks').querySelectorAll('[data-open]').forEach(b => b.onclick = () => { const id = b.dataset.open; openTasks.has(id) ? openTasks.delete(id) : openTasks.add(id); draw(); });
    // approved list
    const ap = S.approved || [];
    $e('pcAppr').innerHTML = ap.length ? ap.map(e => `<div style="border-top:1px solid var(--line);padding:6px 0;display:grid;grid-template-columns:1fr auto;gap:8px">
        <div><b>${esc(e.title)}</b> <span class="dim">· ${esc(e.pc)}${e.at ? ' · every day at ' + esc(e.at) : ''} · added ${esc(e.made)}</span><div class="dim" style="white-space:pre-wrap">${esc(e.goal)}</div></div>
        <div class="acts" style="margin:0;gap:4px;align-items:start"><button class="btn sm" data-run="${esc(e.id)}" data-pc="${esc(e.pc)}">Run now</button><button class="btn sm quiet" data-rmap="${esc(e.id)}">Remove</button></div></div>`).join('')
      : '<span class="dim">Nothing approved yet. Without approved tasks, PC help only works while someone watches the PC.</span>';
    $e('pcAppr').querySelectorAll('[data-run]').forEach(b => b.onclick = go(() => {
      let pc = b.dataset.pc; if (pc === 'any') { pc = $e('pcAskPc').value; if (!confirm('Run it on ' + pc + ' (the PC picked under "Ask for help")?')) return {}; }
      return post({action: 'approve_run', id: b.dataset.run, pc}); }, b));
    $e('pcAppr').querySelectorAll('[data-rmap]').forEach(b => b.onclick = go(() => confirm('Remove this approved task?') ? post({action: 'approve_delete', id: b.dataset.rmap}) : {}, b));
    // Unity loop
    const U = S.unity;
    $e('pcUnity').style.display = U ? '' : 'none';
    if (U) {
      $e('ulMax').textContent = U.max;
      $e('ulProjs').innerHTML = (U.projects || []).length ? U.projects.map(p => `<div style="display:flex;gap:8px;align-items:center;padding:2px 0"><b>${esc(p.name)}</b><span class="dim">${esc(p.path)}</span>
          ${p.ok ? '' : '<span class="warnc">not a Unity project</span>'}${p.open ? '<span class="tag">open in the editor</span>' : ''}<span style="flex:1"></span><button class="btn sm quiet" data-ulrm="${esc(p.path)}">Remove</button></div>`).join('')
        : '<span class="dim">No approved Unity projects yet.</span>';
      $e('ulProjs').querySelectorAll('[data-ulrm]').forEach(b => b.onclick = go(() => upost({action: 'remove', path: b.dataset.ulrm}), b));
      if (document.activeElement !== $e('ulProj')) { const keep = $e('ulProj').value; $e('ulProj').innerHTML = (U.projects || []).filter(p => p.ok).map(p => `<option value="${esc(p.path)}">${esc(p.name)}</option>`).join(''); if (keep) $e('ulProj').value = keep; }
      $e('ulInfo').textContent = (U.unity ? 'Unity: ' + U.unity.replace(/^.*Editor\\(\d[^\\]*)\\.*$/, '$1') : 'Unity was not found on this PC.') + (U.compiling ? ' · compiling now' : '');
      $e('ulTasks').innerHTML = (U.tasks || []).map(t => { const files = Object.entries(t.files || {}); return `<div style="border-top:1px solid var(--line);padding:6px 0">
          <div style="display:flex;gap:8px;align-items:baseline;flex-wrap:wrap"><b>${esc(t.status)}</b><span class="dim">${esc(t.id)} · ${esc((t.project || '').split(/[\\/]/).pop())} · ${t.compiles} compile(s)${t.last ? ' · last: ' + (t.last.ok ? '<span style="color:var(--ok)">builds</span>' : t.last.errors + ' error(s)') : ''}</span>
            ${t.undone ? '<span class="tag">undone ' + esc(t.undone) + '</span>' : ''}<span style="flex:1"></span>
            ${t.status === 'running' || t.status === 'approved' ? `<button class="btn sm" data-ulstop="${esc(t.id)}">Stop</button>` : ''}
            ${files.length && !t.undone && t.status !== 'running' ? `<button class="btn sm quiet" data-ulundo="${esc(t.id)}">Undo this task</button>` : ''}</div>
          <div>${esc(t.goal)}</div>${files.length ? '<div class="dim">Files: ' + files.map(([f, k]) => esc(f) + ' (' + esc(k) + ')').join(', ') + '</div>' : ''}
          ${t.result ? `<div class="dim" style="white-space:pre-wrap;margin-top:4px">${esc(t.result)}</div>` : ''}</div>`; }).join('');
      $e('ulTasks').querySelectorAll('[data-ulstop]').forEach(b => b.onclick = go(() => upost({action: 'stop', id: b.dataset.ulstop}), b));
      $e('ulTasks').querySelectorAll('[data-ulundo]').forEach(b => b.onclick = go(() => confirm('Put back every file this task changed, and take out the files it made?') ? upost({action: 'undo', id: b.dataset.ulundo}) : {}, b));
    }
    $e('pcHubW').textContent = 'This PC: ' + (S.work || '') + '.';
    if (document.activeElement !== $e('pcWork') && !$e('pcWork').value) $e('pcWork').placeholder = S.work || 'work folder on this PC';
    $e('pcLog').textContent = (S.calls || []).join('\n') || 'Nothing yet.';
  }

  async function poll() {
    if (!$e('pchelp')) return;
    const on = document.querySelector('nav button[data-page="pchelp"][aria-current="page"]');
    if (!on && S.at && Date.now() - S.at < 20000) return;
    try { const r = await fetch('/api/g/pchelp?' + wsq()); const j = await r.json();
      if (!r.ok || j.error) { if (r.status === 403 && /PIN/i.test(j.error || '') && on && !S.pinAsked) { S.pinAsked = true; if (askPin()) return poll(); } throw new Error(j.error || r.status); }
      S = Object.assign(j, {at: Date.now(), selfOut: S.selfOut, pinAsked: false}); } catch (e) { return; }
    draw();
  }
  function start() { addPage(); poll(); setInterval(poll, 3000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
