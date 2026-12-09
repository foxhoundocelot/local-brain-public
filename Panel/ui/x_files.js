// x_files.js - CLUSTER > Files (parts\90r_files.py, Dec 1). Two panes, each on a place: the Z440 drives, the cluster share,
// Dell folders, a PC's inbox (drop only) or a PC's readable folders (copy / move off it, never into it). Drag rows to the other pane = copy (hold
// Shift = move, after a confirm), drop files from this PC = upload, Download, New folder, Delete (to the place's trash, after
// a confirm). Jobs run on the Dell with progress and Cancel; uploads show their own progress and can be stopped too.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); else if (bad) alert(m); };
  const isOn = () => { const sec = $e('files'); return !!sec && (sec.classList.contains('show') || sec.offsetParent !== null); };
  const size = n => n == null ? '' : n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB';
  const when = t => { if (!t) return ''; const d = new Date(t * 1000); return d.toLocaleDateString() + ' ' + d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}); };
  async function jget(u) { const r = await fetch(u); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status)); return j; }
  async function jpost(u, b) { const r = await fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status)); return j; }
  let PLACES = [], JOBS = [], UPS = [], upN = 0, loaded = false;
  const P = [{place: '', path: '', data: null, sel: new Set()}, {place: '', path: '', data: null, sel: new Set()}];
  const place = id => PLACES.find(p => p.id === id);
  const isRemote = p => p && p.kind === 'remote';

  function add() {
    if ($e('files')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'files'; b.textContent = 'Files';
    const after = nav.querySelector('button[data-page="neurons"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'files';
    s.innerHTML = `<style>
      #files .fmGrid{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start}
      #files .fmPane{padding:8px 10px;min-height:340px}
      #files .fmPane.over{outline:2px dashed #99CCFF;outline-offset:-4px}
      #files .fmTop{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:6px}
      #files .fmTop select{flex:1;min-width:180px}
      #files .fmCrumb{font-size:13px;margin:4px 0 6px;word-break:break-all}
      #files .fmCrumb a{cursor:pointer;color:#99CCFF;text-decoration:none} #files .fmCrumb a:hover{text-decoration:underline}
      #files .fmList{max-height:56vh;overflow:auto;border:1px solid var(--line,#333);border-radius:6px}
      #files table{width:100%;border-collapse:collapse;font-size:13px}
      #files td,#files th{padding:4px 6px;text-align:left;white-space:nowrap} #files th{position:sticky;top:0;background:var(--panel,#111);font-weight:600;opacity:.8}
      #files td.n{white-space:normal;word-break:break-all;width:60%} #files td.r{text-align:right}
      #files tr.row{cursor:default} #files tr.row:hover{background:rgba(255,255,255,.04)} #files tr.row.sel{background:rgba(153,204,255,.16)}
      #files tr.row.dir td.n{color:#FFCC99;cursor:pointer} #files tr.row.drop{outline:2px dashed #99CCFF}
      #files .fmActs{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
      #files .fmLock{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px;font-weight:600;color:#000;background:#FFCC99}
      #files .fmLock.rw{background:#33CC66} #files .fmLock.drop{background:#99CCFF}
      #files .fmJob{display:grid;grid-template-columns:1fr 160px auto;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid var(--line,#333)}
      #files .fmBar{height:8px;background:var(--panel2,#222);border-radius:4px;overflow:hidden} #files .fmBar i{display:block;height:100%;background:#99CCFF}
      #files .fmJob.done .fmBar i{background:#33CC66} #files .fmJob.failed .fmBar i,#files .fmJob.cancelled .fmBar i{background:#CC6666}
      @media (max-width:900px){#files .fmGrid{grid-template-columns:1fr} #files .d{display:none} #files .fmJob{grid-template-columns:1fr 90px auto}}</style>
      <h2>Files</h2>
      <p class="small dim" style="margin-top:0">Drag files or folders to the other side to <b>copy</b> (hold <b>Shift</b> to <b>move</b>), or tick them and use the buttons.
        Every copy is checked (SHA-256) before it counts; a move deletes the original only after that. Drop files from this PC on a side to upload.
        Read-only drives are marked <span class="fmLock">read only</span>. A PC's inbox is its Downloads\\From Local-Brain folder.</p>
      <div class="fmGrid">${[0, 1].map(i => `<div class="card fmPane" id="fmPane${i}" data-i="${i}">
        <div class="fmTop"><select id="fmPlace${i}" aria-label="Place"></select><button class="btn sm" id="fmUp${i}" title="Up one folder">Up</button><button class="btn sm" id="fmRe${i}" title="Look again">Refresh</button></div>
        <div class="fmCrumb" id="fmCrumb${i}"></div><div class="small dim" id="fmNote${i}"></div>
        <div class="fmList" id="fmList${i}"></div>
        <div class="fmActs"><button class="btn sm" id="fmCopy${i}">Copy to other side</button><button class="btn sm" id="fmMove${i}">Move to other side</button>
          <button class="btn sm" id="fmDl${i}">Download</button><button class="btn sm" id="fmMk${i}">New folder</button>
          <label class="btn sm" style="margin:0">Upload<input type="file" id="fmUpF${i}" multiple style="display:none"></label>
          <button class="btn sm quiet" id="fmDel${i}">Delete</button></div></div>`).join('')}</div>
      <div class="card"><h3 style="margin-top:0">Jobs</h3><div id="fmJobs" class="small dim">Nothing yet.</div><div class="small dim" id="fmCat" style="margin-top:6px"></div></div>`;
    document.querySelector('main').appendChild(s);
    b.addEventListener('click', () => setTimeout(open, 30));
    [0, 1].forEach(wire);
  }

  function wire(i) {
    $e('fmPlace' + i).onchange = e => go(i, e.target.value, '');
    $e('fmUp' + i).onclick = () => { const p = place(P[i].place); if (!p) return; go(i, P[i].place, parent(p, P[i].path)); };
    $e('fmRe' + i).onclick = () => go(i, P[i].place, P[i].path);
    $e('fmCopy' + i).onclick = () => send(i, 'copy', null);
    $e('fmMove' + i).onclick = () => send(i, 'move', null);
    $e('fmDl' + i).onclick = () => download(i);
    $e('fmMk' + i).onclick = () => mkdir(i);
    $e('fmDel' + i).onclick = () => del(i);
    $e('fmUpF' + i).onchange = e => { upload(i, [...e.target.files]); e.target.value = ''; };
    const pane = $e('fmPane' + i);
    pane.addEventListener('dragover', e => { e.preventDefault(); pane.classList.add('over'); e.dataTransfer.dropEffect = e.shiftKey ? 'move' : 'copy'; });
    pane.addEventListener('dragleave', e => { if (!pane.contains(e.relatedTarget)) pane.classList.remove('over'); });
    pane.addEventListener('drop', e => {
      e.preventDefault(); pane.classList.remove('over');
      const row = e.target.closest('tr.row.dir'); const sub = row ? row.dataset.name : null;
      const raw = e.dataTransfer.getData('text/x-lb-files');
      if (raw) { const d = JSON.parse(raw); if (d.pane === i && !sub) return; send(d.pane, e.shiftKey ? 'move' : 'copy', {pane: i, sub, items: d.items}); return; }
      if (e.dataTransfer.files && e.dataTransfer.files.length) upload(i, [...e.dataTransfer.files], sub);
    });
    const list = $e('fmList' + i);
    list.addEventListener('click', e => {
      const r = e.target.closest('tr.row'); if (!r) return;
      if (e.target.closest('td.n') && r.classList.contains('dir')) { go(i, P[i].place, join(place(P[i].place), P[i].path, r.dataset.name)); return; }
      const n = r.dataset.name; P[i].sel.has(n) ? P[i].sel.delete(n) : P[i].sel.add(n); r.classList.toggle('sel', P[i].sel.has(n));
      const c = r.querySelector('input'); if (c) c.checked = P[i].sel.has(n);
    });
    list.addEventListener('dragstart', e => {
      const r = e.target.closest('tr.row'); if (!r) return;
      const p = place(P[i].place); if (!p || (p.kind !== 'local' && p.kind !== 'remote')) { e.preventDefault(); say('Nothing can be taken out of an inbox.', true); return; }
      if (!P[i].sel.has(r.dataset.name)) { P[i].sel = new Set([r.dataset.name]); draw(i); }
      e.dataTransfer.setData('text/x-lb-files', JSON.stringify({pane: i, items: [...P[i].sel]})); e.dataTransfer.effectAllowed = 'copyMove';
    });
    list.addEventListener('dragover', e => { const r = e.target.closest('tr.row.dir'); list.querySelectorAll('tr.drop').forEach(x => x !== r && x.classList.remove('drop')); if (r) r.classList.add('drop'); });
    list.addEventListener('dragleave', e => { const r = e.target.closest('tr.row.dir'); if (r && !r.contains(e.relatedTarget)) r.classList.remove('drop'); });
  }

  // paths: local places use 'a/b' inside the place; a PC's readable folders use the full path on that PC ('' = its list of folders)
  function join(p, path, name) { if (isRemote(p)) return path ? path.replace(/[\\/]+$/, '') + '\\' + name : name; return path ? path + '/' + name : name; }
  function parent(p, path) {
    if (!path) return '';
    if (isRemote(p)) { if (PLACES_ROOTS(p).includes(path)) return ''; const k = path.replace(/[\\/]+$/, '').lastIndexOf('\\'); return k > 2 ? path.slice(0, k) : ''; }
    const k = path.lastIndexOf('/'); return k < 0 ? '' : path.slice(0, k);
  }
  const ROOTS = {};
  const PLACES_ROOTS = p => ROOTS[p.id] || [];

  async function open() {
    if (!isOn()) return;
    try {
      const j = await jget('/api/x/files/places'); PLACES = j.places || [];
      $e('fmCat').textContent = 'Name catalog for the chat helper: ' + (j.catalog || '?');
    } catch (e) { say(e.message, true); return; }
    [0, 1].forEach(i => {
      const sel = $e('fmPlace' + i), groups = {};
      PLACES.forEach(p => (groups[p.group] = groups[p.group] || []).push(p));
      sel.innerHTML = Object.entries(groups).map(([g, ps]) => `<optgroup label="${esc(g)}">${ps.map(p => `<option value="${esc(p.id)}"${p.ok ? '' : ' disabled'}>${esc(p.name)}${p.mode === 'ro' ? ' (read only)' : ''}${p.ok ? '' : ' - not reachable'}</option>`).join('')}</optgroup>`).join('');
      if (!place(P[i].place)) {
        const pick = (PLACES.filter(p => p.ok)[i] || PLACES.find(p => p.ok) || {}).id || '';
        P[i].place = pick; P[i].path = '';
      }
      sel.value = P[i].place;
      if (!loaded || !P[i].data) go(i, P[i].place, P[i].path);
    });
    loaded = true; jobs();
  }

  async function go(i, pid, path) {
    if (!pid) return;
    P[i].place = pid; P[i].path = path || ''; P[i].sel = new Set(); $e('fmPlace' + i).value = pid;
    $e('fmList' + i).innerHTML = '<p class="small dim" style="margin:8px">Looking...</p>';
    try {
      const d = await jget('/api/x/files/list?place=' + encodeURIComponent(pid) + '&path=' + encodeURIComponent(P[i].path));
      if (P[i].place !== pid) return;
      P[i].data = d; if (isRemote(place(pid)) && !P[i].path) ROOTS[pid] = d.entries.map(e => e.name);
      draw(i);
    } catch (e) { P[i].data = null; $e('fmList' + i).innerHTML = `<p class="small" style="margin:8px;color:#e88">${esc(e.message)}</p>`; }
  }

  function draw(i) {
    const d = P[i].data, p = place(P[i].place); if (!d || !p) return;
    const lock = p.kind === 'inbox' ? '<span class="fmLock drop">drop only</span>' : p.kind === 'remote' ? '<span class="fmLock drop">take only</span>' : p.mode === 'rw' ? '<span class="fmLock rw">read/write</span>' : '<span class="fmLock">read only</span>';
    const parts = isRemote(p) ? (d.path ? [d.path] : []) : (d.path ? d.path.split('/') : []);
    let acc = '';
    $e('fmCrumb' + i).innerHTML = lock + ' <a data-p="">' + esc(p.name) + '</a>' + parts.map(x => { acc = isRemote(p) ? x : (acc ? acc + '/' + x : x); return ' \\ <a data-p="' + esc(acc) + '">' + esc(x) + '</a>'; }).join('');
    $e('fmCrumb' + i).querySelectorAll('a').forEach(a => a.onclick = () => go(i, P[i].place, a.dataset.p));
    $e('fmNote' + i).textContent = d.note || '';
    const canDrag = p.kind === 'local' || p.kind === 'remote';
    $e('fmList' + i).innerHTML = d.entries.length ? `<table><thead><tr><th></th><th>Name</th><th class="r">Size</th><th class="d">Date</th></tr></thead><tbody>${d.entries.map(e =>
      `<tr class="row${e.dir ? ' dir' : ''}${P[i].sel.has(e.name) ? ' sel' : ''}" data-name="${esc(e.name)}" draggable="${canDrag}">
        <td><input type="checkbox" aria-label="Pick ${esc(e.name)}"${P[i].sel.has(e.name) ? ' checked' : ''}></td><td class="n">${e.dir ? '&#128193; ' : ''}${esc(e.name)}</td>
        <td class="r">${e.dir ? '' : size(e.size)}</td><td class="d">${when(e.mtime)}</td></tr>`).join('')}</tbody></table>`
      : '<p class="small dim" style="margin:8px">' + (p.kind === 'inbox' ? 'Drop files here.' : 'Empty folder.') + '</p>';
    const w = !!d.writable && p.kind === 'local';
    $e('fmMk' + i).disabled = !w; $e('fmDel' + i).disabled = !w; $e('fmDl' + i).disabled = p.kind !== 'local';
    $e('fmCopy' + i).disabled = $e('fmMove' + i).disabled = !canDrag || (p.kind === 'remote' && !d.path);
    $e('fmUpF' + i).disabled = !d.writable; $e('fmUpF' + i).parentElement.style.opacity = d.writable ? '' : '.45';
  }

  async function send(from, op, drop) {
    const to = drop ? drop.pane : 1 - from;
    const sp = place(P[from].place), dp = place(P[to].place);
    const items = drop ? drop.items : [...P[from].sel];
    if (!items.length) return say('Tick files or folders first (or drag them).', true);
    if (!sp || (sp.kind !== 'local' && sp.kind !== 'remote')) return say('Nothing can be taken out of an inbox.', true);
    if (!dp) return;
    if (dp.kind === 'remote' || (dp.kind === 'local' && dp.mode !== 'rw')) return say(dp.name + ' is read only: nothing can be put there.', true);
    if (op === 'move' && sp.mode !== 'rw' && sp.mode !== 'pull') return say(sp.name + ' is read only, so nothing can be moved out of it. Copy instead.', true);
    let path = P[to].path; if (drop && drop.sub) path = join(dp, path, drop.sub);
    const where = dp.kind === 'inbox' ? dp.pc + "'s inbox (Downloads\\From Local-Brain)" : dp.name + (path ? ' \\ ' + path.replace(/\//g, '\\') : '');
    const what = items.length === 1 ? '"' + items[0] + '"' : items.length + ' items';
    if (isRemote(sp) && dp.kind === 'inbox' && dp.node === sp.node) return say('Those are already on ' + sp.pc + '.', true);
    const msg = isRemote(sp)
      ? (op === 'move' ? `MOVE ${what} from ${sp.pc} to ${where}?

${sp.pc} sends them, both ends check every file matches (SHA-256), and only then the originals go to ${sp.pc}'s Recycle Bin.`
                       : `Copy ${what} from ${sp.pc} to ${where}?

${sp.pc} sends them and both ends check every file (SHA-256). The originals stay on ${sp.pc}.`)
      : op === 'move'
      ? `MOVE ${what} to ${where}?\n\nThis copies them there, checks every copy matches (SHA-256), and only then DELETES the originals from ${sp.name}.`
      : `Copy ${what} to ${where}?\n\nThe originals stay where they are. Every copy is checked (SHA-256).`;
    if (!confirm(msg)) return;
    try {
      await jpost('/api/x/files/copy', {op, items: items.map(n => ({place: sp.id, path: join(sp, P[from].path, n)})), to: {place: dp.id, path}});
      say((op === 'move' ? 'Move' : 'Copy') + ' started: see Jobs below.'); P[from].sel = new Set(); draw(from); jobs(true);
    } catch (e) { say(e.message, true); }
  }

  function download(i) {
    const p = place(P[i].place); const files = [...P[i].sel].filter(n => (P[i].data.entries.find(e => e.name === n) || {}).dir === false);
    if (!files.length) return say('Tick one or more files (not folders) to download.', true);
    files.forEach((n, k) => setTimeout(() => {
      const a = document.createElement('a'); a.href = '/api/x/files/download?place=' + encodeURIComponent(p.id) + '&path=' + encodeURIComponent(join(p, P[i].path, n));
      a.download = n; document.body.appendChild(a); a.click(); a.remove(); }, k * 700));
  }

  async function mkdir(i) {
    const n = prompt('Name of the new folder:'); if (!n) return;
    try { const j = await jpost('/api/x/files/mkdir', {place: P[i].place, path: P[i].path, name: n}); say(j.message); go(i, P[i].place, P[i].path); } catch (e) { say(e.message, true); }
  }

  async function del(i) {
    const p = place(P[i].place); const items = [...P[i].sel];
    if (!items.length) return say('Tick what to delete first.', true);
    if (!confirm(`Delete ${items.length === 1 ? '"' + items[0] + '"' : items.length + ' items'} from ${p.name}?\n\nThey are moved to the _Local-Brain-Trash folder on that same drive (nothing is erased; move them back to undo).`)) return;
    try { const j = await jpost('/api/x/files/trash', {place: p.id, paths: items.map(n => join(p, P[i].path, n)), confirm: true}); say(j.message); go(i, P[i].place, P[i].path); } catch (e) { say(e.message, true); }
  }

  function upload(i, files, sub) {
    const p = place(P[i].place); if (!p || !files.length) return;
    if (!(p.kind === 'inbox' || (p.kind === 'local' && p.mode === 'rw'))) return say(p.name + ' is read only: nothing can be put there.', true);
    const path = sub ? join(p, P[i].path, sub) : P[i].path;
    files.forEach(f => {
      const u = {id: ++upN, name: f.name, size: f.size, got: 0, state: 'uploading', note: '', to: p.kind === 'inbox' ? p.pc + "'s inbox" : p.name + (path ? ' \\ ' + path : '')};
      const x = new XMLHttpRequest(); u.x = x; UPS.unshift(u);
      x.open('POST', p.kind === 'inbox' ? '/api/files/upload?node=' + encodeURIComponent(p.node) + '&name=' + encodeURIComponent(f.name)
                                         : '/api/x/files/upload?place=' + encodeURIComponent(p.id) + '&path=' + encodeURIComponent(path) + '&name=' + encodeURIComponent(f.name));
      x.upload.onprogress = e => { u.got = e.loaded; drawJobs(); };
      x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) {}
        if (x.status === 200 && !j.error) { u.state = 'done'; u.got = u.size; u.note = p.kind === 'inbox' ? 'sent: the PC fetches it in a few seconds (Neurons page shows it)' : 'saved as ' + (j.name || f.name); if (P[i].place === p.id) go(i, P[i].place, P[i].path); }
        else { u.state = 'failed'; u.note = j.error || ('HTTP ' + x.status); } drawJobs(); };
      x.onerror = () => { u.state = 'failed'; u.note = 'the upload broke off'; drawJobs(); };
      x.onabort = () => { u.state = 'cancelled'; u.note = 'stopped; the half file was thrown away'; drawJobs(); };
      x.send(f); drawJobs();
    });
  }

  async function jobs(force) {
    if (!isOn() && !force) return;
    try { const j = await jget('/api/x/files/jobs'); JOBS = j.jobs || []; drawJobs(); } catch (e) {}
  }

  function drawJobs() {
    const rows = UPS.slice(0, 10).map(u => ({id: 'u' + u.id, up: u, op: 'upload', what: u.name, to: u.to, state: u.state === 'uploading' ? 'running' : u.state,
      pct: u.size ? Math.round(100 * u.got / u.size) : 100, phase: u.state === 'uploading' ? 'uploading ' + size(u.got) + ' of ' + size(u.size) : '', note: u.note, at: ''}))
      .concat(JOBS.map(j => ({...j, phase: j.phase || '', pct: Math.round(j.pct)})));
    $e('fmJobs').innerHTML = rows.length ? rows.map(j => `<div class="fmJob ${esc(j.state)}"><div><b>${esc(j.op)}</b> ${esc(j.what)} <span class="dim">&rarr; ${esc(j.to)}</span><br>
      <span class="dim">${esc(j.at)} ${esc(j.state)}${j.phase ? ': ' + esc(j.phase) : ''}${j.note ? ' - ' + esc(j.note) : ''}</span></div>
      <div><div class="fmBar"><i style="width:${Math.min(100, j.pct || 0)}%"></i></div><span class="dim">${j.pct || 0}%${j.total ? ' of ' + size(j.op === 'upload' ? j.total : j.total / 2) : ''}</span></div>
      <div>${(j.state === 'running' || j.state === 'waiting') ? `<button class="btn sm quiet" data-cancel="${esc(j.id)}">Cancel</button>` : ''}</div></div>`).join('') : 'Nothing yet.';
    $e('fmJobs').querySelectorAll('button[data-cancel]').forEach(b => b.onclick = async () => {
      const id = b.dataset.cancel;
      if (id[0] === 'u') { const u = UPS.find(x => 'u' + x.id === id); if (u && u.x) u.x.abort(); return; }
      try { const j = await jpost('/api/x/files/cancel', {id}); say(j.message); jobs(true); } catch (e) { say(e.message, true); }
    });
  }

  function tick() {
    if (!isOn()) return;
    const busy = JOBS.some(j => j.state === 'running' || j.state === 'waiting');
    const was = tick.busy; tick.busy = busy;
    if (busy || Date.now() - (tick.at || 0) > 6000) { tick.at = Date.now(); jobs(); }
    if (was && !busy) [0, 1].forEach(i => go(i, P[i].place, P[i].path));      // a job just finished: show the new files
  }
  function start() { add(); setInterval(tick, 1500); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
