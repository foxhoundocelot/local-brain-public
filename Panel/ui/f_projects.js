// f_projects.js - the Projects page (parts\89_projects.py): each project has its own instructions, memory, files, chats,
// artifacts, checker and model, and (for the Local Coder) a linked code folder with the commands it may run.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const wsq = () => 'user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin);
  const get = async p => { const r = await fetch(p + (p.includes('?') ? '&' : '?') + wsq()); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const go = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) say(r.message); } catch (e) { say(e.message || String(e), true); } finally { if (btn) btn.disabled = false; } };
  const kb = n => n > 2 ** 20 ? (n / 2 ** 20).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';

  const HTML = `<h2>Projects</h2>
  <div class="card"><p class="note" style="margin:0 0 8px">A project keeps its own instructions, memory, files and chats. Chats inside it use all of that, and "remember ..." in them is saved to the project, not to your general memory.</p>
    <div class="acts" style="margin:0;gap:8px"><input type="text" id="pjNew" placeholder="New project name" style="max-width:320px"><button class="btn go" id="pjMake">Make project</button><span class="small dim" id="pjRoot"></span></div></div>
  <div style="display:grid;grid-template-columns:minmax(200px,260px) 1fr;gap:12px;align-items:start">
    <div class="card" id="pjListCard"><h3 style="margin-top:0">Your projects</h3><div id="pjList"><p class="small dim">Loading…</p></div></div>
    <div id="pjOne"><div class="card"><p class="dim" style="margin:0">Pick a project on the left, or make one.</p></div></div>
  </div>`;

  let cur = null, list = [], models = [];
  function addPage() {
    if ($e('projects')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'projects'; b.textContent = 'Projects';
    const q = nav.querySelector('button[data-page="queue"]'); nav.insertBefore(b, q ? q.nextSibling : nav.firstChild);
    const s = document.createElement('section'); s.id = 'projects'; s.innerHTML = HTML; document.querySelector('main').appendChild(s);
    $e('pjMake').onclick = go(async () => { const n = $e('pjNew').value.trim(); if (!n) throw new Error('Type a name first.');
      const r = await post('/api/f/project', {action: 'create', name: n}); $e('pjNew').value = ''; await loadList(); await open(r.id); return r; }, $e('pjMake'));
    $e('pjNew').onkeydown = e => { if (e.key === 'Enter') $e('pjMake').click(); };
    b.addEventListener('click', () => setTimeout(loadList, 60));
  }
  async function loadList() {
    let r; try { r = await get('/api/f/projects'); } catch (e) {
      const pin = /PIN/i.test(e.message);
      $e('pjList').innerHTML = `<p class="small" style="color:var(--bad)">${esc(pin ? 'This workspace has a PIN and this window does not have it yet.' : e.message)}</p>${pin ? '<button class="btn sm go" id="pjPin">Enter the PIN</button>' : ''}`;
      if ($e('pjPin')) $e('pjPin').onclick = () => { const v = prompt('PIN for ' + ws().user); if (v === null) return;
        try { WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} loadList(); if (typeof loadChats === 'function') loadChats(); };
      return; }
    list = r.projects || []; $e('pjRoot').textContent = 'Kept in ' + r.root;
    $e('pjList').innerHTML = list.length ? list.map(p => `<button class="cItem ${cur && cur.id === p.id ? 'on' : ''}" data-pj="${esc(p.id)}" style="width:100%;text-align:left"><b>${esc(p.name)}</b><span>${p.files} file${p.files === 1 ? '' : 's'} · ${p.chats} chat${p.chats === 1 ? '' : 's'}</span></button>`).join('')
      : '<p class="small dim">No projects yet.</p>';
    $e('pjList').querySelectorAll('[data-pj]').forEach(b => b.onclick = () => open(b.dataset.pj));
    if (cur && !list.some(p => p.id === cur.id)) { cur = null; $e('pjOne').innerHTML = '<div class="card"><p class="dim" style="margin:0">Pick a project on the left, or make one.</p></div>'; }
  }
  async function loadModels() { try { const r = await get('/api/f/models'); models = r.choices || []; } catch (e) { models = []; } }

  async function open(id) {
    let r; try { r = await get('/api/f/project?id=' + encodeURIComponent(id)); } catch (e) { say(e.message, true); return; }
    cur = r; await loadModels(); draw(); loadList(); loadCoder();
  }
  function opt(v, label, sel) { return `<option value="${esc(v)}" ${v === sel ? 'selected' : ''}>${esc(label)}</option>`; }
  function draw() {
    const p = cur.project, mOpts = opt('', 'whatever the Chat page uses', p.model) + models.map(m => opt(m.value, m.label + (m.loaded ? ' · loaded' : ''), p.model)).join('');
    const ckOpts = opt('', 'the setting on the Models page', p.checker) + opt('auto', 'a different PC when one is free', p.checker) + opt('local', 'the hub\'s model (checks itself: weaker)', p.checker)
      + opt('gemini', 'Gemini free tier (only if you allow online)', p.checker) + models.filter(m => m.value.startsWith('node:')).map(m => opt('node:' + m.value.split(':')[1], m.where, p.checker)).filter((x, i, a) => a.indexOf(x) === i).join('');
    $e('pjOne').innerHTML = `
    <div class="card"><div class="acts" style="margin:0;gap:8px;align-items:center"><h3 style="margin:0;flex:1" id="pjName">${esc(p.name)}</h3>
      <button class="btn go" id="pjChat">New chat in this project</button><button class="btn sm" id="pjRen">Rename</button><button class="btn sm quiet" id="pjDel">Delete…</button></div>
      <p class="small dim" style="margin:6px 0 0">Folder: ${esc(cur.folder)}</p></div>
    <div class="card"><h3 style="margin-top:0">Instructions</h3><p class="note" style="margin:0 0 6px">Sent with every chat in this project. Who it is for, the style, what to always or never do.</p>
      <textarea id="pjIns" rows="6" style="width:100%">${esc(cur.instructions)}</textarea><div class="acts"><button class="btn" id="pjInsSave">Save instructions</button></div></div>
    <div class="card"><h3 style="margin-top:0">Files</h3><p class="note" style="margin:0 0 6px">Text, code, Markdown, CSV, PDF and Word files are searched for every message; the best matching parts go to the AI. Up to 25 MB each.</p>
      <div id="pjDrop" style="border:2px dashed var(--line);border-radius:8px;padding:14px;text-align:center" class="dim">Drop files here, or <label style="display:inline;margin:0;cursor:pointer;text-decoration:underline">pick files<input type="file" id="pjPick" multiple hidden></label></div>
      <div id="pjFiles" style="margin-top:8px"></div></div>
    <div class="card"><h3 style="margin-top:0">Chats</h3><div id="pjChats"></div></div>
    <div class="card"><h3 style="margin-top:0">Artifacts</h3><p class="note" style="margin:0 0 6px">Pages, tables, charts and documents the chat made in this project. Every version is kept.</p><div id="pjArts"></div></div>
    <div class="card"><h3 style="margin-top:0">Project memory</h3><p class="note" style="margin:0 0 6px">"remember ..." in a project chat lands here. Only this project sees it; your general memory still goes along too.</p>
      <textarea id="pjMem" rows="6" style="width:100%">${esc(cur.memory)}</textarea><div class="acts"><button class="btn" id="pjMemSave">Save memory</button></div></div>
    <div class="card"><h3 style="margin-top:0">Models</h3>
      <div class="pair" style="grid-template-columns:minmax(200px,300px) 1fr;align-items:end"><div><label for="pjModel" style="margin-top:0">Model for the coding agent and checks</label><select id="pjModel">${mOpts}</select></div><p class="note" style="margin:0 0 8px">Chat answers use the model picked on the Chat page.</p></div>
      <div class="pair" style="grid-template-columns:minmax(200px,300px) 1fr;align-items:end;margin-top:6px"><div><label for="pjChecker">Checker</label><select id="pjChecker">${ckOpts}</select></div><p class="note" style="margin:0 0 8px">Reads answers when "Check answers" is on and lists what is wrong; the writer fixes it.</p></div>
      <label class="chk" style="margin-top:8px"><input type="checkbox" id="pjCheckOn" ${p.check_on ? 'checked' : ''}> Check answers in this project's chats unless I turn it off</label>
      <div class="acts"><button class="btn" id="pjModelSave">Save</button></div></div>
    <div class="card"><h3 style="margin-top:0">Local Coder</h3>
      <p class="note" style="margin:0 0 6px">A local coding agent for this project's code folder. It reads files, proposes small changes (each one waits for your Allow, with a .lb-bak copy kept) and runs only the commands you list. Honest limits: the local model handles one file or one bug at a time well, not whole-project rewrites.</p>
      <label for="pjLink" style="margin-top:0">Code folder (on this PC)</label><input type="text" id="pjLink" value="${esc(p.link || '')}" placeholder="D:\\Projects\\MyGame">
      <label for="pjCmds">Commands it may run (one per line, e.g. pio run, dotnet build)</label><textarea id="pjCmds" rows="3" style="width:100%">${esc((p.allow_cmds || []).join('\n'))}</textarea>
      <div class="acts"><button class="btn" id="pjLinkSave">Save folder and commands</button></div>
      <label for="pjGoal">What should it change?</label><textarea id="pjGoal" rows="3" style="width:100%" placeholder="e.g. The jump in PlayerMove.cs ignores coyote time: add 0.1 s of coyote time."></textarea>
      <div class="acts"><button class="btn go" id="pjCode">Ask the Local Coder</button></div><div id="pjTasks"></div></div>`;
    $e('pjChat').onclick = () => openChat(null);
    $e('pjRen').onclick = go(async () => { const n = prompt('New name for the project', p.name); if (!n) return {}; const r = await post('/api/f/project', {action: 'save', id: cur.id, name: n}); await open(cur.id); return r; });
    $e('pjDel').onclick = go(async () => { if (!confirm('Delete "' + p.name + '"? The folder is moved to _deleted, nothing is erased.')) return {}; const r = await post('/api/f/project', {action: 'delete', id: cur.id});
      if (window.LBF && LBF.project && LBF.project.id === cur.id) LBF.setProject(null); cur = null; await loadList(); return r; });
    $e('pjInsSave').onclick = go(() => post('/api/f/project', {action: 'save', id: cur.id, instructions: $e('pjIns').value}), $e('pjInsSave'));
    $e('pjMemSave').onclick = go(() => post('/api/f/project', {action: 'save', id: cur.id, memory: $e('pjMem').value}), $e('pjMemSave'));
    $e('pjModelSave').onclick = go(() => post('/api/f/project', {action: 'save', id: cur.id, model: $e('pjModel').value, checker: $e('pjChecker').value, check_on: $e('pjCheckOn').checked}), $e('pjModelSave'));
    $e('pjLinkSave').onclick = go(() => post('/api/f/project', {action: 'save', id: cur.id, link: $e('pjLink').value, allow_cmds: $e('pjCmds').value}), $e('pjLinkSave'));
    $e('pjCode').onclick = go(async () => { const r = await post('/api/f/coder', {action: 'start', project: cur.id, goal: $e('pjGoal').value}); $e('pjGoal').value = ''; loadCoder(); return r; }, $e('pjCode'));
    const drop = $e('pjDrop');
    drop.ondragover = e => { e.preventDefault(); drop.style.borderColor = 'var(--heat)'; };
    drop.ondragleave = () => { drop.style.borderColor = ''; };
    drop.ondrop = e => { e.preventDefault(); drop.style.borderColor = ''; upload([...e.dataTransfer.files]); };
    $e('pjPick').onchange = () => upload([...$e('pjPick').files]);
    drawFiles(); drawChats(); drawArts();
  }
  function drawFiles() {
    $e('pjFiles').innerHTML = cur.files.length ? cur.files.map(f => `<div style="display:flex;gap:8px;align-items:center;margin:2px 0"><span style="flex:1">${esc(f.name)}</span><span class="small dim">${kb(f.size)}${f.searched ? '' : ' · not searched (type)'}</span><button class="btn sm quiet" data-rm="${esc(f.name)}">Remove</button></div>`).join('')
      : '<p class="small dim" style="margin:0">No files yet.</p>';
    $e('pjFiles').querySelectorAll('[data-rm]').forEach(b => b.onclick = go(async () => { const r = await post('/api/f/project', {action: 'remove_file', id: cur.id, name: b.dataset.rm}); await open(cur.id); return r; }, b));
  }
  async function upload(files) {
    for (const f of files) {
      if (f.size > 25 * 2 ** 20) { say(f.name + ' is over 25 MB.', true); continue; }
      const b64 = await new Promise((ok, no) => { const rd = new FileReader(); rd.onload = () => ok(String(rd.result).split(',')[1] || ''); rd.onerror = () => no(rd.error); rd.readAsDataURL(f); });
      try { const r = await post('/api/f/project', {action: 'upload', id: cur.id, name: f.name, b64}); say(r.message); } catch (e) { say(f.name + ': ' + e.message, true); }
    }
    await open(cur.id);
  }
  function drawChats() {
    $e('pjChats').innerHTML = cur.chats.length ? cur.chats.map(c => `<div style="display:flex;gap:8px;align-items:center;margin:2px 0"><span style="flex:1">${esc(c.title)}</span><span class="small dim">${esc(String(c.updated).slice(0, 16))} · ${c.count} messages</span><button class="btn sm" data-oc="${esc(c.id)}">Open</button></div>`).join('')
      : '<p class="small dim" style="margin:0">No chats yet. "New chat in this project" opens the Chat page inside it.</p>';
    $e('pjChats').querySelectorAll('[data-oc]').forEach(b => b.onclick = () => openChat(b.dataset.oc));
  }
  function drawArts() {
    const a = cur.artifacts || [];
    $e('pjArts').innerHTML = a.length ? a.map(x => `<div style="display:flex;gap:8px;align-items:center;margin:2px 0"><span style="flex:1"><b>${esc(x.title)}</b> <span class="small dim">${esc(x.kind)}</span></span><span class="small dim">${x.versions} version${x.versions === 1 ? '' : 's'} · ${esc(String(x.updated).slice(0, 16))}</span><button class="btn sm" data-oa="${esc(x.id)}">Open</button></div>`).join('')
      : '<p class="small dim" style="margin:0">None yet. In a project chat, ask for a page, table, chart or document.</p>';
    $e('pjArts').querySelectorAll('[data-oa]').forEach(b => b.onclick = () => window.LBArt && LBArt.open(cur.id, b.dataset.oa));
  }
  function openChat(chatId) {
    if (window.LBF) LBF.setProject({id: cur.id, name: cur.project.name}, chatId);
    if (window.LBF && cur.project.check_on) { LBF.check = true; const c = $e('fCheck'); if (c) c.checked = true; }
    const b = document.querySelector('nav button[data-page="chat"]'); if (b) b.click();
  }
  async function loadCoder() {
    if (!cur || !$e('pjTasks')) return;
    let r; try { r = await get('/api/f/coder?id=' + encodeURIComponent(cur.id)); } catch (e) { return; }
    const ts = r.tasks || [];
    $e('pjTasks').innerHTML = ts.map(t => `<div style="border:1px solid var(--line);border-radius:6px;padding:8px;margin-top:8px">
        <div style="display:flex;gap:8px;align-items:center"><b style="flex:1">${esc(t.goal).slice(0, 160)}</b><span class="small dim">${esc(t.status)}${t.answered_by ? ' · ' + esc(t.answered_by) : ''}</span>
        ${t.status === 'proposed' ? `<button class="btn sm go" data-allow="${esc(t.id)}">Allow it to start</button>` : ''}</div>
        ${t.result ? `<p class="small" style="white-space:pre-wrap;margin:6px 0">${esc(t.result).slice(0, 1500)}</p>` : ''}
        ${t.check ? `<p class="small dim" style="margin:4px 0">Checker: ${t.check.pass === true ? 'passed' : t.check.pass === false ? 'not passed' : 'not checked'} ${esc(t.check.why || '')}</p>` : ''}
        ${(t.proposals || []).map(p => `<div style="margin-top:6px"><div class="small" style="display:flex;gap:8px;align-items:center"><span style="flex:1">Change ${p.n}: ${esc(p.path)}</span><span class="dim">${esc(p.state)}</span>
          ${p.state === 'waiting' ? `<button class="btn sm go" data-ap="${esc(t.id)}:${p.n}">Allow</button><button class="btn sm" data-sk="${esc(t.id)}:${p.n}">Skip</button>` : ''}</div>
          <pre style="max-height:260px;overflow:auto;font-size:12px;margin:4px 0;background:#0f161e;padding:6px;border-radius:4px">${diffHtml(p.diff)}</pre></div>`).join('')}
      </div>`).join('');
    $e('pjTasks').querySelectorAll('[data-allow]').forEach(b => b.onclick = go(async () => { const r = await fetch('/api/agents', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: 'allow', id: b.dataset.allow})}).then(x => x.json()); loadCoder(); return r; }, b));
    $e('pjTasks').querySelectorAll('[data-ap],[data-sk]').forEach(b => b.onclick = go(async () => { const [task, n] = (b.dataset.ap || b.dataset.sk).split(':');
      const r = await post('/api/f/coder', {action: b.dataset.ap ? 'apply' : 'skip', task, n: +n}); loadCoder(); return r; }, b));
  }
  function diffHtml(d) {
    return esc(d || '').split('\n').map(l => l.startsWith('+') && !l.startsWith('+++') ? `<span style="color:var(--ok)">${l}</span>` : l.startsWith('-') && !l.startsWith('---') ? `<span style="color:var(--bad)">${l}</span>` : l).join('\n');
  }
  setInterval(() => { if (cur && document.querySelector('#projects') && document.querySelector('nav button[data-page="projects"][aria-current="page"]')) loadCoder(); }, 5000);
  function start() { addPage(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
