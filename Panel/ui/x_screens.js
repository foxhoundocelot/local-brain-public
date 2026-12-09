// x_screens.js - the Screens tab (parts\94sc_screens.py, Dec 9 2026): see and use your other PCs' screens, Parsec-style.
// One card per PC with ONE big button. Everything drawn from data goes through esc(); buttons carry data-act.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); else if (bad) console.warn(m); };
  const put = (el, html) => { if (el && el._h !== html) { el._h = html; el.innerHTML = html; } };
  const isOn = () => { const w = $e('scWrap'); return !!w && w.offsetParent !== null; };
  let S = null, busy = '';

  async function get(u) { const r = await fetch(u); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status)); return j; }
  async function post(body) {
    const r = await fetch('/api/x/screens', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status));
    return j;
  }

  // where the viewer opens: this PC = http://127.0.0.1 (a secure page anyway); a Tailscale certificate = https on its name;
  // else the address this panel was opened with, plain http (home network)
  function viewerUrl(t) {
    const h = location.hostname;
    if (h === '127.0.0.1' || h === 'localhost') return 'http://127.0.0.1:' + t.port + t.path;
    if (t.tls_port && t.tls_host) return 'https://' + t.tls_host + ':' + t.tls_port + t.path;
    return 'http://' + h + ':' + t.port + t.path;
  }

  const CSS = `
#scWrap{max-width:1180px;margin:0 auto;padding:6px 4px 30px;font-size:14px;line-height:1.45}
#scWrap h1{font-size:22px;margin:0 0 4px} #scWrap .scSub{opacity:.75;margin:0 0 14px}
#scWrap .scCard{border:1px solid rgba(127,127,127,.35);border-radius:10px;padding:12px 14px;margin-bottom:12px;background:rgba(127,127,127,.06)}
#scWrap .scCard h2{font-size:15px;margin:0 0 8px}
#scWrap .scGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
#scWrap .scPc{border:1px solid rgba(127,127,127,.35);border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:8px;min-height:150px}
#scWrap .scPc.dim{opacity:.55}
#scWrap .scPc h3{margin:0;font-size:17px;display:flex;align-items:center;gap:8px}
#scWrap .scDot{width:11px;height:11px;border-radius:50%;background:#888;flex:0 0 auto}
#scWrap .scDot.ready{background:#3c3} #scWrap .scDot.pair{background:#3d6df2} #scWrap .scDot.setup{background:#e9a020} #scWrap .scDot.offline,#scWrap .scDot.hub,#scWrap .scDot.off,#scWrap .scDot.old{background:#777}
#scWrap .scSay{opacity:.8;flex:1}
#scWrap button.scBtn{padding:8px 14px;border-radius:8px;border:1px solid rgba(127,127,127,.5);background:rgba(127,127,127,.12);color:inherit;cursor:pointer;font:inherit;margin:2px 6px 2px 0}
#scWrap button.scBtn.big{font-size:16px;padding:11px 18px;background:#3d6df2;color:#fff;border-color:#3d6df2;width:100%}
#scWrap button.scBtn.stop{background:#c33;color:#fff;border-color:#c33;font-weight:600}
#scWrap button.scBtn:disabled{opacity:.45;cursor:default}
#scWrap .scTag{font-size:11.5px;padding:1px 8px;border-radius:9px;background:rgba(127,127,127,.2);margin-right:6px}
#scWrap .scWarn{color:#e9a020} #scWrap .scMuted{opacity:.7;font-size:12.5px}
#scWrap ol{margin:4px 0 0 18px;padding:0} #scWrap li{margin:3px 0} #scWrap code{font-size:12.5px}
#scWrap .scRow{display:flex;gap:10px;align-items:center;flex-wrap:wrap}`;

  function pcCard(p) {
    const dim = ['offline', 'hub', 'off', 'old'].includes(p.state);
    let btn = '';
    if (p.state === 'ready' || p.state === 'pair')
      btn = `<button class="scBtn big" data-act="open" data-id="${esc(p.id)}" ${busy || !S.on ? 'disabled' : ''}>${p.state === 'pair' ? 'Connect (first time)' : 'Connect'}</button>`;
    const st = p.setup && p.setup.ok === null ? `<div class="scMuted">Linking: ${esc(p.setup.step)}...</div>`
      : p.setup && p.setup.ok === false ? `<div class="scWarn">Linking stopped: ${esc(p.setup.note)}</div>` : '';
    const fw = p.firewall === 'open' ? '<div class="scWarn">Its firewall lets anyone reach Sunshine: run Screens-Setup-This-PC.bat on it again.</div>' : '';
    const extra = p.viewers ? `<span class="scTag">${p.viewers} viewing</span><button class="scBtn" data-act="end" data-id="${esc(p.id)}">End</button>` : '';
    const forget = p.state === 'ready' ? `<button class="scBtn" data-act="forget" data-id="${esc(p.id)}" title="Unpair this PC from the hub">Forget</button>` : '';
    return `<div class="scPc ${dim ? 'dim' : ''}"><h3><span class="scDot ${esc(p.state)}"></span>${esc(p.name)}${p.hub ? ' <span class="scTag">hub</span>' : ''}</h3>
      <div class="scSay">${esc(p.say)}</div>${st}${fw}${btn}<div class="scRow">${extra}${forget}</div></div>`;
  }

  function draw() {
    if (!S) return;
    const g = S.gateway || {};
    const head = `<div class="scCard"><div class="scRow" style="justify-content:space-between">
        <div><b>Screens is ${S.on ? 'ON' : 'off'}.</b> <span class="scMuted">Gateway: ${!g.installed ? 'not installed' : g.running ? 'running' : 'stopped'}${S.tls_host ? ' · away from home: https://' + esc(S.tls_host) : ''}</span>
          ${g.error ? `<div class="scWarn">${esc(g.error)}</div>` : ''}${S.door_err ? `<div class="scWarn">${esc(S.door_err)}</div>` : ''}</div>
        <div><button class="scBtn" data-act="${S.on ? 'off' : 'on'}">${S.on ? 'Turn off' : 'Turn on'}</button>
          <button class="scBtn" data-act="${S.hub_screen ? 'hub_off' : 'hub_on'}" title="Whether the hub's own screen shows up here">${S.hub_screen ? 'Hide the hub\'s own screen' : 'Show the hub\'s own screen'}</button>
          <button class="scBtn stop" data-act="stop_all" ${S.sessions && S.sessions.length ? '' : 'disabled'}>Stop all screens</button></div></div></div>`;
    const how = `<div class="scCard"><h2>Setting it up (once)</h2><ol>
        <li>On this hub: double-click <code>C:\\LocalAI\\Tools\\Screens-Setup.bat</code>, type <b>1</b> (installs the gateway), then <b>4</b> (opens the firewall to your home network and Tailscale only).</li>
        <li>On each Windows PC (this hub too, if you want its own screen): double-click <code>C:\\Neuron\\Screens-Setup-This-PC.bat</code>, type <b>1</b>, press <b>Yes</b> when Windows asks.</li>
        <li>On a Linux PC (the Chromebox): in its Neuron folder run <code>bash screens-setup.sh</code>.</li>
        <li>Come back here and press <b>Connect</b> on that PC.</li></ol>
        <p class="scMuted">Phone app / Brainstem: on the hub run Screens-Setup.bat and type <b>3</b> to allow that device. Away from home goes through Tailscale only; type <b>5</b> once for the smoothest picture there.</p></div>`;
    const ses = (S.sessions || []).length ? `<div class="scCard"><h2>Open right now</h2>${S.sessions.map(x =>
        `<div>${esc(x.who)} on <b>${esc(x.pc)}</b> from ${esc(x.where)} (${esc(x.from)}), ${esc(x.mins)} min${x.live ? '' : ' <span class="scMuted">(idle)</span>'}</div>`).join('')}</div>` : '';
    const pcs = (S.pcs || []).length ? `<div class="scGrid">${S.pcs.map(pcCard).join('')}</div>` : '<div class="scCard">No accepted Neuron PCs yet.</div>';
    put($e('scBody'), head + ses + pcs + how);
  }

  async function load() {
    try { S = await get('/api/x/screens'); draw(); }
    catch (e) { put($e('scBody'), '<div class="scCard">' + esc(e.message) + '</div>'); }
  }

  async function click(ev) {
    const b = ev.target.closest('[data-act]'); if (!b) return;
    const a = b.dataset.act, id = b.dataset.id || '';
    if (a === 'open') {
      const w = window.open('about:blank', '_blank');               // opened inside the click, so no pop-up blocker
      busy = id; draw();
      try {
        const t = await post({action: 'open', node: id});
        if (w) w.location = viewerUrl(t); else location.href = viewerUrl(t);
        say('Opening ' + t.pc + '...');
      } catch (e) { if (w) w.close(); say(e.message, true); }
      busy = ''; load(); return;
    }
    if (a === 'stop_all' && !confirm('Close every open screen now?')) return;
    if (a === 'forget' && !confirm('Unpair this PC from the hub? You can connect it again later.')) return;
    try { const j = await post({action: a, node: id}); if (j.message) say(j.message); } catch (e) { say(e.message, true); }
    load();
  }

  function add() {
    if ($e('screens')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'screens'; b.textContent = 'Screens';
    const after = nav.querySelector('button[data-page="neurons"]') || nav.querySelector('button[data-page="status"]') || nav.querySelector('button[data-page="chat"]');
    nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'screens';
    s.innerHTML = `<style>${CSS}</style><div id="scWrap"><h1>Screens</h1><p class="scSub">See and use your other PCs' screens, like Parsec: press Connect and that PC opens in a new window, with mouse, keyboard and game pads.</p><div id="scBody"></div></div>`;
    (document.querySelector('main') || document.body).appendChild(s);
    $e('scWrap').addEventListener('click', e => { click(e).catch(x => say(x.message, true)); });
    nav.addEventListener('click', e => { if (e.target.dataset && e.target.dataset.page === 'screens') setTimeout(load, 0); });
  }
  function start() { add(); load(); setInterval(() => { if (isOn()) load(); }, 4000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
