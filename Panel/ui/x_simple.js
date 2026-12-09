// x_simple.js - Simple mode, the page side of parts\94t_simple.py (Dec 8 2026). One switch for the whole panel.
// On: a short page list in plain words, bigger text and buttons, the hardware strip folded into one "System" pill, tech
// names hidden. Off: this file changes nothing you can see except the switch itself. Nothing is removed either way:
// every page still opens from its address (…/#page=models, or …/#models) or after flipping the switch.
// Stored like the looks: per window in localStorage 'lbSimple' ('1' / '0'); a window that never chose gets the install's
// default (window.LB_SIMPLE.on, from site.json ui.simple or "fresh install"). ?simple=1 / ?simple=0 also sets it.
// All styling is in x_simple.css under body.lbSimple, so every look keeps working.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const Q = new URLSearchParams(location.search);
  let embed = Q.get('embed') === 'chat' || document.documentElement.classList.contains('lb-embed');
  try { if (sessionStorage.getItem('lbEmbed') && Q.get('embed') !== '0') embed = true; } catch (e) {}
  if (embed) return;                                   // the chat-only window has no page list to simplify

  let C = window.LB_SIMPLE || null;                    // {on, nav: [{page, name, what}], names: {page: plain name}}
  const KEY = 'lbSimple';
  if (Q.get('simple') === '1' || Q.get('simple') === '0') try { localStorage.setItem(KEY, Q.get('simple')); } catch (e) {}
  let stored = null; try { stored = localStorage.getItem(KEY); } catch (e) {}
  if (stored == null && (Q.get('simple') === '1' || Q.get('simple') === '0')) stored = Q.get('simple');     // storage blocked
  let on = stored === '1' ? true : stored === '0' ? false : !!(C && C.on);
  let before = '';                                     // the page that was open when Simple mode was switched on
  let stripOpen = false;
  let homeBtn = null;                                  // Home's list button: in the list only while Simple mode is on

  if (!document.querySelector('link[href^="/x/simple.css"]')) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/x/simple.css?v=1'; document.head.appendChild(l); }

  const nav = () => document.querySelector('nav');
  const btn = p => document.querySelector('nav button[data-page="' + String(p).replace(/[^a-z0-9_-]/gi, '') + '"]');
  const cur = () => { const b = document.querySelector('nav button[aria-current=page]'); return b ? b.dataset.page : ''; };
  const open = p => { const b = btn(p); if (b) { b.click(); return true; } return false; };
  const usable = p => { const b = btn(p); return !!b && !b.hidden; };
  const list = () => ((C && C.nav) || []).filter(x => x.page === 'home' || usable(x.page));

  // ------------------------------------------------------------------ how the system is doing, in three words
  function health() {
    const strip = $e('strip'); let st = null; try { if (typeof S !== 'undefined') st = S; } catch (e) {}
    const hot = strip && strip.querySelector('.unit.hot');
    if (hot) { const n = hot.querySelector('.nm'); return {s: 'bad', word: 'needs attention', why: (n ? n.textContent.trim() + ': ' : '') + 'take a look. Click here for the details.'}; }
    if (!st || !st.hw) return {s: 'wait', word: 'starting up', why: 'One moment.'};
    const gp = (st.hw.gpus || []).some(g => (g.util || 0) >= 70);
    const making = st.comfy && st.comfy.busy, run = st.runner && st.runner.busy, ag = st.agents && st.agents.running;
    if (making || run || ag || st.night_busy || gp || (strip && strip.querySelector('.unit.warm')))
      return {s: 'busy', word: 'busy', why: making ? 'Making something right now.' : ag ? 'A helper is working on a task.' : 'Working on something right now.'};
    return {s: 'good', word: 'all good', why: 'Everything is running and nothing is waiting on the hardware.'};
  }
  function waiting() { try { return (typeof S !== 'undefined' && S && S.agents && S.agents.waiting) || 0; } catch (e) { return 0; } }

  // ------------------------------------------------------------------ the switch and the pill
  function bar() {
    const sb = $e('signBar'); if (!sb) return;
    let box = $e('lbsBox');
    if (!box) {
      box = document.createElement('span'); box.id = 'lbsBox';
      box.innerHTML = `<button type="button" id="lbsPill" aria-expanded="false" aria-controls="strip"><i aria-hidden="true"></i><span id="lbsPillT">System: starting up</span></button>
        <span id="lbsMode" role="group" aria-label="How far Local-Brain may reach"><button type="button" data-m="offline" title="Local only: nothing leaves this PC.">Local</button><button type="button" data-m="free" title="Free online: may also use free internet services.">Free</button><button type="button" data-m="hybrid" title="Hybrid: may also use your paid AI subscriptions (it still asks before spending).">Hybrid</button></span>
        <button type="button" id="lbsToggle" role="switch" aria-checked="false" title="Simple mode: a short page list in plain words, bigger text. Switch it off for the full panel."><span class="sw" aria-hidden="true"></span><span>Simple mode</span></button>`;
      box.querySelector('#lbsToggle').onclick = () => set(!on);
      box.querySelector('#lbsPill').onclick = () => { stripOpen = !stripOpen; paint(); };
      box.querySelector('#lbsMode').onclick = e => {           // Neon review B2: the 3-way switch stays in Simple mode; it presses the strip's own mode button (same code path as the sidebar's)
        const b = e.target.closest('button[data-m]'); if (!b) return;
        const real = document.querySelector(`#strip [data-mode="${b.dataset.m}"]`); if (real) real.click();
        setTimeout(paint, 300);
      };
    }
    if (box.parentNode !== sb || sb.lastElementChild !== box) sb.appendChild(box);          // the bar redraws itself: go back in, last
  }
  function paint() {
    document.body.classList.toggle('lbSimple', on);
    document.body.classList.toggle('lbsStrip', on && stripOpen);
    try { const nr = nav() && nav().getBoundingClientRect();            // mark the nav's drag edge so Simple mode can hide it
      if (nr) document.querySelectorAll('.lbSplit.c').forEach(h => { const r = h.getBoundingClientRect(); h.classList.toggle('lbsNavEdge', !!r.width && Math.abs(r.left + r.width / 2 - nr.right) < 14); }); } catch (e) {}
    const t = $e('lbsToggle'); if (t) t.setAttribute('aria-checked', on ? 'true' : 'false');
    try { const md = (typeof S !== 'undefined' && S) ? (S.mode || (S.online ? 'hybrid' : 'offline')) : '';
      document.querySelectorAll('#lbsMode button').forEach(b => { const c = b.dataset.m === md; b.classList.toggle('cur', c); b.setAttribute('aria-pressed', c ? 'true' : 'false'); }); } catch (e) {}
    const ck = $e('lbsCk'); if (ck) ck.checked = on;
    const h = health(), p = $e('lbsPill');
    if (p) { p.dataset.s = h.s; p.setAttribute('aria-expanded', stripOpen ? 'true' : 'false'); p.title = h.why + (stripOpen ? ' Click to fold the hardware cards away.' : ' Click to see the hardware cards.');
      const tx = $e('lbsPillT'); const w = 'System: ' + h.word; if (tx && tx.textContent !== w) tx.textContent = w; }
    const big = $e('lbsBig');
    if (big) { big.dataset.s = h.s; const a = $e('lbsBigT'), b = $e('lbsBigW'); if (a && a.textContent !== 'System: ' + h.word) a.textContent = 'System: ' + h.word; if (b && b.textContent !== h.why) b.textContent = h.why; }
    const nd = $e('lbsNeed');
    if (nd) { const w = waiting(); nd.hidden = !w; const s = w === 1 ? '1 thing is waiting for your OK' : w + ' things are waiting for your OK'; const tt = $e('lbsNeedT'); if (tt && tt.textContent !== s) tt.textContent = s; }
  }

  // ------------------------------------------------------------------ the page list: keep the short list, plain names
  function pages() {
    const n = nav(); if (!n) return;
    const order = ((C && C.nav) || []).map(x => x.page), names = (C && C.names) || {};
    n.querySelectorAll(':scope > button[data-page]').forEach(b => {
      const p = b.dataset.page, i = order.indexOf(p), nm = names[p];
      if (on) {
        b.classList.toggle('lbsKeep', i >= 0 || p === 'firstrun');
        if (i >= 0) { if (b.dataset.lbsI !== String(i)) b.dataset.lbsI = i; } else if (b.dataset.lbsI != null) delete b.dataset.lbsI;
        if (nm && !b.children.length && b.textContent !== nm) { b.dataset.lbsWas = b.textContent; b.textContent = nm; }
      } else {
        if (b.classList.contains('lbsKeep')) b.classList.remove('lbsKeep');
        if (b.dataset.lbsI != null) delete b.dataset.lbsI;
        if (b.dataset.lbsWas != null) { if (b.textContent === nm) b.textContent = b.dataset.lbsWas; delete b.dataset.lbsWas; }
      }
    });
    // Home's button is in the list only while Simple mode is on, so with it off the list is exactly the full panel's
    if (homeBtn) {
      if (on && homeBtn.parentNode !== n) { homeBtn.hidden = false; n.insertBefore(homeBtn, n.querySelector(':scope > button[data-page]')); }
      if (!on && homeBtn.parentNode === n) {
        n.removeChild(homeBtn);
        // the new look counted Home in a group: a group heading left with no page under it is put away again
        n.querySelectorAll(':scope > .lbGrp').forEach(h => { const g = +h.dataset.g;
          const any = [...n.querySelectorAll(':scope > button[data-page]')].some(x => { const o = +x.style.order; return o > g * 100 && o < g * 100 + 100; });
          if (!any) h.style.display = 'none'; });
      }
    }
  }

  // ------------------------------------------------------------------ Home (Simple mode's own page)
  function addHome() {
    if ($e('home')) return true;
    const n = nav(), main = document.querySelector('main'); if (!n || !main) return false;
    const b = homeBtn = document.createElement('button'); b.dataset.page = 'home'; b.textContent = 'Home';
    if (on) n.insertBefore(b, n.querySelector(':scope > button[data-page]'));
    b.addEventListener('click', () => setTimeout(home, 30));
    const s = document.createElement('section'); s.id = 'home'; main.appendChild(s);
    s.addEventListener('click', e => {
      const g = e.target.closest('[data-go]');
      if (g && g.dataset.box && window.lbStaff) { open('staff'); setTimeout(() => window.lbStaff.go('inbox'), 80); return; }   // Neon review: "Take a look" opens Staff's Inbox
      if (g) { open(g.dataset.go); return; }
      if (e.target.closest('#lbsOff')) set(false);
    });
    return true;
  }
  function home() {
    const s = $e('home'); if (!s) return;
    const tiles = list().filter(x => x.page !== 'home');
    const need = usable('staff') ? 'staff' : usable('agents') || btn('agents') ? 'agents' : '';
    const sig = tiles.map(x => x.page).join(',') + '|' + need;
    if (s.dataset.sig !== sig) {
      s.dataset.sig = sig;
      s.innerHTML = `<h2>Welcome</h2><p class="lbsSay">What would you like to do?</p>
        <div class="lbsBig" id="lbsBig" role="status"><i aria-hidden="true"></i><b id="lbsBigT">System: starting up</b><small id="lbsBigW"></small></div>
        <div class="lbsBig" id="lbsNeed" hidden><b id="lbsNeedT"></b><small>Nothing happens until you say yes.</small>${need ? `<button type="button" class="btn go" data-go="${esc(need)}"${need === 'staff' ? ' data-box="inbox"' : ''}>Take a look</button>` : ''}</div>
        <div class="lbsTiles">${tiles.map(x => `<button type="button" class="lbsTile" data-go="${esc(x.page)}"><b>${esc(x.name)}</b><span>${esc(x.what)}</span></button>`).join('')}</div>
        <p class="lbsFoot">This is Simple mode: a short list of pages in plain words. Everything else is still here.
          <button type="button" class="lbsLink" id="lbsOff">Show the full panel</button></p>`;
    }
    paint();
  }

  // ------------------------------------------------------------------ the same switch on the Features page (settings)
  function card() {
    const sec = $e('features'); if (!sec || $e('lbsCard')) return;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'lbsCard';
    c.innerHTML = `<h3 style="margin-top:0">Simple mode</h3>
      <label class="lbsCk"><input type="checkbox" id="lbsCk" ${on ? 'checked' : ''}> <span>Show the short, plain-word version of Local-Brain</span></label>
      <p class="note" style="margin:8px 0 0">A handful of pages, bigger text, and one "System" light in place of the hardware cards. Nothing is switched off or deleted: untick it and the full panel is back. The same switch is at the top of every page.</p>`;
    const h = sec.querySelector('h2'); sec.insertBefore(c, h ? h.nextSibling : sec.firstChild);
    c.querySelector('#lbsCk').onchange = e => set(e.target.checked);
  }

  // ------------------------------------------------------------------ switching
  function set(v) {
    v = !!v; const was = on; on = v;
    try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) {}
    if (v && !was) before = cur();
    if (!v) stripOpen = false;
    const onHome = cur() === 'home';
    pages(); paint();
    if (v && !was) { open('home'); home(); }
    if (!v && was && onHome) {
      if (!(before && before !== 'home' && usable(before) && open(before))) {
        const f = [...document.querySelectorAll('nav > button[data-page]')].find(b => !b.hidden && b.dataset.page !== 'home'); if (f) f.click();
      }
    }
    try { if (typeof toast === 'function') toast(v ? 'Simple mode is on. Switch it off at the top for the full panel.' : 'Simple mode is off. The full panel is back.'); } catch (e) {}
    // remember it for the install too (this PC or a signed-in owner; anywhere else the window still remembers)
    fetch('/api/x/simple', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({on: v})}).catch(() => {});
  }
  window.lbSimple = {get on() { return on; }, set};

  // ------------------------------------------------------------------ a page by its address: …/#page=models or …/#models
  function fromHash() {
    const m = /^#(?:page=)?([a-z0-9_-]{2,30})$/i.exec(location.hash || ''); if (!m) return false;
    const b = btn(m[1]); if (!b || (b.hidden && m[1] !== 'home')) return false;
    if (cur() !== m[1]) b.click();
    // a bare #models also makes the browser scroll to the page's own element: put the page back at its top
    const top = () => { const mn = document.querySelector('main'); if (mn && cur() === m[1] && mn.scrollTop < 60) mn.scrollTop = 0; };
    top(); setTimeout(top, 400); setTimeout(top, 1500);
    pages(); return true;
  }

  async function start() {
    if (!C) { try { C = await fetch('/api/x/simple').then(r => r.json()); if (stored == null) on = !!C.on; } catch (e) { C = {on: false, nav: [], names: {}}; } }
    if (!addHome()) { setTimeout(start, 300); return; }
    bar(); pages(); paint(); card();
    const n = nav(); let q = 0;
    new MutationObserver(() => { if (q) return; q = setTimeout(() => { q = 0; pages(); card(); if (on && cur() === 'home') home(); }, 60); }).observe(n, {childList: true, attributes: true, attributeFilter: ['hidden', 'aria-current'], subtree: true});
    const sb = $e('signBar'); if (sb) new MutationObserver(bar).observe(sb, {childList: true});
    setInterval(() => { bar(); paint(); card(); }, 2000);
    addEventListener('hashchange', fromHash);
    const named = /^#(?:page=)?[a-z0-9_-]{2,30}$/i.test(location.hash || '');
    if (on && !named) { open('home'); home(); }
    // a page named in the address opens once the panel has its first state (its pages read it), and once the page exists:
    // some pages are added a moment later by other scripts (Staff, Files, PC help)
    const ready = () => { try { return typeof S !== 'undefined' && S && !!S.hw; } catch (e) { return false; } };
    if (named) { let tries = 0; const t = setInterval(() => {
      if (++tries > 40) { clearInterval(t); if (on && cur() !== 'home' && !fromHash()) { open('home'); home(); } return; }
      if ((ready() || tries > 20) && fromHash()) clearInterval(t); }, 250); }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
