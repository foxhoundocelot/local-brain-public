// x_kremote.js - Dec 9 2026 (88r_kiosk_remote.py): the "Kiosk remote (tablet)" card on the Neurons page, under the Phone app card.
// "Add a kiosk remote" makes a one-time code + QR; the tablet opens the remote page and types the code once. Revoke here.
// Tools\Kiosk-Remote-Pair.bat opens the panel with ?kremote=1, which opens the code window by itself.
(function () {
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  async function call(body) {
    const r = await fetch('/api/x/kiosk-remote', body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || 'HTTP ' + r.status); return j;
  }
  function popup(c) {
    const sh = document.createElement('div');
    sh.style.cssText = 'position:fixed;inset:0;background:#000c;z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px';
    sh.innerHTML = `<div style="background:var(--panel,#1c2733);border:1px solid var(--line,#33465a);border-left:14px solid #ff9900;border-radius:14px;max-width:640px;width:100%;padding:18px 22px">
      <h3 style="margin:0 0 8px;color:#ff9900">Add a kiosk remote (tablet)</h3>
      <ol style="margin:0 0 10px 18px;padding:0;line-height:1.5">
        <li>On the tablet, connect to the <b>home Wi-Fi</b>.</li>
        <li>Scan this QR code with the tablet's camera, or open Chrome and type:<br><b style="font-size:17px">${E(c.url)}</b></li>
        <li>Type this code if it asks (good for ${c.minutes} minutes, one tablet):</li></ol>
      <div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap"><div style="width:220px;height:220px;border-radius:8px;overflow:hidden;background:#fff">${c.qr || ''}</div>
        <div style="font-size:34px;font-weight:700;letter-spacing:6px">${E(c.code)}</div></div>
      <p class="dim" style="margin:10px 0">Tip: in Chrome on the tablet, menu &gt; <b>Add to Home screen</b> gives it a full-screen icon.</p>
      <button class="btn go" data-x="1">Done</button></div>`;
    const svg = sh.querySelector('svg'); if (svg) { svg.setAttribute('width', '220'); svg.setAttribute('height', '220'); }
    sh.onclick = e => { if (e.target === sh || e.target.dataset.x) { sh.remove(); draw(); } };
    document.body.appendChild(sh);
  }
  async function add() { try { popup(await call({action: 'code'})); } catch (e) { alert(e.message); } }
  let busy = false;
  async function draw() {
    const ph = document.getElementById('phoneCard'); if (!ph || busy) return;
    let c = document.getElementById('kremoteCard');
    if (!c) { c = document.createElement('div'); c.className = ph.className || 'card'; c.id = 'kremoteCard'; ph.after(c); }
    if (c.contains(document.activeElement) && document.activeElement !== document.body) return;
    busy = true; let d;
    try { d = await call(); } catch (e) { busy = false; return; }
    busy = false;
    c.innerHTML = `<h3 style="margin-top:0">Kiosk remote (tablet)</h3><div class="small">
      <p class="note" style="margin:0 0 6px">A tablet on the home Wi-Fi that controls the wall status panel: which page it shows, screen, brightness, night mode,
      page rotation, and your own watch tabs. It opens in Chrome from the Neuron door (port ${d.port}${d.door_on ? '' : ', <b style="color:var(--bad)">off: turn Neurons on</b>'}).</p>
      <button class="btn go" id="krAdd">Add a kiosk remote</button><span class="dim"> ${d.tabs.length} watch tab${d.tabs.length === 1 ? '' : 's'}</span>
      ${d.remotes.length ? '<div style="margin-top:8px">' + d.remotes.map(r => `<div class="acts" style="gap:6px;margin-top:4px"><span style="flex:1">${E(r.name)}
        <span class="dim">paired ${E(r.created)}${r.last_used ? ', last used ' + E(r.last_used) + ' (' + E(r.last_ip) + ')' : ''}</span></span>
        <button class="btn sm" data-krrm="${E(r.id)}">Revoke</button></div>`).join('') + '</div>' : '<div class="dim" style="margin-top:6px">No remote paired yet.</div>'}</div>`;
    c.querySelector('#krAdd').onclick = add;
    c.querySelectorAll('[data-krrm]').forEach(b => b.onclick = async () => {
      if (!confirm('Revoke this remote? It stops working at once.')) return;
      try { await call({action: 'revoke', id: b.dataset.krrm}); draw(); } catch (e) { alert(e.message); } });
  }
  setInterval(draw, 5000); setTimeout(draw, 1500);
  if (/[?&]kremote=1/.test(location.search)) {
    const go = () => { const b = document.querySelector('nav button[data-page="neurons"]'); if (b) b.click(); add(); };
    setTimeout(go, 1200);
  }
})();
