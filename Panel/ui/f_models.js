// f_models.js - Block F cards on the Models page (parts\89f_models.py, 89c_checker.py, 89d_mcp.py): Local only (the lock),
// which model fits which PC (the fitter, with a download box), the answer checker, and the connectors (MCP).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const get = async p => { const r = await fetch(p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const go = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) say(r.message); } catch (e) { say(e.message || String(e), true); } finally { if (btn) btn.disabled = false; } };
  const COL = {fits: 'var(--ok)', tight: 'var(--heat)', slow: 'var(--load)', no: 'var(--bad)'};

  function cards() {
    const sec = $e('models'); if (!sec || $e('fLockCard')) return;
    const h = sec.querySelector('h2');
    const wrap = document.createElement('div'); wrap.id = 'fModelsWrap';
    wrap.innerHTML = `
      <div class="card" id="fLockCard"><h3 style="margin-top:0">Local only</h3>
        <label class="chk" style="margin:0"><input type="checkbox" id="fLockOn"> Local only: nothing leaves the cluster</label>
        <p class="note" style="margin:6px 0 0">When on, online models, Gemini, the adviser, web search, model downloads and outside connectors all refuse with one line, and chat uses Minerva.
          It does not stop the asset queue's own Claude reviews (those have their own switch).</p></div>
      <div class="card" id="fCheckCard"><h3 style="margin-top:0">Answer checker</h3>
        <div class="pair" style="grid-template-columns:minmax(200px,320px) 1fr;align-items:end"><div><label for="fChecker" style="margin-top:0">Who checks answers</label><select id="fChecker"></select></div><p class="note" id="fCheckNow" style="margin:0 0 8px"></p></div>
        <div class="acts"><button class="btn" id="fCheckSave">Save</button><button class="btn" id="fCheckTest" title="Asks 2 + 2 and checks the answer">Test it</button><span class="small" id="fCheckOut"></span></div>
        <p class="note" style="margin:6px 0 0">Used by "Check answers" on the Chat page, project chats that have it on, and agents with <code>check: yes</code>. About 3x slower than a plain answer.</p></div>
      <div class="card" id="fFitCard"><h3 style="margin-top:0">What fits where</h3>
        <p class="note" style="margin:0 0 6px">Every chat model file the inventory found, against each PC's cards and memory. Fits = on one card with ~1.5 GB for the context; tight = only just, or split over all cards; slow = runs on the CPU from RAM.</p>
        <div id="fFit" style="overflow:auto"><p class="small dim">Loading…</p></div>
        <label for="fDlUrl">Get a model (Hugging Face link to one .gguf file; it goes to this PC's models folder)</label>
        <div class="acts" style="margin:0"><input type="text" id="fDlUrl" placeholder="https://huggingface.co/<maker>/<repo>/resolve/main/<file>.gguf" style="flex:1"><button class="btn" id="fDlGo">Download</button></div>
        <div id="fDls" class="small dim"></div></div>
      <div class="card" id="fConCard"><h3 style="margin-top:0">Connectors (MCP)</h3>
        <p class="note" style="margin:0 0 6px">Outside tools the chat and agents can use. The built-in one shows the project folders. Read-only tools reach the chat; tools that change things are for agents only, behind Allow.
          Most other connectors need Node.js (npx) or uv (uvx) installed first: Local-Brain does not install those for you.</p>
        <div id="fCons"></div>
        <details style="margin-top:6px"><summary class="small dim">Add a connector</summary>
          <div class="acts" style="margin:6px 0 0;gap:6px;flex-wrap:wrap"><input type="text" id="fConId" placeholder="id (e.g. github)" style="max-width:140px"><input type="text" id="fConName" placeholder="name" style="max-width:180px">
            <input type="text" id="fConCmd" placeholder="command (npx, uvx or a full path)" style="max-width:240px"><input type="text" id="fConArgs" placeholder="arguments, space separated" style="flex:1"><button class="btn" id="fConAdd">Add</button></div></details></div>`;
    sec.insertBefore(wrap, h ? h.nextSibling : sec.firstChild);
    $e('fLockOn').onchange = go(async () => { const r = await post('/api/f/models', {action: 'lock', on: $e('fLockOn').checked}); if (window.LBF && LBF.lockBadge) LBF.lockBadge(); return r; });
    $e('fCheckSave').onclick = go(async () => { const r = await post('/api/f/checker', {action: 'set', checker: $e('fChecker').value}); loadChecker(); return r; }, $e('fCheckSave'));
    $e('fCheckTest').onclick = go(async () => { $e('fCheckOut').textContent = 'Checking… (a few model calls)'; const r = await post('/api/f/checker', {action: 'test'});
      $e('fCheckOut').textContent = 'Answer: "' + r.text.slice(0, 80) + '" · ' + r.summary; return {}; }, $e('fCheckTest'));
    $e('fDlGo').onclick = go(async () => { const r = await post('/api/f/models', {action: 'download', url: $e('fDlUrl').value}); $e('fDlUrl').value = ''; load(); return r; }, $e('fDlGo'));
    $e('fConAdd').onclick = go(async () => { const r = await post('/api/f/connectors', {action: 'add', id: $e('fConId').value, name: $e('fConName').value, command: $e('fConCmd').value, args: $e('fConArgs').value}); loadCons(); return r; }, $e('fConAdd'));
    load();
  }
  async function load() { loadLock(); loadChecker(); loadFit(); loadCons(); }
  async function loadLock() {
    try { const r = await get('/api/f/models'); $e('fLockOn').checked = !!r.lock;
      $e('fDls').innerHTML = (r.downloads || []).map(d => `${esc(d.file)}: ${d.running ? 'downloading' : d.failed ? 'failed (see the .log next to it)' : d.done ? 'done' : 'waiting'}`).join('<br>'); } catch (e) {}
  }
  async function loadChecker() {
    let r; try { r = await get('/api/f/checker'); } catch (e) { return; }
    const v = r.setting || 'auto';
    $e('fChecker').innerHTML = [['auto', 'Auto: a different PC when one is free'], ['local', 'The hub\'s own model (checks itself: weaker)'], ['gemini', 'Gemini free tier (online)']]
      .concat((r.nodes || []).map(n => ['node:' + n.id, 'Always ' + n.name])).map(([k, l]) => `<option value="${esc(k)}" ${k === v ? 'selected' : ''}>${esc(l)}</option>`).join('');
    if (v.startsWith('node:') && ![...$e('fChecker').options].some(o => o.value === v)) $e('fChecker').insertAdjacentHTML('beforeend', `<option value="${esc(v)}" selected>${esc(v)} (offline now)</option>`);
    $e('fCheckNow').textContent = 'Right now: ' + r.now.label + '.';
  }
  async function loadFit() {
    let r; try { r = await get('/api/f/models?fit=1'); } catch (e) { $e('fFit').innerHTML = `<p class="small" style="color:var(--bad)">${esc(e.message)}</p>`; return; }
    if (!r.models.length) { $e('fFit').innerHTML = '<p class="small dim">No model files in the inventory yet. Press "Look again" in the inventory on this page.</p>'; return; }
    const pcs = r.pcs;
    $e('fFit').innerHTML = `<table style="border-collapse:collapse;font-size:13px;width:100%"><tr><th style="text-align:left;padding:4px">Model</th><th style="padding:4px">GB</th>${pcs.map(p => `<th style="padding:4px;text-align:left" title="${esc(p.cards.length ? p.cards.map(c => c + ' GB').join(' + ') + ' cards' : 'no card')} · ${esc(p.ram || '?')} GB RAM · ${esc(p.disk_free)} GB free disk">${esc(p.pc)}${p.online ? '' : ' (offline)'}<br><span class="dim" style="font-weight:400">${p.cards.length ? p.cards.map(c => Math.round(c)).join('+') + ' GB' : 'CPU only'}${p.ram ? ' · ' + Math.round(p.ram) + ' GB RAM' : ''}</span></th>`).join('')}</tr>
      ${r.models.map(m => `<tr style="border-top:1px solid var(--line)"><td style="padding:4px">${esc(m.name)}<br><span class="small dim">on ${esc(m.on.join(', '))}</span></td><td style="padding:4px;text-align:right">${m.gb}</td>
        ${pcs.map(p => { const f = m.fit[p.pc] || {}; return `<td style="padding:4px;color:${COL[f.verdict] || ''}" title="${esc(f.why)}">${esc(f.verdict)}</td>`; }).join('')}</tr>`).join('')}</table>
      <p class="small dim" style="margin:6px 0 0">Inventory from ${esc(r.inventory_at || 'never')}. Hover a cell for the reason.</p>`;
  }
  async function loadCons() {
    let r; try { r = await get('/api/f/connectors'); } catch (e) { return; }
    $e('fCons').innerHTML = (r.connectors || []).map(c => `<div style="border-top:1px solid var(--line);padding:6px 0">
        <div style="display:flex;gap:8px;align-items:center"><label class="chk" style="margin:0;flex:1"><input type="checkbox" data-con="${esc(c.id)}" ${c.on ? 'checked' : ''}> <b>${esc(c.name)}</b> <span class="small dim">${esc(c.id)}${c.local ? ' · local' : ''}</span></label>
          <span class="small" style="color:${c.running ? 'var(--ok)' : c.error ? 'var(--bad)' : 'var(--dim)'}">${c.running ? 'running · ' + c.tools.length + ' tools' : c.error ? 'error' : c.on ? 'not started yet (Restart starts it)' : 'off'}</span>
          <button class="btn sm" data-cr="${esc(c.id)}">Restart</button>${c.id === 'files' ? '' : `<button class="btn sm quiet" data-cx="${esc(c.id)}">Remove</button>`}</div>
        ${c.error ? `<p class="small" style="color:var(--bad);margin:2px 0">${esc(c.error)}</p>` : ''}
        ${c.tools.length ? `<p class="small dim" style="margin:2px 0">${c.tools.map(t => esc(t.name) + (t.ro ? '' : ' (changes: agents only)')).join(', ')}</p>` : ''}</div>`).join('') + (r.lock ? '<p class="small" style="color:var(--heat)">Local only is on: outside connectors stay off.</p>' : '');
    $e('fCons').querySelectorAll('[data-con]').forEach(x => x.onchange = go(async () => { const r2 = await post('/api/f/connectors', {action: 'on', id: x.dataset.con, on: x.checked}); loadCons(); return r2; }));
    $e('fCons').querySelectorAll('[data-cr]').forEach(x => x.onclick = go(async () => { const r2 = await post('/api/f/connectors', {action: 'restart', id: x.dataset.cr}); loadCons(); return r2; }, x));
    $e('fCons').querySelectorAll('[data-cx]').forEach(x => x.onclick = go(async () => { if (!confirm('Remove this connector?')) return {}; const r2 = await post('/api/f/connectors', {action: 'remove', id: x.dataset.cx}); loadCons(); return r2; }, x));
  }
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav button[data-page="models"]'); if (b) setTimeout(() => { cards(); load(); }, 80); });
  function start() { cards(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
