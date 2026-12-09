// g_browser.js - the Browser tab (parts\89j_browser.py) and the pop-up that asks before the AI opens the browser (Visible /
// Hidden / Not now) or clicks / types on a page (Allow / Deny). The pop-up shows on every page of Local-Brain.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const get = async p => { const r = await fetch(p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async b => { const r = await fetch('/api/g/browser', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const go = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) say(r.message); } catch (e) { say(e.message || String(e), true); } finally { if (btn) btn.disabled = false; poll(); } };
  let S = {}, seq = 0, live = false, shown = new Set();

  function addPage() {
    if ($e('browser')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'browser'; b.textContent = 'Browser';
    const after = nav.querySelector('button[data-page="chat"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'browser';
    s.innerHTML = `<h2>Browser</h2>
      <div class="card"><div class="acts" style="margin:0;gap:6px;align-items:center;flex-wrap:wrap">
        <span id="brBadge" class="small" style="padding:2px 8px;border-radius:10px;border:1px solid var(--line)">closed</span>
        <button class="btn sm" id="brBack" title="Back">&#8592;</button><button class="btn sm" id="brReload" title="Reload">&#8635;</button>
        <input type="text" id="brUrl" placeholder="Type an address and press Enter" style="flex:1;min-width:240px">
        <button class="btn sm go" id="brGo">Go</button>
        <button class="btn sm" id="brVis">Open visible</button><button class="btn sm" id="brHid">Open hidden</button>
        <button class="btn sm" id="brTake">Take over</button><button class="btn sm quiet" id="brStop">Close</button></div>
        <p class="note" id="brTitle" style="margin:6px 0 0"></p></div>
      <div class="card" style="padding:6px;position:relative"><img id="brImg" alt="" tabindex="0" style="width:100%;max-height:72vh;object-fit:contain;background:#0f161e;border-radius:6px;display:block;outline:none">
        <div id="brOver" class="small dim" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none">The browser is closed. The AI asks before it opens it; you can open it yourself above.</div></div>
      <div class="card"><h3 style="margin-top:0">Settings and safety</h3>
        <p class="note" style="margin:0 0 6px">Edge on this PC with its own profile, separate from your normal Edge. Reading pages is free; every click and every typing waits for your Allow.
          It never types passwords or card numbers, never uploads or downloads files, never opens addresses on your home network. Local only blocks it.</p>
        <div class="acts" style="margin:0;gap:10px;align-items:center;flex-wrap:wrap"><label style="margin:0;display:flex;gap:6px;align-items:center">When the AI wants the browser
          <select id="brSet" style="width:auto;padding:4px 8px"><option value="ask">ask me (visible or hidden)</option><option value="visible">open it visible</option><option value="hidden">open it hidden</option></select></label>
          <button class="btn sm" id="brSites">Signed-in sites</button><button class="btn sm" id="brSignout">Sign out everywhere</button><button class="btn sm quiet" id="brWipe">Wipe the profile…</button></div>
        <p class="small dim" id="brInfo" style="margin:6px 0 0"></p><div id="brSiteList" class="small"></div>
        <details style="margin-top:6px"><summary class="small dim">What it did (last 30)</summary><pre id="brLog" style="font-size:12px;max-height:240px;overflow:auto;margin:6px 0 0"></pre></details></div>`;
    document.querySelector('main').appendChild(s);
    $e('brGo').onclick = go(() => post({action: 'go', url: $e('brUrl').value, mode: S.mode || 'hidden'}), $e('brGo'));
    $e('brUrl').onkeydown = e => { if (e.key === 'Enter') $e('brGo').click(); };
    $e('brBack').onclick = go(() => post({action: 'back'}));
    $e('brReload').onclick = go(() => post({action: 'reload'}));
    $e('brVis').onclick = go(() => post({action: 'start', mode: 'visible'}), $e('brVis'));
    $e('brHid').onclick = go(() => post({action: 'start', mode: 'hidden'}), $e('brHid'));
    $e('brStop').onclick = go(() => post({action: 'stop'}), $e('brStop'));
    $e('brTake').onclick = go(() => post({action: 'take', on: !S.owner_has}), $e('brTake'));
    $e('brSet').onchange = go(() => post({action: 'setting', mode: $e('brSet').value}));
    $e('brSignout').onclick = go(async () => { if (!confirm('Sign the browser out of every site (delete its cookies)?')) return {}; return post({action: 'signout'}); });
    $e('brWipe').onclick = go(async () => { if (!confirm('Close the browser and start a fresh profile? The old one is kept next to it until you delete it.')) return {}; return post({action: 'wipe'}); });
    $e('brSites').onclick = go(async () => { const r = await post({action: 'sites'}); $e('brSiteList').textContent = r.sites.length ? 'Sites with cookies: ' + r.sites.join(', ') : 'No cookies (or the browser is closed).'; return {}; });
    // take over: clicks, scrolls and keys on the picture go to the page
    const img = $e('brImg');
    img.addEventListener('click', e => { if (!S.owner_has) return; const r = img.getBoundingClientRect(), nw = img.naturalWidth || 1, nh = img.naturalHeight || 1;
      const sc = Math.min(r.width / nw, r.height / nh), w = nw * sc, h = nh * sc, ox = (r.width - w) / 2, oy = (r.height - h) / 2;
      const fx = (e.clientX - r.left - ox) / w, fy = (e.clientY - r.top - oy) / h; if (fx < 0 || fy < 0 || fx > 1 || fy > 1) return;
      img.focus(); post({action: 'input', type: 'click', fx, fy}).catch(x => say(x.message, true)); });
    img.addEventListener('wheel', e => { if (!S.owner_has) return; e.preventDefault(); post({action: 'input', type: 'scroll', fx: .5, fy: .5, dy: e.deltaY}).catch(() => {}); }, {passive: false});
    img.addEventListener('keydown', e => { if (!S.owner_has) return; e.preventDefault();
      if (e.key.length === 1) post({action: 'input', type: 'text', text: e.key}).catch(() => {});
      else post({action: 'input', type: 'key', key: e.key}).catch(() => {}); });
    b.addEventListener('click', () => { setTimeout(() => { live = true; frames(); }, 60); });
  }

  async function frames() {
    while (live && document.querySelector('nav button[data-page="browser"][aria-current="page"]')) {
      try {
        const r = await fetch('/api/g/browser/frame?since=' + seq);
        if (r.status === 200) { const s2 = +r.headers.get('X-Seq') || seq + 1; const bl = await r.blob(); const u = URL.createObjectURL(bl); const old = $e('brImg').src;
          $e('brImg').src = u; if (old.startsWith('blob:')) setTimeout(() => URL.revokeObjectURL(old), 1000); seq = s2; }
        else await new Promise(ok => setTimeout(ok, 1500));
      } catch (e) { await new Promise(ok => setTimeout(ok, 2000)); }
    }
    live = false;
  }

  function draw() {
    if (!$e('brBadge')) return;
    $e('brBadge').textContent = S.running ? (S.mode === 'visible' ? 'Visible (Edge window on this PC)' : 'Hidden') + (S.busy ? ' · AI working' : '') : 'closed';
    $e('brBadge').style.borderColor = S.running ? 'var(--ok)' : 'var(--line)';
    $e('brTitle').textContent = S.running ? (S.title || '') + (S.url ? '  —  ' + S.url : '') : (S.lock ? 'Local only is on, so the browser stays closed.' : '');
    if (document.activeElement !== $e('brUrl') && S.url && S.url.startsWith('http')) $e('brUrl').value = S.url;
    $e('brOver').style.display = S.running ? 'none' : 'flex';
    $e('brTake').textContent = S.owner_has ? 'Hand back' : 'Take over';
    $e('brTake').classList.toggle('go', !!S.owner_has);
    $e('brImg').style.cursor = S.owner_has ? 'crosshair' : 'default';
    $e('brImg').title = S.owner_has ? 'You have the browser: click, scroll and type here (click the picture first)' : '';
    if (document.activeElement !== $e('brSet')) $e('brSet').value = S.setting || 'ask';
    $e('brInfo').textContent = (S.exe ? 'Browser: ' + S.exe : 'Edge was not found on this PC.') + (S.version ? ' (' + S.version + ')' : '') + ' · profile: ' + (S.profile || '');
    $e('brLog').textContent = (S.log || []).join('\n') || 'Nothing yet.';
  }

  // the question pop-up (any page)
  function asks() {
    (S.asks || []).forEach(a => {
      if (shown.has(a.id)) return; shown.add(a.id);
      const d = document.createElement('dialog'); d.className = 'brAsk';
      d.style.cssText = 'max-width:440px;border:2px solid var(--heat);border-radius:10px;background:var(--panel);color:var(--text);padding:16px';
      d.innerHTML = `<h3 style="margin:0 0 6px;color:var(--heat)">Your turn: the browser</h3><p style="margin:0 0 10px">${esc(a.text)}</p>
        <p class="small dim" style="margin:0 0 10px">Asked by the ${esc(a.who)}. No answer in ${a.secs_left} s counts as ${a.kind === 'start' ? 'Not now' : 'Deny'}.</p>
        <div class="acts" style="margin:0;gap:8px">${a.kind === 'start' ? '<button class="btn go" data-a="visible">Visible</button><button class="btn go" data-a="hidden">Hidden</button><button class="btn" data-a="">Not now</button>'
          : '<button class="btn go" data-a="allow">Allow</button><button class="btn" data-a="deny">Deny</button>'}</div>`;
      document.body.appendChild(d); d.showModal();
      d.querySelectorAll('button[data-a]').forEach(b => b.onclick = async () => { try { await post({action: 'answer', id: a.id, answer: b.dataset.a}); } catch (e) { say(e.message, true); } d.close(); d.remove(); poll(); });
      setTimeout(() => { if (d.open) { d.close(); d.remove(); } }, a.secs_left * 1000 + 500);
    });
    document.querySelectorAll('dialog.brAsk').forEach(d => { if (!d.open) d.remove(); });
  }

  async function poll() {
    try { S = await get('/api/g/browser'); } catch (e) { return; }
    draw(); asks();
    if (S.running && !live && document.querySelector('nav button[data-page="browser"][aria-current="page"]')) { live = true; frames(); }
  }
  function start() { addPage(); poll(); setInterval(poll, 2000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
