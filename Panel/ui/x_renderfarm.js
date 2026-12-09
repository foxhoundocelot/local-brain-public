// x_renderfarm.js - "Render a .blend" on the Jobs page (parts\94wb_renderfarm.py, Dec 8). A small wizard over Glia's render farm:
// 1 pick the file, 2 frames / chunk size / CPU or GPU, 3 see which PCs take chunks BEFORE starting, then each render's chunks,
// Retry failed chunks, the output folder and Collect. Glia's own Queue below still shows every job.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {running: 'var(--heat,#f90)', sending: 'var(--heat,#f90)', queued: 'var(--lc-idle,#7a8fb8)', waiting: '#b0a0d8', done: 'var(--ok,#6c6)',
               failed: 'var(--bad,#d78)', cancelled: '#888', now: 'var(--ok,#6c6)', later: 'var(--warn,#e8c547)', never: '#888'};
  const pill = (s, t) => `<span style="display:inline-block;min-width:64px;text-align:center;padding:1px 8px;border-radius:9px;background:${COL[s] || '#888'};color:#000;font-weight:600;font-size:12px">${esc(t || s)}</span>`;
  const bar = p => p == null ? '<span class="dim small">--</span>' : `<div style="height:8px;width:90px;border-radius:4px;background:var(--line,#333);overflow:hidden;display:inline-block;vertical-align:middle"><div style="height:100%;width:${Math.max(0, Math.min(100, p))}%;background:var(--heat,#f90)"></div></div> <span class="small">${p}%</span>`;
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  let S = null, busy = false, planT = null, open = new Set(), collected = {};
  const F = {scene: '', start: 1, end: 48, chunk: 10, device: 'cpu', samples: 0, fps: '24', stitch: 'yes', audio: '', title: ''};

  // the workspace and PIN go with every change, like Glia's page (x_glia.js): a PIN error asks for the PIN once and tries again.
  // quiet = a background read: no alert and no PIN prompt (the answer's error is shown where it belongs instead)
  async function post(b, quiet, again) {
    try {
      const r = await fetch('/api/x/renderfarm', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
      const j = await r.json();
      if (j.error && /PIN/i.test(j.error) && !quiet && !again) {
        const v = prompt('This workspace has a PIN. Enter it to use the render farm:'); if (v === null) return j;
        try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {}
        return post(b, quiet, true);
      }
      if (j.error && !quiet) alert(j.error); return j;
    } catch (e) { if (!quiet) alert('Local-Brain did not answer: ' + e); return {}; }
  }

  function addCard() {
    if ($e('rfCard')) return true;
    const sec = $e('jobs'); if (!sec) return false;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'rfCard';
    c.innerHTML = `<h3 style="margin-top:0">Render a .blend <span class="small dim" style="font-weight:normal">(Blender render farm: chunks of frames on every free PC with Blender, then one video)</span></h3>
      <div id="rfReady" class="small"></div>
      <div style="display:grid;grid-template-columns:minmax(320px,1fr) minmax(320px,1fr);gap:14px;margin-top:8px">
        <div>
          <div class="small"><b>1. The file</b> <span class="dim">(pack it first in Blender: File &gt; External Data &gt; Pack Resources, then save. Over 400 MB: put it in N:\\Glia\\inputs)</span></div>
          <div class="acts" style="gap:6px;margin:4px 0"><select id="rfIn" style="max-width:100%"><option value="">-- pick from N:\\Glia\\inputs --</option></select><button class="btn" id="rfInRe" title="Look in the inputs folder again">Refresh</button></div>
          <div class="acts" style="gap:6px"><input type="text" id="rfScene" placeholder="or a path: C:\\LocalAI\\...\\scene.blend" style="flex:1;min-width:240px"><button class="btn" id="rfBrowse">Browse...</button></div>
          <div id="rfBr" style="display:none;max-height:220px;overflow:auto;border:1px solid var(--line,#333);border-radius:6px;padding:4px 8px;margin-top:4px"></div>
          <div class="small" style="margin-top:10px"><b>2. What to render</b></div>
          <div class="acts" style="gap:8px;flex-wrap:wrap;align-items:end">
            <label class="small">First frame<input type="number" id="rfStart" min="0" max="9999" style="width:80px"></label>
            <label class="small">Last frame<input type="number" id="rfEnd" min="0" max="9999" style="width:80px"></label>
            <label class="small">Frames per chunk<input type="number" id="rfChunk" min="1" max="500" style="width:80px"></label>
            <label class="small">Use<select id="rfDev"><option value="cpu">CPU</option><option value="gpu">GPU (Cycles)</option></select></label>
            <label class="small">Samples (0 = file)<input type="number" id="rfSamples" min="0" max="20000" style="width:80px"></label>
            <label class="small">Video<select id="rfStitch"><option value="yes">stitch an mp4</option><option value="no">frames only</option></select></label>
            <label class="small">fps<select id="rfFps"><option>24</option><option>25</option><option>30</option><option>50</option><option>60</option></select></label>
          </div>
          <div class="acts" style="gap:6px;margin-top:6px"><label class="small" style="flex:1">Music for the video (optional)<select id="rfAudio" style="width:100%"><option value="">none</option></select></label>
            <label class="small" style="flex:1">Name (optional)<input type="text" id="rfTitle" maxlength="80" style="width:100%"></label></div>
        </div>
        <div>
          <div class="small"><b>3. What will happen</b> <span class="dim">(checked before anything starts)</span></div>
          <div id="rfPlan" class="small" style="margin-top:4px"><span class="dim">Pick a file to see the plan.</span></div>
          <div class="acts" style="margin-top:8px;gap:8px"><button class="btn go" id="rfGo" disabled>Start render</button><span class="small dim" id="rfGoNote"></span></div>
        </div>
      </div>
      <h4 style="margin:14px 0 4px">Renders</h4><div id="rfJobs"></div>
      <details style="margin-top:8px"><summary class="small">Auto-retry and log</summary>
        <div class="acts small" style="gap:8px;margin:6px 0;align-items:center">Glia already tries a failed chunk once on another PC. After that, retry failed chunks up to
          <input type="number" id="rfRetry" min="0" max="5" style="width:60px"> more times by itself (0 = off). <button class="btn" id="rfRetrySave">Save</button></div>
        <div id="rfLog" class="small dim"></div></details>`;
    const top = $e('glTop'); if (top && top.nextSibling) sec.insertBefore(c, top.nextSibling); else sec.appendChild(c);
    const set = (id, k) => { const el = $e(id); el.value = F[k]; el.addEventListener('input', () => { F[k] = el.type === 'number' ? +el.value : el.value; plan(); }); el.addEventListener('change', () => { F[k] = el.type === 'number' ? +el.value : el.value; plan(); }); };
    set('rfScene', 'scene'); set('rfStart', 'start'); set('rfEnd', 'end'); set('rfChunk', 'chunk'); set('rfDev', 'device'); set('rfSamples', 'samples');
    set('rfStitch', 'stitch'); set('rfFps', 'fps'); set('rfAudio', 'audio'); set('rfTitle', 'title');
    $e('rfIn').onchange = e => { if (e.target.value) { F.scene = e.target.value; $e('rfScene').value = F.scene; plan(); } };
    $e('rfBrowse').onclick = () => { const b = $e('rfBr'); if (b.style.display === 'none') { b.style.display = ''; browse(''); } else b.style.display = 'none'; };
    $e('rfGo').onclick = start;
    $e('rfRetrySave').onclick = () => post({action: 'settings', retry_max: +$e('rfRetry').value}).then(load);
    $e('rfInRe').onclick = () => loadInputs(true);
    loadInputs();
    return true;
  }

  async function loadInputs(asked) {
    const sel = $e('rfIn'), au = $e('rfAudio');
    const j = await post({action: 'inputs'}, !asked);
    if (!j.ok) { sel.innerHTML = `<option value="">${/PIN/i.test(j.error || '') ? 'needs the workspace PIN: press Refresh' : esc(j.error || 'the inputs folder did not answer')}</option>`; return; }
    sel.title = j.dir || '';
    sel.innerHTML = `<option value="">${j.reachable ? (j.blends.length ? '-- pick from N:\\Glia\\inputs --' : 'N:\\Glia\\inputs has no .blend files') : 'N:\\Glia\\inputs cannot be reached right now'}</option>`
      + j.blends.map(f => `<option value="${esc(f.path)}">${esc(f.name)} (${f.mb} MB, ${esc(f.date)})</option>`).join('');
    au.innerHTML = '<option value="">none</option>' + j.audio.map(f => `<option value="${esc(f.path)}">${esc(f.name)} (${f.mb} MB)</option>`).join('');
  }

  async function browse(dir) {
    const b = $e('rfBr'); b.innerHTML = '<span class="small dim">Looking...</span>';
    const j = await post({action: 'browse', dir});
    if (!j.ok) { b.innerHTML = `<span class="small" style="color:var(--bad,#d78)">${esc(j.error || 'cannot look there')}</span>`; return; }
    b.innerHTML = `<div class="small dim">${esc(j.dir || 'Places')}</div>`
      + (j.dir ? `<div><a href="#" data-d="${esc(j.up)}" class="small">&#8592; ${j.up ? 'up' : 'places'}</a></div>` : '')
      + (j.items.length ? j.items.map(it => it.dir ? `<div><a href="#" data-d="${esc(it.path)}" class="small">${esc(it.name)}\\</a>${it.ok === false ? ' <span class="small dim">(not reachable)</span>' : ''}</div>`
          : `<div><a href="#" data-f="${esc(it.path)}" class="small"><b>${esc(it.name)}</b></a> <span class="small dim">${it.mb} MB · ${esc(it.date)}</span></div>`).join('')
        : '<div class="small dim">No folders or .blend files here.</div>');
    b.querySelectorAll('a[data-d]').forEach(a => a.onclick = e => { e.preventDefault(); browse(a.dataset.d); });
    b.querySelectorAll('a[data-f]').forEach(a => a.onclick = e => { e.preventDefault(); F.scene = a.dataset.f; $e('rfScene').value = F.scene; b.style.display = 'none'; plan(); });
  }

  const params = () => ({scene: F.scene, start: F.start, end: F.end, chunk: F.chunk, device: F.device, samples: F.samples, fps: F.fps, stitch: F.stitch, audio: F.audio});
  function plan() {
    clearTimeout(planT);
    planT = setTimeout(async () => {
      const box = $e('rfPlan'), go = $e('rfGo');
      if (!F.scene) { box.innerHTML = '<span class="dim">Pick a file to see the plan.</span>'; go.disabled = true; return; }
      const p = await post(Object.assign({action: 'plan'}, params()), true);
      if (!p.pcs) { box.innerHTML = `<span style="color:var(--bad,#d78)">${esc(p.error || 'no answer')}</span>`; go.disabled = true; return; }
      const when = {now: 'takes chunks', later: 'waits', never: 'cannot'};
      box.innerHTML = (p.problems.length ? `<div style="color:var(--bad,#d78);margin-bottom:6px">${p.problems.map(esc).join('<br>')}</div>` : '')
        + `<div><b>${p.n_frames}</b> frames (${p.frames[0]}-${p.frames[1]}) in <b>${p.chunks.length}</b> chunks of ${p.chunk}${p.chunk_grew ? ' <span class="dim">(made bigger: at most 60 chunks)</span>' : ''}`
        + `${p.stitch ? ', then <b>1</b> stitch part for the video' + (p.stitch_pcs.length ? ' (on ' + esc(p.stitch_pcs.join(', ')) + ')' : '') : ''} = <b>${p.parts}</b> parts.</div>`
        + `<div>Blender <b>${esc(p.blender || '?')}</b> on <b>${esc(p.device)}</b>. ${p.file_mode === 'share' ? `The file (${p.file_mb} MB) is copied by each PC from the cluster share.` : p.file_mode === 'pack' ? `The file (${p.file_mb} MB) is sent from the hub to each PC.` : ''}</div>`
        + `<table class="small" style="margin-top:6px;border-collapse:collapse;width:100%"><tr><th style="text-align:left">PC</th><th></th><th style="text-align:left">about</th><th style="text-align:left">why</th></tr>`
        + p.pcs.map(c => `<tr style="border-top:1px solid var(--line,#333)"><td>${esc(c.name)}<div class="dim">Blender ${esc((c.blender_vers || []).join(', ') || 'none')}</div></td><td>${pill(c.when, when[c.when])}</td>
            <td>${c.est_chunks ? '~' + c.est_chunks + ' chunks' : '--'}</td><td>${esc(c.why)}</td></tr>`).join('') + '</table>'
        + `<div class="dim" style="margin-top:4px">Output: <code>${esc(p.out)}</code> (frames\\ and video\\). Failed chunks: Glia tries once more on another PC, then up to ${p.retry_max} more times by itself.</div>`;
      go.disabled = !p.can_start;
    }, 350);
  }

  async function start() {
    const go = $e('rfGo'); go.disabled = true;
    const j = await post(Object.assign({action: 'start', title: F.title}, params()));
    $e('rfGoNote').textContent = j.ok ? `Started ${j.job}: ${j.parts} parts${j.blender ? ', Blender ' + j.blender : ''}.` : '';
    if (j.ok) open.add(j.job);
    go.disabled = false; load();
  }

  function drawJobs() {
    const box = $e('rfJobs'); if (!box) return;
    if (!S.jobs.length) { box.innerHTML = '<p class="small dim">No renders yet.</p>'; return; }
    box.innerHTML = S.jobs.map(j => {
      const failed = (j.parts || []).filter(p => p.state === 'failed' || p.state === 'cancelled').length;
      const pct = j.frames_total ? Math.round(100 * j.frames_done / j.frames_total) : 0;
      let h = `<div style="border-top:1px solid var(--line,#333);padding:6px 0">
        <div class="acts" style="gap:10px;align-items:center;flex-wrap:wrap"><a href="#" data-o="${esc(j.id)}"><b>${esc(j.title)}</b></a> ${pill(j.pill || j.state)} ${bar(pct)}
          <span class="small">${j.frames_done}/${j.frames_total} frames · ${esc(j.device)} · Blender ${esc(j.blender || '?')}</span>
          ${failed ? `<button class="btn" data-retry="${esc(j.id)}">Retry failed chunks (${failed})</button>` : ''}
          ${j.state === 'running' || j.state === 'queued' ? `<button class="btn" data-cancel="${esc(j.id)}">Cancel</button>` : ''}
          <button class="btn" data-collect="${esc(j.id)}">Collect</button></div>
        <div class="small dim">${esc(j.text)}</div>
        <div class="small">Output folder: <code>${esc(j.folder)}</code> <button class="btn" data-copy="${esc(j.folder)}" style="padding:0 6px">copy</button></div>`;
      if (collected[j.id]) { const c = collected[j.id];
        h += `<div class="small" style="margin:4px 0 0 12px">${c.exists ? '' : 'Nothing has landed yet. '}Frames: <b>${c.frames}</b> of ${c.frames_wanted} in <code>${esc(c.frames_dir)}</code>${c.first ? ` (${esc(c.first)} ... ${esc(c.last)})` : ''}<br>
          Video: ${c.videos.length ? c.videos.map(v => '<code>' + esc(v) + '</code>').join(', ') : '<span class="dim">none yet</span>'}<br>
          ${c.logs.length ? `Chunk logs: ${c.logs.length} (in each chunk's folder, _job.log)` : ''}</div>`; }
      if (open.has(j.id)) h += (j.parts || []).map(p => `<div style="display:grid;grid-template-columns:110px 80px 70px 150px 1fr auto;gap:8px;align-items:center;margin-left:12px;padding:2px 0;border-top:1px dashed var(--line,#333)">
          <span class="small"><b>${esc(p.role === 'join' ? 'video' : p.name)}</b></span>${pill(p.state)}<span class="small">${p.frames ? p.frames[0] + '-' + p.frames[1] : 'stitch'}</span>
          <span class="small">${esc(p.pc || '--')} ${bar(p.state === 'done' ? 100 : p.pct)}</span>
          <span class="small dim">${esc(p.note)}${p.tries.length ? ' · tried on ' + esc(p.tries.join(', ')) : ''}${p.auto_retries ? ' · auto-retried ' + p.auto_retries + 'x' : ''}</span>
          <span>${p.state === 'failed' || p.state === 'cancelled' ? `<button class="btn" data-retry="${esc(j.id)}" data-part="${esc(p.id)}">Retry</button>` : ''}</span></div>`).join('');
      return h + '</div>';
    }).join('');
    box.querySelectorAll('a[data-o]').forEach(a => a.onclick = e => { e.preventDefault(); const k = a.dataset.o; open.has(k) ? open.delete(k) : open.add(k); drawJobs(); });
    box.querySelectorAll('button[data-retry]').forEach(b => b.onclick = () => post({action: 'retry', job: b.dataset.retry, part: b.dataset.part || ''}).then(load));
    box.querySelectorAll('button[data-cancel]').forEach(b => b.onclick = () => { if (confirm('Stop this render? Chunks already done stay in the folder.')) post({action: 'cancel', job: b.dataset.cancel}).then(load); });
    box.querySelectorAll('button[data-collect]').forEach(b => b.onclick = async () => { const c = await post({action: 'collect', job: b.dataset.collect}); if (c.ok) { collected[b.dataset.collect] = c; drawJobs(); } });
    box.querySelectorAll('button[data-copy]').forEach(b => b.onclick = () => { try { navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'copied'; } catch (e) { prompt('Copy this path:', b.dataset.copy); } });
  }

  function draw() {
    const pcs = S.pcs || [];
    const have = pcs.filter(p => p.blender).map(p => p.name + (p.blender_vers.length ? ' (' + p.blender_vers.join(', ') + ')' : ''));
    const miss = pcs.filter(p => !p.blender).map(p => p.name + (p.checked !== 'ok' ? ' (not checked yet)' : ''));
    $e('rfReady').innerHTML = (S.ready ? '' : `<div style="color:var(--warn,#e8c547)">${esc(S.why)}</div>`)
      + `<div>Blender on: <b>${esc(have.join(', ') || 'no PC yet')}</b>${miss.length ? ' · No Blender: ' + esc(miss.join(', ')) : ''}</div>`
      + (S.glia_on ? '' : '<div style="color:var(--warn,#e8c547)">"Hand out Glia jobs" is off (top of this page): renders wait until it is on.</div>')
      + (S.nodes_on ? '' : '<div style="color:var(--warn,#e8c547)">Neurons are switched off (Neurons page): nothing is handed out.</div>');
    const r = $e('rfRetry'); if (document.activeElement !== r) r.value = S.retry_max;
    $e('rfLog').innerHTML = (S.log || []).map(l => `<div>${esc(l.at)} ${esc(l.text)}</div>`).join('') || 'Nothing yet.';
    drawJobs();
  }

  async function load() {
    if (!addCard()) return;
    const sec = $e('jobs'); if (!sec || !sec.classList.contains('show') || busy) return;
    busy = true;
    try { const r = await fetch('/api/x/renderfarm'); if (r.ok) { S = await r.json(); if (S.ok) draw(); } } catch (e) {}
    busy = false;
  }
  const t = setInterval(() => { if (addCard()) { clearInterval(t); load(); } }, 600); setTimeout(() => clearInterval(t), 30000);
  setInterval(load, 5000);
})();
