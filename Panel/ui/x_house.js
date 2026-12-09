// x_house.js - "House runners" card on the Neurons page (parts\89zzzzzzz_house.py, Nov 30): the Surface and the owner's phone
// keep an eye on the hub. Who watches, when each last checked, what the hub's services look like, outages they saw.
// Looks only: nothing here changes anything.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pill = (txt, col) => `<span style="display:inline-block;min-width:64px;text-align:center;padding:1px 8px;border-radius:9px;background:${col};color:#000;font-weight:600;font-size:12px">${esc(txt)}</span>`;
  const ago = s => s == null ? 'never' : s < 90 ? s + ' s ago' : s < 5400 ? Math.round(s / 60) + ' min ago' : (s / 3600).toFixed(1) + ' h ago';
  const NAMES = {comfy: 'ComfyUI', chat: 'Chat AI', queue: 'Asset queue', panel: 'Panel'};
  function card() {
    let c = $e('hrCard'); if (c) return c;
    const after = $e('cbCard') || $e('nrTop'); if (!after) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'hrCard';
    after.parentNode.insertBefore(c, after.nextSibling); return c;
  }
  function row(r) {
    const p = !r.on ? pill('off', 'var(--lc-idle,#7a8fb8)') : r.late ? pill('quiet', 'var(--warn,#e8c547)') : pill('watching', 'var(--good,#7c7)');
    const kind = r.kind === 'phone' ? 'phone' + (r.away ? ', away (Tailscale)' : '') + (r.charging === false ? ', not charging' : '') : 'Neuron, every ' + (r.every_s || 60) + ' s';
    const ch = r.chores || null;
    let chores = '';
    if (ch) {
      const pings = (ch.pings || []).map(x => `<code style="margin-right:4px;${x.ok ? '' : 'color:var(--bad,#d78)'}">${esc(x.pc)} ${x.ok ? (x.ms != null ? esc(x.ms) + ' ms' : 'ok') : 'no answer'}</code>`).join('');
      const share = ch.share_ok === false ? '<span style="color:var(--bad,#d78)">share not reachable</span>'
                  : ch.share_free_gb != null ? 'share ' + esc(ch.share_free_gb) + ' GB free' : '';
      chores = `<div class="small dim">Checks for the hub (${esc(ch.at)}): ${pings || 'no Neurons pinged'}${share ? ' &middot; ' + share : ''}</div>`;
    }
    return `<div style="display:grid;grid-template-columns:170px 86px 1fr;gap:8px;align-items:start;padding:5px 0;border-top:1px solid var(--line,#333)">
      <div><b>${esc(r.name)}</b><div class="small dim">${esc(kind)}</div></div>${p}
      <div class="small">last check ${esc(ago(r.age_s))}${r.last ? ' <span class="dim">(' + esc(r.last) + ')</span>' : ''}${chores}</div></div>`;
  }
  function draw(S) {
    const c = card(); if (!c || !S) return;
    const R = S.runners || [], H = (S.health || {}).services || {};
    const svc = Object.keys(NAMES).filter(k => H[k]).map(k => {
      const v = H[k], col = v.up ? 'var(--good,#7c7)' : v.up === false ? 'var(--bad,#d78)' : 'var(--lc-idle,#7a8fb8)';
      return `<span style="margin-right:12px"><span style="color:${col}">&#9679;</span> ${esc(NAMES[k])} ${v.up ? 'up' : v.up === false ? 'down' : '?'}${k === 'queue' && v.paused ? ' (paused)' : ''} <span class="dim">since ${esc(String(v.since || '').slice(11) || v.since)}</span></span>`;
    }).join('');
    const disks = ((S.health || {}).disks || []).map(d => `${esc(d.d)}: ${esc(d.free)} GB free`).join(', ');
    const outs = (S.outages || []).map(o => `<div class="small"><b>${esc(o.who)}</b>: ${o.what === 'dell' ? 'Dell' : 'hub'} down ${esc(o.from)} to ${esc(o.to || '?')}${o.note ? ' <span class="dim">' + esc(o.note) + '</span>' : ''}</div>`).join('');
    c.innerHTML = `<h3 style="margin-top:0">House runners <span class="small dim" style="font-weight:normal">(updated ${esc(String(S.at || '').slice(11))})</span></h3>
      <p class="small dim" style="margin:0 0 6px">The Surface and your phone check that the hub is up and tell you when it is not (only for the panel / Dell being down). Quiet hours ${esc(S.quiet)}: alarms wait until morning.
        They watch only: no jobs${S.work ? ' (<b>house_runners_work is on: they get jobs too</b>)' : ''}, no restarts.</p>
      <div class="small" style="margin:0 0 6px">${svc}${disks ? '<span class="dim">' + disks + '</span>' : ''}</div>
      ${R.map(row).join('') || '<p class="small dim" style="margin:4px 0">No house runner yet. On the Surface: <code>house_runner = yes</code> in neuron.ini (needs the Neuron that knows it). On your phone: "Watch the hub" in the phone app (next phone build).</p>'}
      <div style="margin-top:8px"><b class="small">Outages seen</b> <span class="small dim">(${(S.outages_today || []).length} today)</span>${outs || '<div class="small dim">None so far.</div>'}</div>`;
  }
  async function load() {
    const sec = $e('neurons'); if (!sec || !(sec.classList.contains('show') || sec.offsetParent !== null)) return;
    try { const r = await fetch('/api/x/house'); if (r.ok) draw(await r.json()); } catch (e) {}
  }
  setInterval(load, 10000); setTimeout(load, 1100);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav [data-page="neurons"]'); if (b) setTimeout(load, 350); });
})();
