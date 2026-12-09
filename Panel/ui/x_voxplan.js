// x_voxplan.js - "Voxel plans" tab (plugins\voxel-studio\parts\89zu_voxplan_page.py, Dec 4 2026, branch voxplan-make): type what to make, pick the
// writer and the build PC, Make. Below: the recent requests (status, rounds, time, the writer's note) and their sheets.
// Dec 5: ids start with "vxp" - the first ones (vpList, vpGo) were already the Models page's views-pack card, so the tab
// wrote its list into a hidden page and the views pack lost its Download button (t_voxplan_page checks for clashes).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: (window.LB_OWNER_ID || 'owner'), pin: ''});
  const askPin = () => { const v = prompt('This workspace has a PIN. Enter it to change this:'); if (v === null) return false;
    try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} return true; };
  const send = async (b, again) => {
    const r = await fetch('/api/x/voxplan', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && /PIN/i.test(j.error || '') && !again && askPin()) return send(b, true);
    if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; };
  const WNAME = {opus: 'Opus', local: 'Minerva'};
  function page() {
    let sec = $e('voxplan'); if (sec) return sec;
    const nav = document.querySelector('nav'), main = document.querySelector('main'); if (!nav || !main) return null;
    if (!nav.querySelector('button[data-page="voxplan"]')) {
      const b = document.createElement('button'); b.dataset.page = 'voxplan'; b.textContent = 'Voxel plans';
      const q = nav.querySelector('button[data-page="engines3d"]') || nav.querySelector('button[data-page="queue"]');
      nav.insertBefore(b, q ? q.nextSibling : null);
    }
    sec = document.createElement('section'); sec.id = 'voxplan'; sec.innerHTML = '<h2>Voxel plans</h2>'; main.appendChild(sec); return sec;
  }
  function card(id) {
    let c = $e(id); if (c) return c;
    const sec = page(); if (!sec) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = id; c.style.padding = '10px 14px'; c.style.marginBottom = '10px';
    sec.appendChild(c); return c;
  }
  let S = null, typed = '', writer = 'opus', on = '', open = '';
  function form() {
    const c = card('vxpMake'); if (!c || !S) return;
    const ae = document.activeElement;
    if (ae && c.contains(ae) && /^(INPUT|SELECT)$/.test(ae.tagName)) return;
    const busy = S.running || S.busy;
    const wopts = (S.writers || ['opus', 'local']).map(w => `<option value="${esc(w)}" ${w === writer ? 'selected' : ''} ${w === 'opus' && !S.opus_ready ? 'disabled' : ''}>${esc(WNAME[w] || w)}${w === 'opus' && !S.opus_ready ? ' (needs Hybrid)' : ''}</option>`).join('');
    const popts = ['<option value="">' + esc(S.build_on || 'first build PC') + ' (default)</option>'].concat((S.build_pcs || []).filter(p => p !== S.build_on).map(p => `<option value="${esc(p)}" ${p === on ? 'selected' : ''}>${esc(p)}</option>`)).join('');
    c.innerHTML = `<div class="acts" style="margin:0;flex-wrap:wrap;gap:6px">
        <input id="vxpReq" placeholder="a black 1930s hearse" maxlength="600" style="flex:1;min-width:260px" value="${esc(typed)}">
        <select id="vxpWriter" style="width:auto">${wopts}</select>
        <select id="vxpOn" style="width:auto" title="Set plans always build on the Z440">${popts}</select>
        <button id="vxpGo" ${busy ? 'disabled style="opacity:.45;cursor:default"' : ''}>Make</button></div>
      ${busy ? '<div class="small" style="margin-top:6px">Working: ' + esc(S.running || S.busy) + '</div>' : ''}
      ${S.error ? '<div class="small err" style="margin-top:6px">' + esc(S.error) + '</div>' : ''}`;
    $e('vxpReq').oninput = () => { typed = $e('vxpReq').value; };
    $e('vxpReq').onkeydown = e => { if (e.key === 'Enter') $e('vxpGo').click(); };
    $e('vxpWriter').onchange = () => { writer = $e('vxpWriter').value; };
    $e('vxpOn').onchange = () => { on = $e('vxpOn').value; };
    $e('vxpGo').onclick = () => {
      const req = $e('vxpReq').value.trim(); if (req.length < 4) { say('Say what to make.', true); return; }
      send({request: req, writer: $e('vxpWriter').value, on: $e('vxpOn').value || null})
        .then(j => { say(j.message); typed = ''; poll(); }).catch(e => say(e.message, true)); };
  }
  function list() {
    const c = card('vxpList'); if (!c || !S) return;
    const items = S.recent || [];
    const st = it => it.built === 'PASS' ? '<span class="good">PASS</span>' : it.built ? `<span class="err">${esc(it.built)}</span>` : (it.check ? 'checked' : '<span class="err">no plan</span>');
    c.innerHTML = items.length ? `<table class="small" style="width:100%;border-collapse:collapse">
        <tr class="dim"><th align="left">Request</th><th align="left">Writer</th><th align="left">Result</th><th align="right">Rounds</th><th align="right">Time</th><th align="left">Note</th></tr>
        ${items.map(it => `<tr data-id="${esc(it.id)}" style="cursor:${it.has_sheet ? 'pointer' : 'default'};border-top:1px solid var(--line,#333)">
          <td>${esc(it.request)}</td><td>${esc(WNAME[it.writer] || it.writer)}</td><td>${st(it)}</td>
          <td align="right">${it.rounds ?? ''}</td><td align="right">${it.seconds != null ? Math.round(it.seconds) + ' s' : ''}</td>
          <td class="dim">${esc(it.note || '')}</td></tr>
          ${open === it.id && it.has_sheet ? `<tr><td colspan="6"><img src="/api/x/voxplan/sheet?id=${encodeURIComponent(it.id)}" alt="sheet" style="display:block;width:100%;max-width:1100px;max-height:none;height:auto;margin:6px 0"></td></tr>` : ''}`).join('')}
      </table>` : '<div class="small dim">No voxel plans yet.</div>';
    c.querySelectorAll('tr[data-id]').forEach(tr => tr.onclick = () => { open = open === tr.dataset.id ? '' : tr.dataset.id; list(); });
  }
  async function poll() {
    if (document.hidden) return;
    if (S && !document.querySelector('nav button[data-page="voxplan"][aria-current="page"]')) return;
    try { const r = await fetch('/api/x/voxplan'); if (r.ok) { S = await r.json(); form(); list(); } } catch (e) {}
  }
  page(); poll(); setInterval(poll, 5000);
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="voxplan"]')) setTimeout(poll, 50); });
})();
