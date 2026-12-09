// portable.js - the page side of block E (parts\85_portable.py): First run, Features, Paid services, Plugins, About & credits,
// the card roles and storage cards (Services page), the reference packs (Library page), per-page hints, and the tab order that
// follows what you use. Added to the page through the extension points, so panel.html itself stays as it was.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const api = async (path, body) => { const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    let j = {}; try { j = await r.json(); } catch (e) { throw new Error('no answer (' + r.status + ')'); }
    if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const nav = () => document.querySelector('nav');
  const say = (el, m, bad) => { if (el) { el.textContent = m; el.style.color = bad ? 'var(--bad)' : ''; } };
  const card = (sec, id, html, before) => { const s = $e(sec); if (!s || $e(id)) return $e(id); const c = document.createElement('div'); c.className = 'card'; c.id = id; c.innerHTML = html;
    const b = before && [...s.children].find(x => x.matches(before)); if (b) s.insertBefore(c, b); else s.appendChild(c); return c; };
  const DEFAULT_ORDER = [];

  // ------------------------------------------------------------------ new pages (nav button + section)
  function addPage(id, title, html, after) {
    if ($e(id)) return;
    const b = document.createElement('button'); b.dataset.page = id; b.textContent = title;
    const n = nav(), now = $e('navNow'); n.insertBefore(b, now || null);
    const s = document.createElement('section'); s.id = id; s.innerHTML = html; document.querySelector('main').appendChild(s);
  }
  function openPage(p) { const b = document.querySelector(`nav button[data-page="${p}"]`); if (b) b.click(); }

  // ------------------------------------------------------------------ tab order that follows use (pinned: Make, Asset queue)
  let NAV = null;
  async function loadNav() { try { NAV = await api('/api/e/nav'); } catch (e) { return; } orderNav(); hidePages(); }
  function orderNav() {
    const n = nav(); if (!n || !NAV) return;
    const btns = [...n.querySelectorAll('button[data-page]')];
    if (!DEFAULT_ORDER.length) btns.forEach(b => DEFAULT_ORDER.push(b.dataset.page));
    if (!NAV.adaptive) return;
    const c = NAV.counts || {}, pin = NAV.pinned || [];
    const use = p => c[p] || c[p.replace(/[^a-z_]/g, '')] || 0;          // the server keeps only a-z and _ of a tab id: 'engines3d' is counted as 'enginesd'
    const rank = p => p === 'firstrun' ? -2000 : pin.includes(p) ? -1000 + pin.indexOf(p) : -use(p);
    const sorted = btns.slice().sort((a, b) => rank(a.dataset.page) - rank(b.dataset.page) || DEFAULT_ORDER.indexOf(a.dataset.page) - DEFAULT_ORDER.indexOf(b.dataset.page));
    const now = $e('navNow'); sorted.forEach(b => n.insertBefore(b, now || null));
  }
  function hidePages() { (NAV && NAV.hidden || []).forEach(p => { const b = document.querySelector(`nav button[data-page="${p}"]`); if (b && b.getAttribute('aria-current') !== 'page') b.hidden = true; }); }
  function navFoot() {
    if ($e('navFoot')) return;
    const d = document.createElement('div'); d.id = 'navFoot'; d.className = 'small dim'; d.style.cssText = 'margin-top:10px;padding:0 12px;font-size:11px';
    d.innerHTML = '<a href="#" id="navReset">Reset tab order</a> · <label><input type="checkbox" id="navAdapt"> sort by use</label>';
    nav().appendChild(d);
    $e('navReset').onclick = async e => { e.preventDefault(); await api('/api/e/nav', {action: 'reset'}).catch(() => {}); location.reload(); };
    $e('navAdapt').onchange = async () => { await api('/api/e/nav', {action: 'adaptive', on: $e('navAdapt').checked}).catch(() => {}); location.reload(); };
  }
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('nav button[data-page]'); if (!b) return;
    const p = b.dataset.page; api('/api/e/nav', {action: 'open', page: p}).catch(() => {});
    setTimeout(() => { showHint(p); loadPage(p); }, 50);
  });

  // ------------------------------------------------------------------ one-line hints, the first time a page is opened
  function showHint(p) {
    if (!NAV || !NAV.hints || !NAV.hints[p] || (NAV.seen || []).includes(p)) return;
    const s = $e(p); if (!s || s.querySelector('.ehint')) return;
    const d = document.createElement('div'); d.className = 'note ehint'; d.style.cssText = 'display:flex;gap:10px;align-items:center;border:1px dashed var(--line);border-radius:6px;padding:6px 10px;margin:0 0 10px';
    d.innerHTML = `<span style="flex:1">${esc(NAV.hints[p])}</span><button class="btn sm">Got it</button>`;
    const h = s.querySelector('h2'); s.insertBefore(d, h ? h.nextSibling : s.firstChild);
    d.querySelector('button').onclick = () => { d.remove(); NAV.seen.push(p); api('/api/e/nav', {action: 'hint_seen', page: p}).catch(() => {}); };
  }

  // ------------------------------------------------------------------ First run
  const FR_HTML = `<h2>Welcome to Local-Brain</h2><p class="note">A few questions, then you are set. You can change every answer later.</p>
    <div class="card"><h3 style="margin-top:0">1. You</h3>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">
      <div><label for="frAcct">Your account name</label><input type="text" id="frAcct" maxlength="30" placeholder="e.g. Sam"></div>
      <div><label for="frName">What the AI calls you</label><input type="text" id="frName" maxlength="40" placeholder="optional"></div>
      <div><label for="frPin">PIN (4 to 12 digits)</label><input type="password" id="frPin" inputmode="numeric" maxlength="12"></div>
      <div><label for="frHub">Name for this PC</label><input type="text" id="frHub" maxlength="30" placeholder="e.g. Desktop"></div></div>
      <label for="frSkills" style="display:block;margin-top:8px">What you do, in a few lines (the AI uses it to pitch its answers; optional)</label><textarea id="frSkills" rows="3" style="width:100%;box-sizing:border-box"></textarea>
      <div class="acts"><button class="btn go sm" id="frOwnerGo">Save</button><span class="small" id="frOwnerSay"></span></div></div>
    <div class="card"><h3 style="margin-top:0">2. Online or not</h3><p class="note" style="margin:0 0 6px">Offline: nothing leaves this house. Free online: free hosted models and web search. Hybrid: also paid services you add yourself (Paid services tab).</p>
      <div class="acts"><label><input type="radio" name="frMode" value="offline"> Offline</label><label><input type="radio" name="frMode" value="free"> Free online</label><label><input type="radio" name="frMode" value="hybrid"> Hybrid</label><span class="small" id="frModeSay"></span></div></div>
    <div class="card"><h3 style="margin-top:0">3. Where backups, finished work and the reference books go</h3><div id="frStore"></div></div>
    <div class="card"><h3 style="margin-top:0">4. What you want it to do</h3><p class="note" style="margin:0 0 6px">Everything here is free. Turn on what you want; each one installs what it needs.</p><div id="frFeat"></div></div>
    <div class="card"><h3 style="margin-top:0">5. Reference books (optional)</h3><div id="frPacks"></div></div>
    <div class="card"><h3 style="margin-top:0">6. What to try first</h3><div id="frTips"></div>
      <div class="acts" style="margin-top:10px"><button class="btn go" id="frDone">Done</button><span class="small" id="frDoneSay"></span></div></div>`;
  async function loadFirstRun() {
    let d; try { d = await api('/api/e/firstrun'); } catch (e) { return; }
    if (!$e('frAcct').dataset.filled) { $e('frAcct').value = d.owner.account || ''; $e('frName').value = d.owner.name || ''; $e('frSkills').value = d.owner.skills || ''; $e('frHub').value = d.hub === 'this PC' ? '' : d.hub; $e('frAcct').dataset.filled = 1; }
    document.querySelectorAll('input[name=frMode]').forEach(r => { r.checked = r.value === d.mode; r.onchange = async () => { try { say($e('frModeSay'), (await api('/api/e/firstrun', {action: 'mode', mode: r.value})).message); } catch (e) { say($e('frModeSay'), e.message, 1); } }; });
    $e('frOwnerGo').onclick = async () => { try { say($e('frOwnerSay'), (await api('/api/e/firstrun', {action: 'owner', account: $e('frAcct').value, name: $e('frName').value, pin: $e('frPin').value, skills: $e('frSkills').value, hub: $e('frHub').value})).message); $e('frPin').value = ''; } catch (e) { say($e('frOwnerSay'), e.message, 1); } };
    drawStorage($e('frStore'), d.storage);
    drawFeatures($e('frFeat'), true);
    drawPacks($e('frPacks'), d.packs);
    $e('frTips').innerHTML = d.tips.map((t, i) => `<div class="acts" style="margin:4px 0;gap:10px"><span style="flex:1">${esc(t.text)}</span><button class="btn sm" data-tip="${esc(t.page)}">${esc(t.button)}</button></div>`).join('');
    $e('frTips').querySelectorAll('button[data-tip]').forEach(b => b.onclick = () => openPage(b.dataset.tip));
    $e('frDone').onclick = async () => { try { await api('/api/e/firstrun', {action: 'done'}); say($e('frDoneSay'), 'All set.'); setTimeout(() => location.reload(), 600); } catch (e) { say($e('frDoneSay'), e.message, 1); } };
  }

  // ------------------------------------------------------------------ Storage (Cortex inside Local-Brain)
  function drawStorage(el, st) {
    if (!el) return;
    const drives = (st.drives || []).map(d => `${esc(d.drive)} ${d.free_gb} GB free of ${d.total_gb}`).join(' · ');
    el.innerHTML = `<p class="note" style="margin:0 0 6px">${st.storage_pc ? 'Storage is on <b>' + esc(st.storage_pc) + '</b>.' : st.root ? 'Storage is on this PC in <code>' + esc(st.root) + '</code>.' : 'Not set yet.'}
      Pick a folder on a <b>different drive</b> from Local-Brain if you have one: a backup on the same drive does not survive that drive dying.</p>
      <p class="small dim" style="margin:0 0 6px">Drives: ${drives}</p>
      <div class="acts" style="gap:6px;flex-wrap:wrap"><input type="text" id="stPath" style="min-width:300px" placeholder="e.g. E:\\LocalBrain-Storage" value="${esc(st.root || '')}"><button class="btn sm go" id="stLocal">Keep storage on this PC, here</button></div>
      <div class="acts" style="gap:6px;flex-wrap:wrap;margin-top:6px"><input type="text" id="stDest" style="min-width:300px" placeholder="\\\\STORAGE-PC\\Cluster  (a Cortex share)"><button class="btn sm" id="stMove">Move storage to that PC</button></div>
      <div class="small" id="stSay">${esc(st.warn || '')}${st.job && (st.job.running || st.job.note || st.job.error) ? '<br>' + esc(st.job.running ? 'Copying ' + st.job.done + ' / ' + st.job.total + ': ' + st.job.note : st.job.error || st.job.note) : ''}</div>`;
    el.querySelector('#stLocal').onclick = async () => { try { const r = await api('/api/e/storage', {action: 'local', path: el.querySelector('#stPath').value}); drawStorage(el, r); say(el.querySelector('#stSay'), r.message); } catch (e) { say(el.querySelector('#stSay'), e.message, 1); } };
    el.querySelector('#stMove').onclick = async () => { try { say(el.querySelector('#stSay'), (await api('/api/e/storage', {action: 'move', dest: el.querySelector('#stDest').value})).message); } catch (e) { say(el.querySelector('#stSay'), e.message, 1); } };
  }

  // ------------------------------------------------------------------ Features
  async function drawFeatures(el, compact) {
    if (!el) return; let d; try { d = await api('/api/e/features'); } catch (e) { el.textContent = e.message; return; }
    el.innerHTML = (compact ? '' : `<p class="note">${esc(d.about)}</p>`) + d.features.map(f => `<div style="display:grid;grid-template-columns:auto 1fr auto;gap:10px;align-items:start;border-top:1px solid var(--line);padding:8px 0">
      <label style="margin:0"><input type="checkbox" data-feat="${esc(f.id)}" ${f.on ? 'checked' : ''}></label>
      <div><b>${esc(f.title)}</b> <span class="small dim">${f.gb ? 'about ' + f.gb + ' GB' : ''}${f.licence ? ' · ' + esc(f.licence) : ''}</span><div class="small">${esc(f.what)}</div>
        <div class="small dim">Runs on: ${esc(f.runs_on)}. ${f.where && f.where.length ? 'This cluster can run it on: <b>' + f.where.map(esc).join(', ') + '</b>.' : f.can ? '' : '<span style="color:var(--bad)">Nothing in this cluster can run it yet.</span>'}${f.status ? ' · ' + esc(f.status) : ''}</div></div>
      <span class="small" data-fsay="${esc(f.id)}"></span></div>`).join('');
    el.querySelectorAll('input[data-feat]').forEach(c => c.onchange = async () => { const s = el.querySelector(`[data-fsay="${c.dataset.feat}"]`);
      try { say(s, (await api('/api/e/features', {id: c.dataset.feat, on: c.checked})).message); } catch (e) { say(s, e.message, 1); c.checked = !c.checked; } });
  }

  // ------------------------------------------------------------------ Reference packs (Library page + first run)
  function drawPacks(el, d) {
    if (!el || !d) return;
    const j = d.job || {};
    el.innerHTML = `<p class="note" style="margin:0 0 6px">${esc(d.about)} Saved to <code>${esc(d.folder)}</code>${d.free_gb != null ? ' (' + d.free_gb + ' GB free)' : ''}.</p>` +
      d.packs.map(p => `<label style="display:grid;grid-template-columns:auto 1fr auto;gap:8px;margin:4px 0"><input type="checkbox" data-pack="${esc(p.id)}">
        <span><b>${esc(p.title)}</b> <span class="small dim">${p.gb} GB${p.have ? ' · ' + p.have + ' of ' + p.files + ' already here' : ''}</span><br><span class="small">${esc(p.what)}</span></span></label>`).join('') +
      `<div class="acts" style="margin-top:6px"><button class="btn sm go" data-packgo>Download the ticked packs</button>${j.running ? '<button class="btn sm" data-packstop>Stop</button>' : ''}
       <span class="small" data-packsay>${j.running ? esc('Downloading ' + j.pack + ': ' + j.file + ' (' + Math.round(j.done_mb / 1024) + ' of ' + Math.round(j.total_mb / 1024) + ' GB)') : esc((j.log || []).slice(-1)[0] || 'None ticked is fine.')}</span></div>`;
    el.querySelector('[data-packgo]').onclick = async () => { const ids = [...el.querySelectorAll('input[data-pack]:checked')].map(c => c.dataset.pack);
      try { say(el.querySelector('[data-packsay]'), (await api('/api/e/refpacks', {ids})).message); } catch (e) { say(el.querySelector('[data-packsay]'), e.message, 1); } };
    const st = el.querySelector('[data-packstop]'); if (st) st.onclick = () => api('/api/e/refpacks', {action: 'stop'}).catch(() => {});
  }

  // ------------------------------------------------------------------ Paid services
  // Dec 8 (gemini-api, parts\94k_gemini_api.py): the Gemini API card gets its setup steps, the month's spend against the
  // budget, a same-key warning, Test key, the budget box and a model picker with prices.
  function gemCard(g) {
    return `<div class="card" style="margin:6px 0;padding:8px">
      <div class="acts" style="justify-content:space-between;margin:0"><b style="color:${g.over ? 'var(--bad)' : ''}">${esc(g.spent_text)}${g.over ? ' - budget used up, it is skipped until the 1st' : ''}</b><span class="small dim">${esc(g.month)}</span></div>
      ${g.same_key ? `<div class="small" style="color:var(--bad);margin:4px 0"><b>Warning:</b> ${esc(g.same_key_text)}</div>` : ''}
      ${g.hybrid ? '' : '<div class="small dim">Mode is not Hybrid: Auto and Local first will not use it until you switch to Hybrid (you can still pick it in Chat).</div>'}
      <ol class="small" style="margin:6px 0 6px 18px;padding:0">${g.steps.map(st => `<li>${esc(st.text)}${st.link ? ` <a href="${esc(st.link)}" target="_blank" rel="noopener">${esc(st.label)}</a>` : ''}</li>`).join('')}</ol>
      <div class="acts" style="gap:6px;flex-wrap:wrap;margin:0">
        <button class="btn sm go" data-gtest>Test key</button>
        <label class="small">Monthly budget $<input type="number" data-gbudget min="0" max="1000" step="0.5" value="${esc(g.budget)}" style="width:70px"></label><button class="btn sm" data-gbsave>Save budget</button>
        <select data-gmodel>${g.models.map(m => `<option value="${esc(m.id)}"${m.id === g.model ? ' selected' : ''}>${esc(m.label)}</option>`).join('')}${g.models.some(m => m.id === g.model) ? '' : `<option value="${esc(g.model)}" selected>${esc(g.model)} (not in the price table)</option>`}</select>
        <button class="btn sm" data-gmsave>Use this model</button><span class="small" data-gsay></span></div>
      <div class="small dim" style="margin-top:4px">${esc(g.note)}${g.last_test ? ' Last test: ' + esc(g.last_test) + '.' : ''}</div></div>`;
  }
  function gemWire(el) {
    const s = el.querySelector('[data-gsay]'); if (!s) return;
    const go = async (body, btn) => { if (btn) btn.disabled = true; say(s, 'Working...');
      try { say(s, (await api('/api/e/gemini', body)).message); setTimeout(loadPaid, 2500); } catch (e) { say(s, e.message, 1); } if (btn) btn.disabled = false; };
    el.querySelector('[data-gtest]').onclick = e => go({action: 'test'}, e.target);
    el.querySelector('[data-gbsave]').onclick = e => go({action: 'budget', usd: el.querySelector('[data-gbudget]').value}, e.target);
    el.querySelector('[data-gmsave]').onclick = e => go({action: 'model', model: el.querySelector('[data-gmodel]').value}, e.target);
  }
  async function loadPaid() {
    const el = $e('paidBody'); if (!el) return; let d; try { d = await api('/api/e/paid'); } catch (e) { el.textContent = e.message; return; }
    el.innerHTML = `<p class="note">${esc(d.note)} Mode now: <b>${esc(d.mode)}</b>.</p>` + d.services.map(s => `<div class="card"><div class="acts" style="justify-content:space-between;margin:0"><b>${esc(s.name)}</b><span class="small dim">${s.key ? 'key ' + esc(s.key) : 'no key'}</span></div>
      <div class="small">Unlocks: ${esc(s.unlocks)}</div><div class="small dim">${esc(s.note)}</div>${s.gem ? gemCard(s.gem) : ''}
      <div class="acts" style="gap:6px;flex-wrap:wrap;margin-top:6px"><input type="password" data-pkey="${esc(s.id)}" placeholder="paste your API key" style="min-width:260px"><input type="${s.gem ? 'hidden' : 'text'}" data-pmodel="${esc(s.id)}" value="${esc(s.model)}" placeholder="model">
      <button class="btn sm go" data-psave="${esc(s.id)}">Save</button><button class="btn sm" data-pclear="${esc(s.id)}">Remove key</button>${s.custom ? `<button class="btn sm" data-pdel="${esc(s.id)}">Delete</button>` : ''}
      ${s.keys_page ? `<a class="small" href="${esc(s.keys_page)}" target="_blank" rel="noopener">get a key</a>` : ''}<span class="small" data-psay="${esc(s.id)}"></span></div></div>`).join('') +
      `<div class="card"><h3 style="margin-top:0">Add another service (OpenAI-style API)</h3><div class="acts" style="gap:6px;flex-wrap:wrap"><input type="text" id="pcName" placeholder="name"><input type="text" id="pcBase" placeholder="https://api.example.com/v1" style="min-width:260px"><input id="pcKey" type="password" placeholder="API key"><input type="text" id="pcModel" placeholder="model"><button class="btn sm go" id="pcAdd">Add</button><span class="small" id="pcSay"></span></div></div>
      <div class="card"><h3 style="margin-top:0">Logins</h3>${d.logins.map(l => `<div style="margin:6px 0"><b>${esc(l.name)}</b> <span class="small ${l.installed ? '' : 'dim'}">${l.installed ? 'installed' : 'not installed'}</span><div class="small">Unlocks: ${esc(l.unlocks)}</div>${l.installed ? '' : `<div class="small dim">${esc(l.how)}</div>`}</div>`).join('')}</div>`;
    const sv = async (id, key) => { const s = el.querySelector(`[data-psay="${id}"]`); try { say(s, (await api('/api/e/paid', {action: 'key', id, key, model: el.querySelector(`[data-pmodel="${id}"]`).value})).message); loadPaid(); } catch (e) { say(s, e.message, 1); } };
    el.querySelectorAll('[data-psave]').forEach(b => b.onclick = () => sv(b.dataset.psave, el.querySelector(`[data-pkey="${b.dataset.psave}"]`).value));
    el.querySelectorAll('[data-pclear]').forEach(b => b.onclick = () => sv(b.dataset.pclear, ''));
    el.querySelectorAll('[data-pdel]').forEach(b => b.onclick = async () => { try { await api('/api/e/paid', {action: 'remove', id: b.dataset.pdel}); loadPaid(); } catch (e) { alert(e.message); } });
    gemWire(el);
    $e('pcAdd').onclick = async () => { try { say($e('pcSay'), (await api('/api/e/paid', {action: 'add', name: $e('pcName').value, base: $e('pcBase').value, key: $e('pcKey').value, model: $e('pcModel').value})).message); loadPaid(); } catch (e) { say($e('pcSay'), e.message, 1); } };
  }

  // ------------------------------------------------------------------ Plugins
  async function loadPlugins() {
    const el = $e('plugBody'); if (!el) return; let d; try { d = await api('/api/e/plugins'); } catch (e) { el.textContent = e.message; return; }
    el.innerHTML = `<p class="note" style="border-left:3px solid var(--bad);padding-left:8px">${esc(d.warning)}</p>` + (d.plugins.length ? d.plugins.map(p => `<div class="card">
      <div class="acts" style="justify-content:space-between;margin:0"><span><b>${esc(p.name)}</b> <span class="small dim">${esc(p.version)} · ${p.builtin ? 'from Local-Brain' : 'by ' + esc(p.author || 'unknown author')}</span></span>
      <label class="small"><input type="checkbox" data-plug="${esc(p.id)}" ${p.on ? 'checked' : ''}> on</label></div>
      <div class="small">${esc(p.what)}</div>${p.permissions && p.permissions.length ? `<div class="small">Asks for: ${p.permissions.map(esc).join(', ')}</div>` : ''}
      ${p.error ? `<div class="small" style="color:var(--bad)">${esc(p.error)}</div>` : ''}${p.repo ? `<div class="small dim">github.com/${esc(p.repo)}</div>` : ''}</div>`).join('') : '<p class="dim">No plugins yet.</p>') +
      `<div class="card"><h3 style="margin-top:0">Add a plugin</h3><p class="small" style="margin:0 0 6px">A folder on this PC, or a GitHub address (owner/repository). It arrives switched off.</p>
       <div class="acts" style="gap:6px"><input type="text" id="plSrc" style="min-width:320px" placeholder="C:\\Downloads\\my-plugin   or   someone/local-brain-plugin"><button class="btn sm go" id="plAdd">Add</button><span class="small" id="plSay"></span></div>
       <p class="small dim">Plugins live in <code>${esc(d.folder)}</code>. Writing your own: see Plugins\\README.md (plugin api ${d.api}).</p></div>`;
    el.querySelectorAll('input[data-plug]').forEach(c => c.onchange = async () => {
      if (c.checked) { const p = d.plugins.find(x => x.id === c.dataset.plug); if (p && !p.builtin && !confirm(`Turn on "${p.name}" by ${p.author || 'an unknown author'}?\n\nIt will run with the same rights as Local-Brain${p.permissions && p.permissions.length ? ' and asks for: ' + p.permissions.join(', ') : ''}.`)) { c.checked = false; return; } }
      try { alert((await api('/api/e/plugins', {id: c.dataset.plug, on: c.checked})).message); } catch (e) { alert(e.message); c.checked = !c.checked; } loadPlugins(); });
    $e('plAdd').onclick = async () => { try { say($e('plSay'), (await api('/api/e/plugins', {action: 'install', src: $e('plSrc').value})).message); loadPlugins(); } catch (e) { say($e('plSay'), e.message, 1); } };
    d.plugins.filter(p => p.loaded).forEach(p => (p.pages || []).forEach(pg => addPage('p_' + pg.id, pg.title, `<h2>${esc(pg.title)}</h2><div id="plugin-${esc(p.id)}-${esc(pg.id)}"></div>`)));
  }

  // ------------------------------------------------------------------ About, licence, credits, updates
  async function loadAbout() {
    const el = $e('aboutBody'); if (!el) return; let d; try { d = await api('/api/e/about'); } catch (e) { el.textContent = e.message; return; }
    const u = d.updates || {}, cr = d.credits || {};
    el.innerHTML = `<div class="card"><h3 style="margin-top:0">${esc(d.name)} ${esc(d.version)}</h3>
      <p class="small">Free for personal use. Licence: <a href="${esc(d.licence_url)}" target="_blank" rel="noopener">${esc(d.licence)}</a>. Source: <a href="${esc(d.github)}" target="_blank" rel="noopener">${esc(d.github)}</a></p>
      <p class="small"><b>Using this at work?</b> ${esc(d.work)}</p>
      ${d.donate_url ? `<p><a class="btn go" href="${esc(d.donate_url)}" target="_blank" rel="noopener">Donate</a> <span class="small dim">Donations are welcome, never needed.</span></p>` : ''}
      <p class="small dim">${esc(d.others)}</p></div>
      <div class="card" id="updCard"><h3 style="margin-top:0">Updates</h3><div class="small" id="updBody">${esc(u.note || '')}</div></div>
      <div class="card"><h3 style="margin-top:0">Credits</h3><p class="small">${esc(cr.about || '')}</p>
      ${(cr.groups || []).map(g => `<h4 style="margin:10px 0 4px">${esc(g.title)}</h4>${g.items.map(i => `<div class="small" style="margin:3px 0"><a href="${esc(i.url)}" target="_blank" rel="noopener"><b>${esc(i.name)}</b></a> by ${esc(i.by)} · ${esc(i.licence)} · <span class="dim">${esc(i.for)}</span></div>`).join('')}`).join('')}
      <p style="margin-top:12px"><b>${esc(cr.made_by || '')}</b></p></div>`;
    drawUpdates(u);
  }

  function drawUpdates(u) {
    const el = $e('updBody'); if (!el) return;
    el.innerHTML = `<div>Version <b>${esc(u.version)}</b>. ${esc(u.note)}</div>
      ${u.rolled_back ? `<div style="color:var(--bad)">${esc(u.rolled_back.at)}: ${esc(u.rolled_back.from)} did not start properly, so the previous version was put back (${esc(u.rolled_back.why)}).</div>` : ''}
      ${u.latest ? `<div style="margin-top:4px"><b>${esc(u.latest.version)}</b> is available. ${esc(u.latest.notes || '')}</div>` : ''}
      ${u.busy ? `<div>Now: ${esc(u.busy)}</div>` : ''}${u.error ? `<div class="dim">Last check: ${esc(u.error)}</div>` : ''}
      <div class="acts" style="gap:6px;margin-top:6px;flex-wrap:wrap">${u.source === 'github' ? `<button class="btn sm" data-upd="check">Check now</button>` : ''}
        ${u.latest ? `<button class="btn sm go" data-upd="install">Install ${esc(u.latest.version)}</button>` : ''}
        ${u.previous ? `<button class="btn sm" data-upd="rollback">Go back to ${esc(u.previous)}</button>` : ''}
        ${u.source === 'github' ? `<label class="small">Updates <select data-updmode>${['auto', 'ask', 'off'].map(m => `<option value="${m}" ${u.mode === m ? 'selected' : ''}>${{auto: 'Automatic', ask: 'Ask me first', off: 'Off'}[m]}</option>`).join('')}</select></label>` : ''}
        <span class="small" data-updsay></span></div>
      ${(u.log || []).length ? `<div class="small dim" style="margin-top:4px">${u.log.map(esc).join('<br>')}</div>` : ''}`;
    el.querySelectorAll('[data-upd]').forEach(b => b.onclick = async () => {
      if (b.dataset.upd === 'rollback' && !confirm('Go back to the previous version? Local-Brain closes and opens again.')) return;
      try { const r = await api('/api/e/updates', {action: b.dataset.upd}); say(el.querySelector('[data-updsay]'), r.message); if (r.version) drawUpdates(r); } catch (e) { say(el.querySelector('[data-updsay]'), e.message, 1); } });
    const m = el.querySelector('[data-updmode]'); if (m) m.onchange = async () => { try { drawUpdates(await api('/api/e/updates', {action: 'mode', mode: m.value})); } catch (e) {} };
  }

  // ------------------------------------------------------------------ Services page: card roles and storage; Library page: reference packs
  async function loadRoles() {
    const c = card('services', 'roleCard', `<h3 style="margin-top:0">This PC's cards</h3><div id="roleBody" class="small"></div>`, '.card');
    if (!c) return; let d; try { d = await api('/api/e/roles'); } catch (e) { return; }
    const opts = sel => `<option value="none">none</option>` + d.cards.map(g => `<option value="${g.index}" ${String(sel) === String(g.index) ? 'selected' : ''}>${g.index}: ${esc(g.name)} (${g.mem_gb} GB)</option>`).join('');
    const cur = r => { const x = d.cards.find(g => g.name === d.roles[r].card); return x ? x.index : 'none'; };
    $e('roleBody').innerHTML = (d.note ? `<p class="note" style="margin:0 0 6px">${esc(d.note)}</p>` : '') +
      [['pictures', 'Pictures and 3D (ComfyUI)'], ['chat', 'Chat AI'], ['small', 'Vision checker, meaning search, speech to text']].map(([r, t]) =>
        `<div class="acts" style="gap:8px;margin:3px 0"><span style="min-width:280px">${t}</span><select data-role="${r}">${opts(cur(r))}</select></div>`).join('') +
      `<div class="acts" style="margin-top:6px"><button class="btn sm" id="roleScan">Scan again</button><span class="dim">${d.scanned ? 'Worked out ' + esc(d.scanned) : ''}${d.tier ? ' · ' + esc(d.tier.title) + ': ' + esc(d.tier.chat) : ''}</span><span id="roleSay"></span></div>`;
    $e('roleBody').querySelectorAll('select[data-role]').forEach(s => s.onchange = async () => { try { say($e('roleSay'), (await api('/api/e/roles', {role: s.dataset.role, index: s.value})).message); } catch (e) { say($e('roleSay'), e.message, 1); } });
    $e('roleScan').onclick = async () => { try { await api('/api/e/roles', {action: 'scan'}); loadRoles(); } catch (e) { say($e('roleSay'), e.message, 1); } };
  }
  async function loadStorageCard() {
    const c = card('services', 'storeCard', `<h3 style="margin-top:0">Storage: backups, finished work, reference books</h3><div id="storeBody"></div>`);
    if (!c) return; try { drawStorage($e('storeBody'), await api('/api/e/storage')); } catch (e) {}
  }
  async function loadPairCard() {
    const c = card('neurons', 'pairCard', `<h3 style="margin-top:0">Pairing</h3><div id="pairBody" class="small"></div>`, '.card');
    if (!c) return; let d; try { d = await api('/api/nodes'); } catch (e) { return; }
    const wait = d.nodes.filter(n => !n.approved);
    $e('pairBody').innerHTML = `Code for new PCs (not phones): <b style="font-size:18px;letter-spacing:2px">${esc(d.pair_code || '?')}</b>. A new PC shows a code in its own Neuron window. Accept it only if the two codes match. A phone needs its own 8-character code: Phone app card below, Set up phone access, Add a phone.` +
      (wait.length ? '<div style="margin-top:6px">' + wait.map(n => { const pc = (n.pair || {}).code, ok = !pc || pc === d.pair_code;
        return `<div>${esc(n.name)}: ${pc ? 'shows <b>' + esc(pc) + '</b> ' + (ok ? '<span style="color:#5fcf8c">matches</span>' : '<span style="color:var(--bad)">does NOT match: do not accept</span>') : 'shows no code (Neuron older than 2.8)'}</div>`; }).join('') + '</div>' : '');
  }
  // Dec 6: a status panel (view-only, no screen lock): what it last said and the hub's fixed remote-control buttons
  function panelRow(x) {
    const p = x.panel, ago = p ? Math.round((Date.now() / 1000 - p.t)) : null, id = esc(x.id);
    const seen = p ? `${ago < 60 ? 'online' : 'last poll ' + Math.round(ago / 60) + ' min ago'} · page ${esc(p.page || '?')} · screen ${esc(p.screen || '?')}${p.battery ? ' · battery ' + esc(p.battery) + '%' : ''}${p.app ? ' · app ' + esc(p.app) : ''}${p.specs ? '<br>' + esc(p.specs) : ''}` : 'not seen since the hub started';
    return `<div class="acts" style="gap:6px;margin:2px 0 6px 18px"><span class="dim" style="flex:1">Status panel (view only, no screen lock): ${seen}${(x.waiting || []).length ? ' · waiting: ' + x.waiting.map(esc).join(', ') : ''}</span>
      <button class="btn sm" data-pncmd="${id}|reload">Reload</button><button class="btn sm" data-pncmd="${id}|screen_on">Screen on</button><button class="btn sm" data-pncmd="${id}|screen_off">Screen off</button>
      <button class="btn sm" data-pncmd="${id}|update">Update app</button>
      <select data-pnpage="${id}"><option value="status">Cluster</option><option value="queue">Queue</option><option value="assets">Assets</option></select><button class="btn sm" data-pncmd="${id}|page">Show page</button></div>`;
  }
  async function loadPhoneCard() {
    const c = card('neurons', 'phoneCard', `<h3 style="margin-top:0">Phone app</h3><div id="phoneBody" class="small"></div>`);
    if (!c) return; let d; try { d = await api('/api/e/phone'); } catch (e) { return; }
    const el = $e('phoneBody'); if (el.contains(document.activeElement)) return;
    const where = {home: 'home Wi-Fi', tailscale: 'Tailscale', internet: 'internet'};
    el.innerHTML = `<p class="note" style="margin:0 0 6px">The Local-Brain app for Android. Each phone keeps its own key in its security chip, behind your fingerprint or PIN;
      the hub keeps only the public half. Away from home it comes in through Tailscale (free), no VPS.</p>
      <div class="acts" style="gap:8px"><button class="btn go" id="phWalk">Set up phone access</button>
        <label><input type="checkbox" id="phOn" ${d.on ? 'checked' : ''}> Phone door on (port ${d.port}${d.open ? ', open' : ''})</label></div>${d.error ? ` <span style="color:var(--bad)">${esc(d.error)}</span>` : ''}
      <div class="acts" style="gap:6px;margin-top:6px">Away from home:
        <select id="phAway"><option value="off">off (home Wi-Fi only)</option><option value="tailscale">through Tailscale</option><option value="any">from the whole internet (router port)</option></select>
        ${d.away_addr ? `<span class="dim">Tailscale address ${esc(d.away_addr)}</span>` : ''}<span id="phSay"></span></div>
      ${(d.locked || []).length ? `<div style="margin-top:6px;color:var(--heat)">Locked out after wrong tries: ${d.locked.map(x => `${esc(x.ip)} (${x.minutes} min left) <button class="btn sm" data-phunlock="${esc(x.ip)}">Unlock</button>`).join(' ')}</div>` : ''}
      ${d.devices.length ? '<div style="margin-top:8px">' + d.devices.map(x => `<div class="acts" style="gap:6px;margin-top:4px"><span style="flex:1">${esc(x.name)}
        ${x.v === 2 ? '' : '<span style="color:var(--heat)">old app: pair again with the new app</span>'}
        <span class="dim">${x.app ? 'app ' + esc(x.app) + (d.app_on_hub && x.app !== d.app_on_hub ? ' <span style="color:var(--heat)">(update ' + esc(d.app_on_hub) + ' waiting: opens on the phone)</span>' : '') + ' · ' : ''}paired ${esc(x.created)}${x.last_used ? ', last seen ' + esc(x.last_used) + ' (' + esc(where[x.last_where] || x.last_ip) + ')' : ''}</span></span>
        ${x.v === 2 && !x.view_only ? `<label class="dim"><input type="checkbox" data-phlook="${esc(x.id)}" ${x.look_only ? 'checked' : ''}> look-only away</label>` : ''}
        <button class="btn sm" data-phrm="${esc(x.id)}">Revoke</button></div>${x.view_only ? panelRow(x) : ''}`).join('') + '</div>' : '<div class="dim" style="margin-top:6px">No phones yet: press Set up phone access.</div>'}
      ${(d.lent || []).length ? '<div style="margin-top:10px"><b>Lent to the cluster</b> <span class="dim">(Phone AI model answering small jobs)</span>' + d.lent.map(x => {
        const dl = x.dl || {}, pct = dl.total ? Math.round(100 * dl.done / dl.total) : null;
        return `<div class="acts" style="gap:6px;margin-top:4px"><span style="flex:1">${esc(x.name)} <span class="dim">${x.online ? 'online' : 'offline'} · ${esc((x.model || '?').replace(/\.gguf$/, ''))}${x.threads ? ' · ' + x.threads + ' threads' : ''}</span>
          ${dl.file && dl.state === 'downloading' ? ` <span class="dim">downloading ${esc(dl.file)}${pct !== null ? ' ' + pct + '%' : ''}</span>` : ''}${dl.state === 'error' ? ` <span style="color:var(--bad)">download: ${esc(dl.error || 'failed')}</span>` : ''}
          ${x.push && x.push.file ? ` <span style="color:var(--heat)">sending ${esc(x.push.file)}</span> <button class="btn sm" data-phcancel="${esc(x.id)}">Cancel</button>` : ''}</span>
          <button class="btn sm" data-phsend="${esc(x.id)}">Send a model</button></div>`; }).join('') + '</div>' : ''}`;
    $e('phAway').value = d.away || 'off';
    el.querySelectorAll('[data-pncmd]').forEach(b => b.onclick = async () => {        // Dec 6: status panel remote control
      const [id, cmd] = b.dataset.pncmd.split('|'), args = cmd === 'page' ? {page: el.querySelector(`[data-pnpage="${id}"]`).value} : {};
      try { say($e('phSay'), (await api('/api/e/phone', {action: 'panel_cmd', id, cmd, args})).message); loadPhoneCard(); } catch (e) { say($e('phSay'), e.message, 1); } });
    $e('phWalk').onclick = () => window.LBWalk && window.LBWalk.open();
    $e('phOn').onchange = async () => { try { say($e('phSay'), (await api('/api/e/phone', {action: 'on', on: $e('phOn').checked})).message); loadPhoneCard(); } catch (e) { say($e('phSay'), e.message, 1); } };
    $e('phAway').onchange = async () => { try { say($e('phSay'), (await api('/api/e/phone', {action: 'away', mode: $e('phAway').value})).message); } catch (e) { say($e('phSay'), e.message, 1); } };
    el.querySelectorAll('[data-phunlock]').forEach(b => b.onclick = async () => { try { await api('/api/e/phone', {action: 'unlock', ip: b.dataset.phunlock}); loadPhoneCard(); } catch (e) {} });
    el.querySelectorAll('[data-phlook]').forEach(b => b.onchange = async () => { try { await api('/api/e/phone', {action: 'look_only', id: b.dataset.phlook, on: b.checked}); } catch (e) {} });
    el.querySelectorAll('[data-phsend]').forEach(b => b.onclick = async () => {
      const u = prompt('Hugging Face link to one .gguf file for this phone (it downloads it while charging on Wi-Fi, then uses it):', 'https://huggingface.co/');
      if (!u || u === 'https://huggingface.co/') return;
      try { say($e('phSay'), (await api('/api/e/phone', {action: 'send_model', id: b.dataset.phsend, url: u.trim()})).message); loadPhoneCard(); } catch (e) { say($e('phSay'), e.message, 1); } });
    el.querySelectorAll('[data-phcancel]').forEach(b => b.onclick = async () => { try { await api('/api/e/phone', {action: 'cancel_model', id: b.dataset.phcancel}); loadPhoneCard(); } catch (e) {} });
    el.querySelectorAll('[data-phrm]').forEach(b => b.onclick = async () => { if (!confirm('Revoke this phone? It is cut off at once and has to pair again.')) return; try { await api('/api/e/phone', {action: 'revoke', id: b.dataset.phrm}); loadPhoneCard(); } catch (e) {} });
  }
  async function loadPacksCard() {
    const c = card('library', 'packCard', `<h3 style="margin-top:0">Reference books (offline, optional)</h3><div id="packBody"></div>`);
    if (!c) return; try { drawPacks($e('packBody'), await api('/api/e/refpacks')); } catch (e) {}
  }

  function loadPage(p) {
    if (p === 'firstrun') loadFirstRun(); if (p === 'features') drawFeatures($e('featBody')); if (p === 'paid') loadPaid(); if (p === 'plugins') loadPlugins(); if (p === 'about') loadAbout();
    if (p === 'services') { loadRoles(); loadStorageCard(); } if (p === 'library') loadPacksCard(); if (p === 'neurons') { loadPairCard(); loadPhoneCard(); }
  }

  async function init() {
    if (!nav() || $e('features')) return;
    let site = {}; try { site = await api('/api/e/site'); } catch (e) {}
    addPage('features', 'Features', '<h2>Features</h2><div id="featBody"></div>');
    addPage('paid', 'Paid services', '<h2>Paid services</h2><div id="paidBody"></div>');
    addPage('plugins', 'Plugins', '<h2>Plugins</h2><div id="plugBody"></div>');
    addPage('about', 'About', '<h2>About</h2><div id="aboutBody"></div>');
    if (!site.first_run_done) addPage('firstrun', 'First run', FR_HTML);
    if (!site.first_run_done) { const b = document.querySelector('nav button[data-page="firstrun"]'); nav().insertBefore(b, nav().firstChild); }
    navFoot(); await loadNav(); if ($e('navAdapt')) $e('navAdapt').checked = !NAV || NAV.adaptive;
    loadPlugins();
    if (!site.first_run_done) openPage('firstrun');
    else { const cur = document.querySelector('nav button[aria-current=page]'); if (cur) { showHint(cur.dataset.page); loadPage(cur.dataset.page); } }
    setInterval(() => { const cur = document.querySelector('nav button[aria-current=page]'); if (cur && ['services', 'library', 'firstrun', 'about', 'neurons'].includes(cur.dataset.page) && !document.activeElement.matches('input,textarea,select')) loadPage(cur.dataset.page); }, 8000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
