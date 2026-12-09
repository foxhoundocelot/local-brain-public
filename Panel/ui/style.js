// style.js - the page side of parts\85b_style.py (Dec 4, modular-core): the install style (solo / home / studio) hides the pages
// that size of setup does not use, the "How big is your setup" card on the Features page and "Connect your plans" on Paid services.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const api = async (path, body) => { const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    let j = {}; try { j = await r.json(); } catch (e) { throw new Error('no answer (' + r.status + ')'); }
    if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  let ST = null;

  // ------------------------------------------------------------------ hide the pages this style does not use (also ones added later)
  function hide() {
    if (!ST) return;
    ST.hidden.forEach(p => { const b = document.querySelector(`nav button[data-page="${p}"]`); if (b && b.getAttribute('aria-current') !== 'page' && !b.hidden) b.hidden = true; });
  }
  // the side list's own button style beats the hidden attribute: make hidden mean hidden (also for the Features page's hides)
  const css = document.createElement('style'); css.textContent = 'nav button[data-page][hidden]{display:none!important}';
  document.head.appendChild(css);
  async function load() {
    try { ST = await api('/api/e/style'); } catch (e) { return; }
    document.documentElement.dataset.lbStyle = ST.style;
    // the page the panel opened on (Make, pinned first) is not part of this style: go to Chat, then hide it
    const cur = document.querySelector('nav button[aria-current=page]');
    if (cur && ST.hidden.includes(cur.dataset.page)) { const c = document.querySelector('nav button[data-page="chat"]'); if (c) c.click(); }
    hide();
    const n = document.querySelector('nav'); if (n) new MutationObserver(hide).observe(n, {childList: true});
  }

  // ------------------------------------------------------------------ Features page: how big is your setup
  function styleCard() {
    const sec = $e('features'); if (!sec || !ST) return;
    let c = $e('stCard');
    if (!c) { c = document.createElement('div'); c.className = 'card'; c.id = 'stCard'; const h = sec.querySelector('h2'); sec.insertBefore(c, h ? h.nextSibling : sec.firstChild); }
    c.innerHTML = `<h3 style="margin-top:0">How big is your setup</h3>
      <p class="note" style="margin:0 0 6px">Only changes which pages show. Nothing is deleted; switch back any time.${ST.saved ? '' : ' (Nothing picked yet: everything shows.)'}</p>
      ${ST.styles.map(s => `<label style="display:block;margin:4px 0"><input type="radio" name="stPick" value="${s.id}" ${s.id === ST.style ? 'checked' : ''}> <b>${esc(s.id[0].toUpperCase() + s.id.slice(1))}</b> <span class="small">${esc(s.what)}</span></label>`).join('')}
      <div class="acts"><button class="btn go sm" id="stSave">Save</button><span class="small" id="stSay"></span></div>`;
    $e('stSave').onclick = async () => {
      const v = (c.querySelector('input[name=stPick]:checked') || {}).value;
      try { const r = await api('/api/e/style', {style: v}); $e('stSay').textContent = r.message; setTimeout(() => location.reload(), 900); }
      catch (e) { $e('stSay').textContent = e.message; }
    };
  }

  // ------------------------------------------------------------------ Paid services page: connect your plans
  async function plansCard() {
    const sec = $e('paid'); if (!sec) return;
    let d; try { d = await api('/api/e/plans'); } catch (e) { return; }
    let c = $e('stPlans');
    if (!c) { c = document.createElement('div'); c.className = 'card'; c.id = 'stPlans'; const h = sec.querySelector('h2'); sec.insertBefore(c, h ? h.nextSibling : sec.firstChild); }
    c.innerHTML = `<h3 style="margin-top:0">Connect your plans</h3><p class="note" style="margin:0 0 6px">${esc(d.note)} Mode now: <b>${esc(d.mode)}</b>.</p>
      ${d.plans.map(p => `<div style="display:flex;gap:10px;align-items:center;margin:6px 0;flex-wrap:wrap">
        <span style="min-width:15em"><b>${esc(p.name)}</b> <span class="small ${p.installed ? '' : 'dim'}">${p.installed ? '✓ installed' : 'not installed'}</span></span>
        <span class="small" style="flex:1;min-width:14em">Seats: ${esc(p.seats)}${p.installed ? '' : '<br>' + esc(p.how)}</span>
        ${p.login && p.installed ? `<button class="btn sm" data-stlogin="${p.id}">Sign in</button>` : ''}</div>`).join('')}
      <label class="small"><input type="checkbox" id="stAll" ${d.show_all ? 'checked' : ''}> Show every Board Room seat, set up here or not</label>
      <span class="small" id="stPlanSay"></span>`;
    c.querySelectorAll('[data-stlogin]').forEach(b => b.onclick = async () => {
      try { $e('stPlanSay').textContent = ' ' + (await api('/api/e/plans', {action: 'login', id: b.dataset.stlogin})).message; } catch (e) { $e('stPlanSay').textContent = ' ' + e.message; } });
    $e('stAll').onchange = async () => {
      try { $e('stPlanSay').textContent = ' ' + (await api('/api/e/plans', {action: 'show_all', on: $e('stAll').checked})).message; } catch (e) { $e('stPlanSay').textContent = ' ' + e.message; } };
  }

  function onPage(p) { if (p === 'features') styleCard(); if (p === 'paid') plansCard(); }
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav button[data-page]'); if (b) setTimeout(() => onPage(b.dataset.page), 120); });
  async function init() {
    await load();
    const cur = document.querySelector('nav button[aria-current=page]'); if (cur) setTimeout(() => onPage(cur.dataset.page), 300);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
