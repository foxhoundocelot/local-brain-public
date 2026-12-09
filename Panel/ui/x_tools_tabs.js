// x_tools_tabs.js - Nov 22: the ComfyUI tab (the Dell's own ComfyUI through Local-Brain at /comfy/) and the LM Studio tab
// (every PC's LM Studio: models, loaded or not, load / unload, a short test chat). parts\90e_comfy_lmstudio.py
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const jget = async p => { const r = await fetch(p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const jpost = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const isOn = id => !!document.querySelector('nav button[data-page="' + id + '"][aria-current="page"]');
  const gb = mb => (mb == null ? '?' : (mb / 1024).toFixed(1));

  function navButton(id, label, afterId) {
    const nav = document.querySelector('nav'); if (!nav || nav.querySelector('button[data-page="' + id + '"]')) return null;
    const b = document.createElement('button'); b.dataset.page = id; b.textContent = label;
    const after = nav.querySelector('button[data-page="' + afterId + '"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    return b;
  }

  // ---------------------------------------------------------------- ComfyUI
  function addComfy() {
    if ($e('comfyui')) return;
    const b = navButton('comfyui', 'ComfyUI', 'chat'); if (!b) return;
    const s = document.createElement('section'); s.id = 'comfyui';
    s.innerHTML = `<h2>ComfyUI</h2>
      <div class="card"><div class="acts" style="margin:0;gap:8px;align-items:center;flex-wrap:wrap">
        <span id="cfBadge" class="small" style="padding:2px 8px;border-radius:10px;border:1px solid var(--line)">...</span>
        <span class="small dim" id="cfNote"></span>
        <span style="flex:1"></span>
        <button class="btn sm" id="cfReload" title="Reload ComfyUI">&#8635; Reload</button>
        <a class="btn sm" href="/comfy/" target="_blank" rel="noopener">Open in its own window</a></div>
        <p class="note" style="margin:6px 0 0">The Dell's own ComfyUI, through Local-Brain (works from a signed-in PC too). Owner only.
          It shares the Dell's cards with the asset queue: while the queue is drawing or cutting out, your job waits in the same line.</p></div>
      <div class="card" style="padding:0;overflow:hidden"><iframe id="cfFrame" title="ComfyUI" style="width:100%;height:calc(100vh - 230px);min-height:480px;border:0;display:block;background:#202020"></iframe></div>`;
    document.querySelector('main').appendChild(s);
    const load = () => { const f = $e('cfFrame'); if (!f.src) f.src = '/comfy/'; };
    b.addEventListener('click', () => setTimeout(load, 30));
    $e('cfReload').onclick = () => { const f = $e('cfFrame'); f.src = 'about:blank'; setTimeout(() => { f.src = '/comfy/'; }, 50); };
  }
  async function pollComfy() {
    if (!isOn('comfyui')) return;
    try {
      const st = await jget('/api/state'); const q = (st.comfy || {}).queue || {};
      const svc = (st.services || []).find(x => /comfy/i.test(x.name || x.id || '')) || {};
      const up = q.running !== undefined;
      $e('cfBadge').textContent = up ? (q.running ? 'working' : (q.pending ? 'jobs waiting' : 'ready')) : 'not running';
      $e('cfNote').textContent = up ? `${q.running || 0} running, ${q.pending || 0} waiting` + (st.queue && st.queue.paused ? ' - asset queue paused' : '') : (svc.note || 'start it on the Services page');
    } catch (e) { $e('cfBadge').textContent = 'no answer'; }
  }

  // ---------------------------------------------------------------- LM Studio
  let L = {pcs: []}, chatPc = '', chatModel = '';
  function addLms() {
    if ($e('lmstudio')) return;
    const b = navButton('lmstudio', 'LM Studio', 'comfyui'); if (!b) return;
    const s = document.createElement('section'); s.id = 'lmstudio';
    s.innerHTML = `<h2>LM Studio</h2>
      <p class="note">LM Studio on every PC that has it. Loading a model takes memory on that PC's cards, so it is refused while the PC is
        drawing or holds queue work. The test chat only talks to a model that is already loaded.</p>
      <div id="lmList"><div class="card small dim">Looking at the PCs...</div></div>
      <div class="card"><h3 style="margin-top:0">Test chat</h3>
        <div class="acts" style="margin:0 0 6px;gap:6px;align-items:center;flex-wrap:wrap"><span class="small" id="lmTarget">Pick a loaded model above (Chat).</span></div>
        <textarea id="lmText" rows="3" style="width:100%" placeholder="Ask the loaded model something"></textarea>
        <div class="acts" style="gap:6px;margin-top:6px"><button class="btn sm go" id="lmSend">Send</button><span class="small dim" id="lmStat"></span></div>
        <pre id="lmOut" class="small" style="white-space:pre-wrap;margin:8px 0 0;max-height:40vh;overflow:auto"></pre></div>`;
    document.querySelector('main').appendChild(s);
    b.addEventListener('click', () => setTimeout(pollLms, 30));
    $e('lmSend').onclick = async () => {
      if (!chatPc) return say('Pick a loaded model first (its Chat button).', true);
      const t = $e('lmText').value.trim(); if (!t) return;
      $e('lmSend').disabled = true; $e('lmStat').textContent = 'thinking...'; $e('lmOut').textContent = '';
      try { const r = await jpost('/api/x/lms', {action: 'chat', pc: chatPc, model: chatModel, text: t});
        $e('lmOut').textContent = r.answer || '(no answer)'; $e('lmStat').textContent = `${r.seconds} s` + (r.tps ? `, ${r.tps} tokens/s` : '');
      } catch (e) { $e('lmStat').textContent = ''; say(e.message, true); } finally { $e('lmSend').disabled = false; }
    };
    $e('lmList').addEventListener('click', async e => {
      const btn = e.target.closest('button[data-act]'); if (!btn) return;
      const {act, pc, model} = btn.dataset;
      if (act === 'chat') { chatPc = pc; chatModel = model; $e('lmTarget').textContent = `Talking to ${model} on ${pc}`; $e('lmText').focus(); return; }
      if (act === 'unload' && !confirm(`Unload ${model} on ${pc}?`)) return;
      if (act === 'load' && !confirm(`Load ${model} on ${pc}? It takes memory on that PC's cards until you unload it.`)) return;
      btn.disabled = true; btn.textContent = act === 'load' ? 'loading...' : 'unloading...';
      try { const r = await jpost('/api/x/lms', {action: act, pc, model}); say(r.message || 'done'); } catch (err) { say(err.message, true); }
      pollLms();
    });
  }
  function drawLms() {
    const el = $e('lmList'); if (!el) return;
    if (!L.pcs.length) { el.innerHTML = '<div class="card small dim">No PC with LM Studio is online.</div>'; return; }
    el.innerHTML = L.pcs.map(p => {
      const cards = (p.gpus || []).map(g => `${esc((g.name || '').replace('GeForce ', ''))} ${gb(g.mem)}/${gb(g.mem_total)} GB`).join(' &middot; ');
      const head = `<div class="acts" style="margin:0;gap:8px;align-items:center;flex-wrap:wrap"><b>${esc(p.pc)}</b>
          <span class="small dim">${esc(p.ip)}:${p.port}</span><span class="small dim">${cards}</span>
          ${p.tagteam === 'tagteam' ? '<span class="small" style="color:var(--warn,#f90)">tag team: the big chat model holds its cards</span>' : ''}
          ${p.busy ? `<span class="small" style="color:var(--warn,#f90)">busy: ${esc(p.busy)}</span>` : ''}</div>`;
      if (p.error) return `<div class="card">${head}<p class="small dim" style="margin:6px 0 0">${esc(p.error)}</p></div>`;
      const rows = (p.models || []).map(m => {
        const on = m.state === 'loaded';
        const btns = on ? `<button class="btn sm go" data-act="chat" data-pc="${esc(p.pc)}" data-model="${esc(m.id)}">Chat</button>
                           <button class="btn sm quiet" data-act="unload" data-pc="${esc(p.pc)}" data-model="${esc(m.id)}">Unload</button>`
                        : (m.type === 'embeddings' ? '' : `<button class="btn sm" data-act="load" data-pc="${esc(p.pc)}" data-model="${esc(m.id)}" ${p.busy ? 'disabled title="the PC is busy"' : ''}>Load</button>`);
        return `<tr><td>${on ? '&#9679;' : '&#9675;'}</td><td>${esc(m.id)}</td><td class="small dim">${esc(m.type || '')}</td>
                <td class="small dim">${esc(m.quant || '')}</td><td class="small dim">${m.ctx ? (m.ctx / 1024).toFixed(0) + 'k ctx' : ''}</td>
                <td class="small">${on ? 'loaded' : ''}</td><td style="text-align:right;white-space:nowrap">${btns}</td></tr>`;
      }).join('');
      return `<div class="card">${head}<table style="width:100%;margin-top:6px;border-collapse:collapse">${rows}</table></div>`;
    }).join('');
  }
  async function pollLms() {
    if (!isOn('lmstudio')) return;
    try { L = await jget('/api/x/lms'); drawLms(); } catch (e) { const el = $e('lmList'); if (el) el.innerHTML = `<div class="card small">${esc(e.message)}</div>`; }
  }

  function start() { addComfy(); addLms(); setInterval(pollComfy, 3000); setInterval(pollLms, 8000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
