// x_transcode.js - "Convert files" card on the Jobs page (parts\94wc_transcode.py, glia-transcode, Dec 8).
// Three tabs (Video, Textures, 3D LODs): pick files, pick settings from dropdowns, see the exact command of every part and which
// PCs can take it, then Start. The work runs as an ordinary Glia job (it also shows in the Queue below).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {now: 'var(--ok,#6c6)', later: 'var(--warn,#e8c547)', no: 'var(--bad,#d78)', running: 'var(--heat,#f90)', queued: 'var(--lc-idle,#7a8fb8)',
               done: 'var(--ok,#6c6)', partial: 'var(--warn,#e8c547)', failed: 'var(--bad,#d78)', cancelled: '#888'};
  const pill = (s, t) => `<span style="display:inline-block;min-width:64px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#888'};color:#000;font-weight:600;font-size:12px">${esc(t || s)}</span>`;
  const TABS = [['video', 'Video'], ['textures', 'Textures'], ['lods', '3D LODs']];
  const OPT = {
    video: [['codec', 'Codec', [['h264', 'H.264 (plays everywhere)'], ['h265', 'H.265 (about half the size)'], ['av1', 'AV1 (smallest, slowest)']]],
            ['crf', 'Quality', [['18', '18 (near perfect, big)'], ['23', '23 (good, normal size)'], ['28', '28 (small, softer)'], ['35', '35 (AV1: small)']], '23'],
            ['preset', 'Speed', [['fast', 'Fast'], ['medium', 'Medium'], ['slow', 'Slow (smaller file)']], 'medium'],
            ['height', 'Size', [['keep', 'Keep the size'], ['2160', '4K (2160)'], ['1440', '1440'], ['1080', '1080p'], ['720', '720p'], ['480', '480p']]],
            ['audio', 'Sound', [['aac', 'Keep the sound (AAC)'], ['none', 'No sound']]],
            ['container', 'File type', [['mp4', '.mp4'], ['mkv', '.mkv']]],
            ['parts', 'Chunks', [['2', '2'], ['4', '4'], ['6', '6'], ['8', '8'], ['12', '12'], ['16', '16']], '4'],
            ['join', 'Join', [['yes', 'Join into one file'], ['no', 'Keep the chunks only']]]],
    textures: [['format', 'Make', [['ktx2', 'KTX2 (web / glTF, small on the GPU)'], ['bc7', 'BC7 .dds (PC games, Unity / Unreal)'], ['webp', 'WebP (small pictures)'], ['all', 'All three']]],
               ['quality', 'Quality', [['small', 'Smallest files'], ['balanced', 'Balanced'], ['best', 'Best looking']], 'balanced'],
               ['mips', 'Mipmaps', [['yes', 'Yes (for 3D)'], ['no', 'No']]],
               ['color', 'Pictures are', [['color', 'Colour pictures'], ['data', 'Data maps (normal / roughness)']]]],
    lods: [['ratios', 'LOD sizes', [['0.5,0.25,0.1', '50 %, 25 %, 10 %'], ['0.75,0.5,0.25', '75 %, 50 %, 25 %'], ['0.5,0.25', '50 %, 25 %'], ['0.5', '50 %'], ['0.25,0.1', '25 %, 10 %']]]]
  };
  let S = null, tab = 'video', files = {video: [], textures: [], lods: []}, opts = {video: {}, textures: {}, lods: {}}, plan = null, planErr = '', timer = 0;
  let pick = null;            // {path, data} while the picker is open

  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  async function post(b, quiet, again) {
    try {
      const r = await fetch('/api/x/transcode', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !again) {          // the owner's workspace has a PIN not entered on this tab yet (like x_glia.js)
        const v = prompt('This workspace has a PIN. Enter it to convert files:'); if (v === null) return {};
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, quiet, true);
      }
      if (j.error && !quiet) alert(j.error); return j;
    } catch (e) { if (!quiet) alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function addCard() {
    if ($e('tcCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'tcCard';
    c.innerHTML = `<h3 style="margin-top:0">Convert files <span class="small dim" style="font-weight:normal">videos, textures and 3D models, split over the helper PCs</span></h3>
      <div class="acts" style="gap:6px;align-items:center;flex-wrap:wrap" id="tcTabs"></div>
      <p class="small" id="tcReady" style="margin:6px 0"></p>
      <div id="tcForm"></div><div id="tcPlan"></div><div id="tcJobs"></div>`;
    const top = $e('glTop'); const after = top ? top.closest('.card') || top : null;
    if (after && after.parentNode === sec) sec.insertBefore(c, after.nextSibling); else sec.appendChild(c);
    return true;
  }

  async function load() {
    if (!addCard()) return;
    try { const r = await fetch('/api/x/transcode'); S = await r.json(); } catch (e) { return; }
    drawTabs(); drawReady(); drawJobs();
    if (!$e('tcForm').dataset.drawn) drawForm();
  }

  function drawTabs() {
    $e('tcTabs').innerHTML = TABS.map(([k, t]) => `<button class="btn${k === tab ? ' go' : ''}" data-tab="${k}">${t}</button>`).join('')
      + `<span style="flex:1"></span><button class="btn" id="tcCheck" title="Asks every helper PC which converters it has (toktx, basisu, texconv, compressonatorcli, cwebp, ffmpeg's encoders)">Check texture tools</button>`;
    $e('tcTabs').querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { tab = b.dataset.tab; plan = null; planErr = ''; closePick(); drawTabs(); drawForm(); });
    $e('tcCheck').onclick = async () => { const j = await post({action: 'tools', refresh: true}); if (j.note) { $e('tcCheck').textContent = 'Checking...'; setTimeout(load, 8000); setTimeout(load, 30000); } };
  }

  function drawReady() {
    const pcs = S.pcs || [];
    const fmt = f => pcs.filter(p => p.formats && p.formats[f]).map(p => p.name);
    const tex = ['ktx2', 'bc7', 'webp'].map(f => `${f.toUpperCase()}: ${fmt(f).length ? esc(fmt(f).join(', ')) : '<span class="dim">no PC known</span>'}`).join(' · ');
    $e('tcReady').innerHTML = `${S.ready ? '' : '<b style="color:var(--bad,#d78)">Not ready:</b> '}${esc(S.why || '')}<br><span class="small dim">Texture tools: ${tex}${pcs.some(p => p.state !== 'ok') ? ' (some PCs not checked yet: press Check texture tools)' : ''}</span>`;
  }

  function field(k, label, choices, def) {
    const cur = opts[tab][k] ?? def ?? choices[0][0];
    return `<label>${esc(label)}<select data-o="${k}">${choices.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></label>`;
  }

  function drawForm() {
    const box = $e('tcForm'); box.dataset.drawn = '1';
    const fl = files[tab];
    const what = {video: 'video', textures: 'PNG / JPG pictures or a folder of them', lods: '.glb / .fbx / .obj models'}[tab];
    const list = fl.length ? fl.map((f, i) => `<span class="small" style="display:inline-block;margin:2px 6px 2px 0;padding:1px 6px;border:1px solid var(--line,#444);border-radius:6px">${esc(f)} <a href="#" data-rm="${i}" title="remove">x</a></span>`).join('')
                           : `<span class="small dim">No ${tab === 'video' ? 'video' : 'files'} picked yet.</span>`;
    box.innerHTML = `<div style="margin:6px 0"><b>${tab === 'video' ? 'Video' : 'Files'}:</b> ${list}
        <button class="btn" id="tcPickBtn">Pick ${esc(what)}...</button>${fl.length ? ' <button class="btn" id="tcClr">Clear</button>' : ''}</div>
      <div id="tcPick" style="display:none"></div>
      <div class="acts" style="gap:10px;align-items:end;flex-wrap:wrap">${OPT[tab].map(o => field(...o)).join('')}
        <label>Name (optional)<input type="text" id="tcTitle" maxlength="80" style="width:200px" value="${esc(opts[tab]._title || '')}"></label></div>
      <p class="small dim" style="margin:6px 0">${{video: 'The video is cut into chunks; each free PC with ffmpeg encodes one, then one PC joins them without encoding again. Files over 400 MB go in ' + esc((S && S.share_inputs) || 'the Glia inputs folder on the cluster share') + '.',
        textures: 'Each part takes a few pictures; a PC uses the first converter it has and says so in report.txt. Files must be inside ' + esc((S && S.root) || 'the Local-Brain folder') + '.',
        lods: 'Blender (no window) makes LOD0 plus one lighter copy per size, all as .glb. One model per part. Files must be inside ' + esc((S && S.root) || 'the Local-Brain folder') + '.'}[tab]}</p>
      <div class="acts"><button class="btn" id="tcPrev">Show what will run</button><button class="btn go" id="tcGo" ${fl.length ? '' : 'disabled'}>Start converting</button><span class="small dim" id="tcNote"></span></div>`;
    $e('tcPickBtn').onclick = () => openPick(fl.length ? dirOf(fl[fl.length - 1]) : '');
    if ($e('tcClr')) $e('tcClr').onclick = () => { files[tab] = []; plan = null; drawForm(); drawPlan(); };
    box.querySelectorAll('[data-rm]').forEach(a => a.onclick = ev => { ev.preventDefault(); files[tab].splice(+a.dataset.rm, 1); drawForm(); later(); });
    box.querySelectorAll('[data-o]').forEach(s => s.onchange = () => { opts[tab][s.dataset.o] = s.value; later(); });
    $e('tcTitle').oninput = e => { opts[tab]._title = e.target.value; later(); };
    $e('tcPrev').onclick = () => preview();
    $e('tcGo').onclick = () => start();
    drawPlan();
  }
  const dirOf = p => p.replace(/[\\/][^\\/]*$/, '');
  // a change makes the shown plan old: it goes away until the new one is in (Start always works out a fresh one first)
  const later = () => { clearTimeout(timer); plan = null; planErr = ''; drawPlan(); if (files[tab].length) timer = setTimeout(preview, 700); };

  function req(action) {
    const o = {}; OPT[tab].forEach(([k, _l, ch, def]) => o[k] = opts[tab][k] ?? def ?? ch[0][0]);      // exactly what the dropdowns show
    const title = opts[tab]._title || '';
    return {action, tab, files: files[tab], options: o, title};
  }

  async function preview() {
    if (!files[tab].length) { plan = null; planErr = ''; drawPlan(); return; }
    const want = tab; $e('tcNote').textContent = 'Working out the commands...';
    const j = await post(req('plan'), true);
    if (want !== tab) return;
    plan = j.ok ? j : null; planErr = j.ok ? '' : (j.error || 'no answer'); $e('tcNote').textContent = ''; drawPlan();
  }

  async function start() {
    if (!files[tab].length) return;
    clearTimeout(timer); await preview();                      // what the confirm shows = what is sent
    if (!plan) return;
    const can = (plan.pcs || []).filter(p => p.state !== 'no').length;
    if (!confirm(`Start "${plan.title}"?\n\n${plan.parts} part(s) go to the Glia queue. ${can ? can + ' PC(s) can take them.' : 'No PC can take them yet: they will wait.'}`)) return;
    const j = await post(req('start'));
    if (j.ok) { files[tab] = []; plan = null; drawForm(); $e('tcNote').textContent = j.text || ('Queued ' + j.job); load(); }
  }

  function drawPlan() {
    const box = $e('tcPlan'); if (!box) return;
    if (planErr) { box.innerHTML = `<p class="small" style="color:var(--bad,#d78)">${esc(planErr)}</p>`; return; }
    if (!plan) { box.innerHTML = ''; return; }
    const st = {now: 'can take it now', later: 'not right now', no: "can't"};
    const pcs = (plan.pcs || []).map(p => `<tr style="border-top:1px solid var(--line,#333)"><td style="padding:3px 6px"><b>${esc(p.name)}</b></td><td>${pill(p.state, st[p.state])}</td>
        <td class="small">${esc(p.why || 'free')}</td><td class="small dim">${esc((p.tools || []).join(', ') || 'no Glia tools')}${p.tex && p.tex.length ? ' · ' + esc(p.tex.join(', ')) : ''}${p.enc && p.enc.length ? ' · ' + esc(p.enc.join(', ')) : ''}</td></tr>`).join('');
    const show = (plan.commands || []).slice(0, 12);
    const more = (plan.commands || []).length - show.length;
    const cmds = show.map(c => `<div style="margin:6px 0"><b class="small">${esc(c.part)}</b> <span class="small dim">${esc((c.files || []).slice(0, 6).join(', '))}${(c.files || []).length > 6 ? ' +' + ((c.files || []).length - 6) + ' more' : ''}${c.note ? ' · ' + esc(c.note) : ''}</span>
        <pre class="small" style="margin:2px 0;white-space:pre-wrap;word-break:break-all">${esc(c.cmd)}</pre>${c.alt ? `<div class="small dim">if that tool is missing:</div><pre class="small dim" style="margin:2px 0;white-space:pre-wrap;word-break:break-all">${esc(c.alt)}</pre>` : ''}</div>`).join('');
    box.innerHTML = `<div style="margin-top:8px;padding:8px;border:1px solid var(--line,#444);border-radius:8px">
        <b>What will run:</b> ${esc(plan.title)} · ${plan.parts} part(s) · recipe <code>${esc(plan.kind)}</code>
        ${(plan.notes || []).map(n => `<div class="small">${esc(n)}</div>`).join('')}
        <table style="width:100%;border-collapse:collapse;margin:6px 0"><tr><th style="text-align:left;padding:3px 6px">PC</th><th></th><th style="text-align:left">Why</th><th style="text-align:left">Tools</th></tr>${pcs || '<tr><td class="small dim">No helper PCs.</td></tr>'}</table>
        ${cmds}${more > 0 ? `<p class="small dim">...and ${more} more part(s) like these.</p>` : ''}</div>`;
  }

  // ---- the picker: folders and the right files under C:\LocalAI (and N:\Glia\inputs for videos)
  async function openPick(path) {
    const j = await post({action: 'browse', tab, path}, true);
    if (!j.ok) { if (path) return openPick(''); alert(j.error || 'cannot list that folder'); return; }
    if (!path && (j.roots || []).length === 1) return openPick(j.roots[0].path);          // one place only: open it straight away
    pick = j; drawPick();
  }
  function closePick() { pick = null; const b = $e('tcPick'); if (b) { b.style.display = 'none'; b.innerHTML = ''; } }
  function drawPick() {
    const b = $e('tcPick'); if (!pick) return closePick();
    const multi = tab !== 'video';
    const J = (a, n) => a.replace(/[\\/]+$/, '') + '\\' + n;
    const roots = (pick.roots || []).map(r => `<button class="btn" data-go="${esc(r.path)}">${esc(r.name)}</button>`).join(' ');
    const dirs = pick.path ? (pick.dirs || []).map(d => `<div><a href="#" data-go="${esc(J(pick.path, d))}">[${esc(d)}]</a></div>`).join('') : '';
    const fl = (pick.files || []).map(f => multi ? `<div><label class="small" style="margin:0"><input type="checkbox" data-f="${esc(J(pick.path, f.name))}"> ${esc(f.name)} <span class="dim">${f.mb} MB</span></label></div>`
                                                 : `<div><a href="#" data-one="${esc(J(pick.path, f.name))}">${esc(f.name)}</a> <span class="small dim">${f.mb} MB</span></div>`).join('');
    b.style.display = '';
    b.innerHTML = `<div style="margin:6px 0;padding:8px;border:1px solid var(--line,#444);border-radius:8px;max-height:360px;overflow:auto">
      <div class="acts" style="gap:6px;align-items:center;flex-wrap:wrap">${roots}${pick.parent ? ` <button class="btn" data-go="${esc(pick.parent)}">Up</button>` : ''}
        <code class="small">${esc(pick.path || 'pick a place')}</code><span style="flex:1"></span>
        ${multi && pick.path && (pick.files || []).length ? '<button class="btn" id="tcAll">Use this whole folder</button><button class="btn go" id="tcAdd">Add ticked</button>' : ''}
        <button class="btn" id="tcClose">Close</button></div>
      ${dirs}${fl || (pick.path ? '<p class="small dim">No ' + ({video: 'videos', textures: 'PNG / JPG pictures', lods: 'models'}[tab]) + ' in this folder.</p>' : '')}</div>`;
    b.querySelectorAll('[data-go]').forEach(a => a.onclick = ev => { ev.preventDefault(); openPick(a.dataset.go); });
    b.querySelectorAll('[data-one]').forEach(a => a.onclick = ev => { ev.preventDefault(); files.video = [a.dataset.one]; closePick(); drawForm(); preview(); });
    $e('tcClose').onclick = closePick;
    if ($e('tcAll')) $e('tcAll').onclick = () => { add([pick.path]); };
    if ($e('tcAdd')) $e('tcAdd').onclick = () => { add([...b.querySelectorAll('[data-f]:checked')].map(x => x.dataset.f)); };
  }
  function add(list) {
    if (!list.length) return;
    files[tab] = [...new Set(files[tab].concat(list))]; closePick(); drawForm(); preview();
  }

  function drawJobs() {
    const J = S.jobs || [];
    $e('tcJobs').innerHTML = J.length ? `<div style="margin-top:8px"><b class="small">Recent conversions</b> <span class="small dim">(details, Cancel and Retry in the Queue below)</span>
      ${J.map(j => { const c = j.counts || {}; const n = Object.values(c).reduce((a, b) => a + b, 0);
        return `<div class="small" style="margin:3px 0">${pill(j.status)} <b>${esc(j.title)}</b> <span class="dim">${esc(j.kind)} · ${c.done || 0}/${n} parts · ${esc(j.at)}</span>${j.out ? ` · <code>${esc(j.out)}</code>` : ''}</div>`; }).join('')}</div>` : '';
  }

  const boot = setInterval(() => { if (addCard()) { clearInterval(boot); load(); } }, 800);
  setInterval(() => { const s = $e('jobs'); if (s && s.offsetParent !== null) load(); }, 10000);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('button[data-page="jobs"]'); if (b) setTimeout(load, 100); });
})();
