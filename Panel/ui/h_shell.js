/* Local-Brain "new look" shell (h_shell.js). Moves nothing out of its place in the page's code: the nav buttons stay
   direct children of <nav> (add-ons insert next to them), they are only grouped visually with CSS "order".
   Classic look: the link at the bottom of the page list, or ?classic=1 (new look: ?classic=0). Kept per window in localStorage lbLook. */
(function () {
  const DEFAULT_NEW = true;           // which look a window gets when it has never chosen (flip to true once the new look is checked)
  const Q = new URLSearchParams(location.search);
  // repo split (Nov 27): the owner's account name comes from site.json through panel.html's <meta name="lb-account"> (⟨ACCOUNT⟩)
  function lbAccount() { const m = document.querySelector('meta[name="lb-account"]'); const v = m && m.content; return v && v.indexOf('⟨') < 0 ? v : 'Owner'; }
  if (Q.get('classic') === '1') try { localStorage.setItem('lbLook', 'classic'); } catch (e) {}
  if (Q.get('classic') === '0') try { localStorage.setItem('lbLook', 'new'); } catch (e) {}
  // Dec 4: fourth look "synthwave" (black + purples, neon, cut-corner / slanted shapes, h_synthwave.css), same rules.
  // Dec 4: third look "redoubt" (I.S.S. Redoubt colours, h_redoubt.css). Off unless chosen; kept per window like the others.
  // Dec 4 (modular-core): "dark" and "light" = the plain looks (h_plain.css) for people who do not want the sci-fi style
  if (['new', 'classic', 'redoubt', 'synthwave', 'dark', 'light'].includes(Q.get('look'))) try { localStorage.setItem('lbLook', Q.get('look')); } catch (e) {}
  let look = ''; try { look = localStorage.getItem('lbLook') || ''; } catch (e) {}
  // a window that never chose: the install's default (window.LB_LOOK_DEFAULT from 05_ext.py: site.json ui.look, or Plain dark
  // on an install that saved a style; '' on a hub from before the styles = the new look as before)
  if (!look && ['dark', 'light', 'new', 'redoubt', 'synthwave', 'classic'].includes(window.LB_LOOK_DEFAULT)) look = window.LB_LOOK_DEFAULT;
  // Chat-only window (H2): ?embed=chat shows just the new Chat page, filling the window. &node=1 = opened from a Neuron
  // through the hub's relay (hides what cannot work from another PC). Remembered for this tab; ?embed=0 leaves it.
  let embed = '';
  try {
    if (Q.get('embed') === 'chat') sessionStorage.setItem('lbEmbed', Q.get('node') === '1' ? 'node' : 'chat');
    if (Q.get('embed') === '0') sessionStorage.removeItem('lbEmbed');
    embed = sessionStorage.getItem('lbEmbed') || '';
  } catch (e) { if (Q.get('embed') === 'chat') embed = Q.get('node') === '1' ? 'node' : 'chat'; }
  if (!look && ['new', 'redoubt', 'synthwave', 'dark', 'light'].includes(Q.get('look'))) look = Q.get('look');   // storage blocked: still honour ?look=
  const classic = embed ? false : look ? look === 'classic' : !DEFAULT_NEW;
  const redoubt = !classic && look === 'redoubt';
  const synth = !classic && look === 'synthwave';
  const plain = !classic && (look === 'dark' || look === 'light') ? look : '';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const nav = () => document.querySelector('nav');
  const open = p => { const b = document.querySelector(`nav button[data-page="${p}"]`); if (b) b.click(); };

  function lookSwitch() {          // links in the nav footer to the looks you are not on (new / Redoubt / Synthwave / classic)
    const f = document.getElementById('navFoot'); if (!f || document.getElementById('lbLookSw')) return;   // the footer comes from portable.js a moment later: retried below
    const cur = classic ? 'classic' : redoubt ? 'redoubt' : synth ? 'synthwave' : plain || 'new';
    const names = {dark: 'Plain dark', light: 'Plain white', new: classic ? 'Switch to the Sci-fi look' : 'Sci-fi look', redoubt: 'Redoubt look',
                   synthwave: 'Synthwave look', classic: 'Classic look'};
    const box = document.createElement('div'); box.id = 'lbLookSw'; box.style.cssText = 'display:block;margin-top:4px';
    ['classic', 'new', 'redoubt', 'synthwave', 'dark', 'light'].filter(k => k !== cur).forEach(k => {
      const a = document.createElement('a'); a.href = '#'; a.textContent = names[k];
      a.onclick = e => { e.preventDefault(); try { localStorage.setItem('lbLook', k); } catch (x) {} location.href = location.pathname; };
      box.appendChild(a);
    });
    // one link per line in the side list; one line when the list is a top row (narrow window, panel.html keeps that row one button high)
    const st = document.createElement('style'); st.textContent = '#lbLookSw a{display:block}#lbLookSw a+a{margin-top:2px}@media (max-width:900px){#lbLookSw a{display:inline}#lbLookSw a+a{margin:0 0 0 10px}}';
    box.appendChild(st); f.appendChild(box);
  }
  if (classic) { const t = setInterval(() => { if (document.getElementById('navFoot')) { clearInterval(t); lookSwitch(); } }, 500); setTimeout(() => clearInterval(t), 20000); return; }

  document.documentElement.classList.add('lb-shell');
  if (embed) document.documentElement.classList.add('lb-embed');
  if (embed === 'node') document.documentElement.classList.add('lb-node');
  if (redoubt) {
    document.documentElement.classList.add('lb-redoubt');
    if (!document.querySelector('link[href^="/ui/h_redoubt.css"]')) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/ui/h_redoubt.css?v=1'; document.head.appendChild(l); }
  }
  if (plain) {
    document.documentElement.classList.add('lb-plain', 'lb-plain-' + plain);
    if (!document.querySelector('link[href^="/ui/h_plain.css"]')) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/ui/h_plain.css?v=3'; document.head.appendChild(l); }
  }
  if (synth) {
    document.documentElement.classList.add('lb-synth');
    if (!document.querySelector('link[href^="/ui/h_synthwave.css"]')) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/ui/h_synthwave.css?v=1'; document.head.appendChild(l); }
  }
  ['/h/shell.css', '/h/chat.css'].forEach(u => { if (document.querySelector(`link[href^="${u}"]`)) return; const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = u + '?v=2'; document.head.appendChild(l); });

  // Dec 2 (night-ui): regrouped from Panel/nav-use.json (opens per tab, newest weigh more). MAKE stays first because Make and
  // Asset queue are pinned first by the owner (NAV_PINNED in parts\85_portable.py); inside a group "sort by use" orders the buttons.
  // Tabs opened less than about twice lately sit in MORE, folded shut (click the heading; remembered per window in lbMoreOpen).
  // A tab that is open always shows, even inside a shut MORE. A tab in no list (a new add-on) lands in OTHER, which is never folded.
  const GROUPS = [
    ['MAKE', '#FF9900', ['make', 'queue', 'engines3d', 'cards', 'projects', 'code', 'studio', 'pictures']],
    ['TALK', '#CC99CC', ['chat', 'room', 'staff', 'handoffs', 'agents', 'memory', 'skills']],
    ['CLUSTER', '#99CCFF', ['neurons', 'status', 'services', 'jobs', 'files', 'pchelp', 'models', 'browser']],
    ['WATCH', '#FFCC99', ['tokens', 'usage', 'aitools']],
    ['OTHER', '#FF2BD6', []],
    ['MORE', '#9999FF', ['library', 'night', 'comfyui', 'lmstudio', 'features', 'plugins', 'about', 'paid', 'users']]
  ];
  const OTHER = 4, MORE = 5;
  const groupOf = p => { const i = GROUPS.findIndex(g => g[2].includes(p)); return i < 0 ? OTHER : i; };
  let moreOpen = false; try { moreOpen = localStorage.getItem('lbMoreOpen') === '1'; } catch (e) {}
  function setMore(on) {
    moreOpen = on; try { localStorage.setItem('lbMoreOpen', on ? '1' : '0'); } catch (e) {}
    const n = nav(); if (n) n.classList.toggle('lbMoreShut', !on);
    const h = document.querySelector('.lbGrp[data-g="' + MORE + '"]'); if (h) h.setAttribute('aria-expanded', on);
  }

  function build() {
    const n = nav(); if (!n) return;
    const main = document.getElementById('main');
    if (main && !document.getElementById('lbRail')) { const r = document.createElement('div'); r.id = 'lbRail'; r.setAttribute('aria-label', 'Cluster'); main.insertBefore(r, main.firstChild); }
    if (!document.getElementById('lbBrand')) {
      n.insertAdjacentHTML('afterbegin',
        `<div id="lbBrand" style="order:-60"><span class="ic" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 3 3h1V3z"/><path d="M15 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 3h-1V3z"/></svg></span><span><b>LOCAL-BRAIN</b><small id="lbHub">Hub</small></span></div>
         <div id="lbCount" style="order:-50"><button type="button" data-go="agents" title="Agent tasks waiting for your Allow"><b id="lbWait">-</b><span>WAITING</span></button><button type="button" data-go="neurons" title="PCs working on a job right now"><b id="lbWork">-</b><span>WORKING</span></button><button type="button" data-go="neurons" title="PCs online in the cluster"><b id="lbOnl">-</b><span>ONLINE</span></button></div>`);
      GROUPS.forEach((g, i) => n.insertAdjacentHTML('beforeend', i === MORE
        ? `<div class="lbGrp lbFold" data-g="${i}" role="button" tabindex="0" aria-expanded="false" title="Tabs used less often: click to show or hide" style="--gc:${g[1]};order:${i * 100}">${g[0]}<span class="lbN"></span></div>`
        : `<div class="lbGrp" data-g="${i}" style="--gc:${g[1]};order:${i * 100}">${g[0]}</div>`));
      const fold = n.querySelector('.lbFold');
      fold.onclick = () => setMore(!moreOpen);
      fold.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setMore(!moreOpen); } };
      setMore(moreOpen);
      n.insertAdjacentHTML('beforeend', `<div id="lbMode" role="group" aria-label="Mode" style="order:-45"><button type="button" data-m="offline" title="Nothing leaves this PC">LOCAL</button><button type="button" data-m="free" title="Adds free internet services only">FREE</button><button type="button" data-m="hybrid" title="Adds your paid subscriptions too">HYBRID</button></div>
        <div id="lbMe" style="order:9200"><i id="lbMeI">${lbAccount().split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase()}</i><span id="lbMeN">${lbAccount()}</span></div>`);
      n.querySelector('#lbCount').onclick = e => { const b = e.target.closest('button[data-go]'); if (b) open(b.dataset.go); };
      n.querySelector('#lbMode').onclick = e => {              // presses the strip's own (hidden) mode button: same code path as before
        const b = e.target.closest('button[data-m]'); if (!b) return;
        const real = document.querySelector(`#strip [data-mode="${b.dataset.m}"]`); if (real) real.click();
      };
    }
    order();
    lookSwitch(); const lt = setInterval(() => { lookSwitch(); order(); if (document.getElementById('lbLookSw')) clearInterval(lt); }, 500); setTimeout(() => clearInterval(lt), 30000);
  }

  function order() {          // group the buttons; inside a group keep the DOM order (= "sort by use" when that is on)
    const n = nav(); if (!n) return;
    const idx = {};
    [...n.querySelectorAll(':scope > button[data-page]')].forEach(b => {
      const p = b.dataset.page; let g = groupOf(p); if (p === 'firstrun') g = -1;
      idx[g] = (idx[g] || 0) + 1; b.style.order = g < 0 ? -40 : g * 100 + idx[g];
      if (g === MORE) b.dataset.more = '1'; else delete b.dataset.more;
    });
    n.querySelectorAll('.lbGrp').forEach(h => { const g = +h.dataset.g; h.style.display = (idx[g] || 0) ? '' : 'none';
      const c = h.querySelector('.lbN'); if (c) c.textContent = idx[g] || ''; });
    const now = document.getElementById('navNow'); if (now) now.style.order = 9000;
    const foot = document.getElementById('navFoot'); if (foot) foot.style.order = 9300;
  }

  const SHORT = [[/cortex|z440/i, 'Z440', 'CORTEX'], [/shop|cerebellum/i, 'SHOP', 'R7'], [/thin|gf75/i, 'THIN', 'GF75'], [/surface/i, 'SURF', 'ARM'], [/am5|5060/i, 'AM5', '5060'], [/ge76/i, 'MSI', 'GE76'], [/robot/i, 'COBL', 'ROBOT'], [/m15/i, 'M15', '2060']];
  const TC = ['#CC99CC', '#99CCFF', '#9999FF', '#FFCC99', '#CC99CC', '#99CCFF', '#FFCC99', '#9999FF'];
  function label(x) { const t = (x.profile_title || '') + ' ' + (x.name || ''); for (const s of SHORT) if (s[0].test(t)) return [s[1], s[2]];
    return [(x.name || '?').replace(/^DESKTOP-|^LAPTOP-/, '').slice(0, 5), 'PC']; }

  async function rail() {
    const r = document.getElementById('lbRail'); if (!r) return;
    let d; try { d = await fetch('/api/nodes').then(x => x.json()); } catch (e) { return; }
    const nodes = d.nodes || []; const hub = (d.hub && d.hub.name) || 'Hub';
    let h = `<div class="elbow">NODES</div><button type="button" class="tile" data-n="" style="--tc:#FF9900;--dc:#33CC66" title="${esc(hub)} - this PC, the hub" aria-label="${esc(hub)}, the hub"><i></i><b>DELL</b><small>HUB</small></button>`;
    let busy = 0, onl = 1;
    nodes.forEach((x, i) => {
      const [a, b] = label(x); const dc = !x.online ? '#6E6A80' : x.busy ? '#99CCFF' : x.usable === false ? '#FF9900' : '#33CC66';
      if (x.online) onl++; if (x.online && x.busy) busy++;
      const st = !x.online ? 'offline' : x.busy ? 'busy' : x.usable === false ? 'online, not taking jobs' + (x.problem ? ': ' + x.problem : '') : 'online';
      h += `<button type="button" class="tile${x.online ? '' : ' off'}" data-n="${esc(x.id)}" style="--tc:${TC[i % TC.length]};--dc:${dc}" title="${esc(x.profile_title || x.name)} - ${esc(st)}" aria-label="${esc(a)}, ${esc(st)}"><i></i><b>${esc(a)}</b><small>${esc(b)}</small></button>`;
    });
    h += `<button type="button" class="add" title="Add a PC (pairing is on the Neurons page)" aria-label="Add a PC">+</button><div class="foot"></div>`;
    r.innerHTML = h;
    r.onclick = e => { if (e.target.closest('.tile,.add')) open('neurons'); };
    const set = (id, v) => { const el = document.getElementById(id); if (el) { el.textContent = v; el.parentNode.classList.toggle('zero', !v); } };
    set('lbWork', busy); set('lbOnl', onl + '/' + (nodes.length + 1));
    const hb = document.getElementById('lbHub'); if (hb) hb.textContent = 'Hub · ' + hub;
  }

  function tick() {          // counters and mode from the page's own state (S), every 2 s like the rest
    try {
      if (typeof S !== 'undefined' && S) {
        const w = (S.agents && S.agents.waiting) || 0; const el = document.getElementById('lbWait');
        if (el) { el.textContent = w; el.parentNode.classList.toggle('zero', !w); }
        const md = S.mode || (S.online ? 'hybrid' : 'offline');
        document.querySelectorAll('#lbMode button').forEach(b => { const c = b.dataset.m === md; b.classList.toggle('cur', c); b.setAttribute('aria-pressed', c); });
      }
      if (typeof WS !== 'undefined' && WS && WS.user) {
        const nm = WS.user === (window.LB_OWNER_ID || 'owner') ? lbAccount() : WS.user; const n = document.getElementById('lbMeN'); if (n) n.textContent = nm;
        const i = document.getElementById('lbMeI'); if (i) i.textContent = nm.split(/\s+/).map(s => s[0]).join('').slice(0, 2).toUpperCase();
      }
    } catch (e) {}
  }

  function startEmbed() {          // chat only: no rail, groups or counters; open the Chat page and keep it open
    const go = () => { const sec = document.getElementById('chat');
      if (sec && !sec.classList.contains('show')) open('chat'); };
    go(); const t = setInterval(go, 400); setTimeout(() => clearInterval(t), 15000);
    // a link inside the chat (side panel buttons, toasts) must not strand the window on a page it cannot leave
    document.addEventListener('click', e => { if (e.target.closest('nav button[data-page]:not([data-page="chat"])')) setTimeout(go, 50); }, true);
    if (embed === 'node') {          // in a Neuron window: the workspace comes from that window's Users tab (sent with postMessage)
      try { if (!localStorage.getItem('lb-ws') && typeof WS !== 'undefined' && WS.user !== 'guest') { if (typeof wsSwitch === 'function') wsSwitch('guest', ''); else { WS.user = 'guest'; WS.pin = ''; } } } catch (e) {}   // via wsSwitch so the "Chatting as" line and the chat list follow
      addEventListener('message', e => {
        if (e.source !== window.parent) return; let o; try { o = new URL(e.origin); } catch (x) { return; }
        if (!['127.0.0.1', 'localhost'].includes(o.hostname)) return;
        const w = e.data && e.data.lbWs; if (!w || typeof w.user !== 'string') return;
        if (typeof WS !== 'undefined' && typeof wsSwitch === 'function' && (WS.user !== w.user || WS.pin !== (w.pin || ''))) wsSwitch(w.user, w.pin || '');
      });
      try { window.parent.postMessage({lbReady: 1}, '*'); } catch (e) {}
    }
  }
  function start() {
    if (embed) { startEmbed(); return; }
    build(); rail(); tick();
    setInterval(tick, 2000); setInterval(rail, 10000);
    new MutationObserver(ms => { if (ms.some(m => [...m.addedNodes].some(x => x.tagName === 'BUTTON'))) order(); }).observe(nav(), {childList: true});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
