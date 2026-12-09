// x_shape3d.js - "3D engines" tab (its own tab since Nov 24; was a card on the Asset queue page) (parts\89t_shape3d.py, Nov 18): which PCs can make textured
// models with Pixal3D / TRELLIS.2 and whether they are free, the engine new assets get, and per asset: pick its engine,
// remake its shape now, or only run the Blender build again.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const askPin = () => { const v = prompt('This workspace has a PIN. Enter it to change this:'); if (v === null) return false;
    try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} return true; };
  const send = async (b, again) => {
    const r = await fetch('/api/x/shape3d', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && /PIN/i.test(j.error || '') && !again && askPin()) return send(b, true);
    if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; };
  const NAMES = {'': 'Hunyuan (P40, painted from the pictures)', pixal3d: 'Pixal3D (textured, 5060 or MSI)', trellis2: 'TRELLIS.2 (textured, 5060 only)'};
  const opts = sel => Object.keys(NAMES).map(k => `<option value="${k || 'hunyuan'}" ${(sel || '') === k ? 'selected' : ''}>${NAMES[k]}</option>`).join('');
  // Nov 24 (the owner: "put it in its own tab"): the card lives on its own "3D engines" tab next to Asset queue
  function page() {
    let sec = $e('engines3d'); if (sec) return sec;
    const nav = document.querySelector('nav'), main = document.querySelector('main'); if (!nav || !main) return null;
    if (!nav.querySelector('button[data-page="engines3d"]')) {
      const b = document.createElement('button'); b.dataset.page = 'engines3d'; b.textContent = '3D engines';
      const q = nav.querySelector('button[data-page="queue"]'); nav.insertBefore(b, q ? q.nextSibling : null);
    }
    sec = document.createElement('section'); sec.id = 'engines3d'; sec.innerHTML = '<h2>3D engines</h2>'; main.appendChild(sec); return sec;
  }
  function card() {
    let c = $e('s3dCard'); if (c) return c;
    const sec = page(); if (!sec) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 's3dCard'; c.style.padding = '10px 14px';
    sec.appendChild(c); return c;
  }
  let S = null, typed = '', pickEngine = 'pixal3d';
  let showAllJobs = false;
  function draw() {
    const c = card(); if (!c || !S) return;
    const ae = document.activeElement;
    if (ae && c.contains(ae) && /^(INPUT|SELECT)$/.test(ae.tagName) && ae.type !== 'checkbox') return;   // not while typing a name or picking
    const st = S.settings || {};
    const pcs = (S.pcs || []).filter(p => (p.engines || []).length).map(p => {
      const what = !p.online ? '<span class="dim">offline</span>' : p.free ? '<span class="good">free</span>' : `<span class="warnc">${esc(p.why_not || 'busy')}</span>`;
      return `<li><b>${esc(p.pc)}</b>: ${what} <span class="small dim">(${(p.engines || []).filter(e => e !== 'pixal3d-mv').map(e => e === 'pixal3d' ? 'Pixal3D' : 'TRELLIS.2').join(', ')})</span></li>`;
    }).join('');
    // Nov 24 (the owner: "way too long"): unfinished ones first, then newest first; only the first 10, the rest behind an arrow
    const when = j => (String(j.made || '').match(/(\d{4}-\d\d-\d\d \d\d:\d\d)/) || ['', ''])[1];
    const allJobs = (S.jobs || []).slice().sort((x, y) => (x.built === y.built ? 0 : x.built ? 1 : -1) || when(y).localeCompare(when(x)));
    const jobs = allJobs.slice(0, showAllJobs ? allJobs.length : 10).map(j => `<li><b>${esc(j.name)}</b>: ${esc(j.engine)} - ${j.built ? '<span class="good">built</span>' : j.shape ? 'model made, building' : 'waiting for a free PC'}${j.made ? ' <span class="small dim">(' + esc(j.made) + ')</span>' : ''}</li>`).join('');
    const tries = (S.tries || []).filter(t => t.name).slice(-4).reverse().map(t => `${esc(t.tag)}: ${esc(t.state)}${t.minutes ? ' in ' + t.minutes + ' min' : ''}`).join('<br>');
    const R = S.ready || {};
    const banner = R.ready ? `<div class="card" style="margin:6px 0;padding:8px 10px;border:1px solid var(--good,#3c6)"><b class="good">Time to switch:</b> engine-made assets score ${R.engine_avg} on average (${R.engine_keep} of ${R.engine_n} kept) against Hunyuan's ${R.hunyuan_avg}. <button class="small" id="s3dGo">Make Pixal3D the default for new assets</button></div>`
      : (R.engine_n != null ? `<div class="small dim" style="margin-top:4px">Ready to be the default? Engine assets ${R.engine_n} reviewed${R.engine_avg != null ? ', average ' + R.engine_avg : ''}, Hunyuan average ${R.hunyuan_avg ?? '-'} (${R.hunyuan_n} assets). Still needs ${esc(R.need || '')}.</div>` : '');
    c.innerHTML = `<b>3D engines</b> <span class="small dim">(Pixal3D / TRELLIS.2 make the model with its own texture on every side; the concept picture is then painted onto the front, and the back picture onto the back when the model was made from it. Only used on free PCs, never while they draw; no free PC for ${st.wait_min || 20} min = Hunyuan as before)</span>
      <div class="acts" style="margin:6px 0 0;flex-wrap:wrap;gap:6px">New assets get <select id="s3dDef" style="width:auto">${opts(st.default)}</select>
        <label class="chk" style="margin:0"><input type="checkbox" id="s3dMv" ${st.multiview ? 'checked' : ''}> Pixal3D also uses the back picture</label></div>
      <div class="acts" style="margin:6px 0 0;flex-wrap:wrap;gap:6px">Asset <input id="s3dName" list="s3dList" placeholder="asset name" style="width:190px" value="${esc(typed)}">
        <datalist id="s3dList">${(S.assets || []).map(n => `<option value="${esc(n)}">`).join('')}</datalist>
        <select id="s3dEng" style="width:auto">${opts(pickEngine === 'hunyuan' ? '' : pickEngine)}</select>
        <button class="small" id="s3dSet" title="Only marks it: the engine is used the next time its shape is made">Use for its next shape</button>
        <button class="small" id="s3dRedo" title="Moves its shape and build to its old folder; the queue makes a new one">Remake the shape now</button>
        <button class="small" id="s3dRebuild" title="Keeps the model, runs the Blender build again with the current tools">Rebuild only</button></div>
      <ul class="small" style="margin:6px 0 0;padding-left:18px">${pcs || '<li class="dim">No PC has the 3D engines installed.</li>'}</ul>
      ${jobs ? '<div class="small" style="margin-top:4px"><b>Assets on an engine</b> <span class="dim">(' + allJobs.length + ', newest first)</span><ul style="margin:2px 0 0;padding-left:18px">' + jobs + '</ul>' + (allJobs.length > 10 ? `<button class="small" id="s3dMore" style="margin-top:2px">${showAllJobs ? '&#9662; show only the last 10' : '&#9656; show all ' + allJobs.length}</button>` : '') + '</div>' : ''}
      ${banner}${tries ? '<div class="small dim" style="margin-top:4px">Tests: ' + tries + '</div>' : ''}${S.error ? '<div class="small err">' + esc(S.error) + '</div>' : ''}`;
    if ($e('s3dMore')) $e('s3dMore').onclick = () => { showAllJobs = !showAllJobs; draw(); };
    if ($e('s3dGo')) $e('s3dGo').onclick = () => send({action: 'default', engine: 'pixal3d'}).then(j => { S = Object.assign(S, j); draw(); say('New assets now get Pixal3D.'); }).catch(e => say(e.message, true));
    const name = () => { typed = $e('s3dName').value.trim(); if (!typed) { say('Type or pick an asset name first.', true); return ''; } return typed; };
    $e('s3dName').oninput = () => { typed = $e('s3dName').value; };
    $e('s3dEng').onchange = () => { pickEngine = $e('s3dEng').value; };
    $e('s3dDef').onchange = () => send({action: 'default', engine: $e('s3dDef').value}).then(j => { S = Object.assign(S, j); draw(); say('New assets now get ' + NAMES[(j.settings || {}).default || ''].split(' (')[0] + '.'); }).catch(e => say(e.message, true));
    $e('s3dMv').onchange = () => send({action: 'default', multiview: $e('s3dMv').checked, mv_views: ['front', 'back']}).then(j => { S = Object.assign(S, j); draw(); say('Back picture ' + ((j.settings || {}).multiview ? 'used' : 'not used') + ' by Pixal3D.'); }).catch(e => say(e.message, true));
    $e('s3dSet').onclick = () => { const n = name(); if (!n) return;
      send({action: 'set', name: n, engine: $e('s3dEng').value}).then(j => { S = Object.assign(S, j); draw(); say(n + ': its next shape comes from ' + $e('s3dEng').selectedOptions[0].text.split(' (')[0] + '.'); }).catch(e => say(e.message, true)); };
    $e('s3dRedo').onclick = () => { const n = name(); if (!n) return; const eng = $e('s3dEng').value;
      if (!confirm('Remake ' + n + ' with ' + $e('s3dEng').selectedOptions[0].text.split(' (')[0] + '? Its current model and build go to its old folder (nothing is deleted).')) return;
      send({action: 'redo', name: n, engine: eng}).then(j => { S = Object.assign(S, j); draw(); say(n + ' will be remade on the queue\'s next pass.'); }).catch(e => say(e.message, true)); };
    $e('s3dRebuild').onclick = () => { const n = name(); if (!n) return;
      send({action: 'rebuild', name: n}).then(j => { S = Object.assign(S, j); draw(); say((j.result && j.result.message) || (n + ' will be rebuilt.')); }).catch(e => say(e.message, true)); };
  }
  let n = 0;
  async function poll() {
    if (document.hidden) return;
    if (S && !document.querySelector('nav button[data-page="engines3d"][aria-current="page"]')) return;   // only while its tab is open (the first poll fills it)
    try { const r = await fetch('/api/x/shape3d' + (n++ % 6 === 0 || !S || !S.assets ? '?assets=1' : '')); if (r.ok) { const j = await r.json(); if (S && !j.assets) j.assets = S.assets; S = j; draw(); } } catch (e) {}
  }
  page(); poll(); setInterval(poll, 10000);
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="engines3d"]')) setTimeout(poll, 50); });
})();
