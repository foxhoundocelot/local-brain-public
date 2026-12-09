// x_k8s.js - k8s ideas round 1 (parts\94x_k8s_pcs.py, Dec 8 2026).
// Neurons page: "Rest a PC" card - every PC with Rest this PC / Back to work / Mark as off. Resting = it finishes what runs and
// takes nothing new (runner, Unity slots, Glia, pictures, Blender builds). Jobs page: "Waiting, and why" - one plain line per
// waiting runner request, Glia part and update.
// Round 2: each PC's labels (what it has, for jobs that pick any PC) and warnings under its name.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pill = (txt, col) => `<span style="display:inline-block;min-width:70px;text-align:center;padding:1px 8px;border-radius:9px;background:${col};color:#000;font-weight:600;font-size:12px">${esc(txt)}</span>`;
  const MODE = {work: ['at work', 'var(--good,#5fcf8c)'], rest: ['resting', 'var(--warn,#e8c547)'], off: ['off', '#888']};
  const mins = m => m == null ? '' : m < 1 ? 'just now' : m < 90 ? Math.round(m) + ' min' : (m / 60).toFixed(1) + ' h';
  function card(id, anchorSel) {
    let c = $e(id); if (c) return c;
    const sec = typeof anchorSel === 'string' ? $e(anchorSel) : anchorSel; if (!sec) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = id;
    if (id === 'k8Rest') { const top = $e('nrTop'); if (!top) return null; top.parentNode.insertBefore(c, top.nextSibling); }
    else { const h = sec.querySelector('h2'); if (h && h.nextSibling) sec.insertBefore(c, h.nextSibling.nextSibling || null); else sec.appendChild(c); }
    return c;
  }
  function drawRest(S) {
    const c = card('k8Rest', 'neurons'); if (!c || !S) return;
    const rows = (S.pcs || []).map(p => {
      const [word, col] = MODE[p.mode] || MODE.work;
      const left = p.mode !== 'work' ? (p.finishing && p.finishing.length ? `<b>${p.finishing.length} job${p.finishing.length > 1 ? 's' : ''} still finishing</b>: ${p.finishing.slice(0, 3).map(esc).join('; ')}` : 'nothing running: safe to switch off or update') : '';
      const btns = p.mode === 'work'
        ? `<button class="small" data-k8="rest" data-pc="${esc(p.key)}">Rest this PC</button> <button class="small" data-k8="off" data-pc="${esc(p.key)}" title="The PC is gone (at work, sold, broken). Same as resting, says it plainly.">Mark as off</button>`
        : `<button class="small" data-k8="work" data-pc="${esc(p.key)}">Back to work</button>`;
      return `<div style="display:grid;grid-template-columns:170px 86px 1fr auto;gap:8px;align-items:start;padding:5px 0;border-top:1px solid var(--line,#333)">
        <div><b>${esc(p.label)}</b>${p.online ? '' : ' <span class="small dim">offline</span>'}${(p.labels || []).length ? '<div class="small dim" title="Labels: what this PC has (from its capability check and site.json cluster.labels). A runner job with node any and needs picks PCs by these.">' + p.labels.map(esc).join(' &middot; ') + '</div>' : ''}${(p.warnings || []).length ? '<div class="small" style="color:var(--warn,#e8c547)" title="site.json cluster.warnings: jobs that pick any PC skip it unless they say ok_with">warning: ' + p.warnings.map(esc).join(', ') + '</div>' : ''}</div>${pill(word, col)}
        <div class="small">${p.mode !== 'work' ? (p.why ? esc(p.why) + ' - ' : '') + 'since ' + esc(String(p.since || '').slice(11, 16)) + '<div>' + left + '</div>' : '<span class="dim">' + (p.jobs ? p.jobs + ' job' + (p.jobs > 1 ? 's' : '') + ' running' : 'idle') + '</span>'}</div>
        <div style="white-space:nowrap">${btns}</div></div>`;
    }).join('');
    c.innerHTML = `<h3 style="margin-top:0">Rest a PC</h3>
      <p class="small dim" style="margin:0 0 6px">Before a reboot, a driver update or taking a laptop away: Rest this PC. It finishes what it is doing and gets nothing new (task runner, Unity builds, Glia, pictures, Blender builds). The asset queue has its own Pause.</p>
      ${S.error ? '<p class="small" style="color:var(--bad,#d78)">' + esc(S.error) + '</p>' : ''}${rows || '<p class="small dim">No PCs known yet.</p>'}`;
  }
  function drawWhy(S) {
    const sec = $e('jobs'); if (!sec || !S) return;
    const c = card('k8Why', sec); if (!c) return;
    const K = {runner: 'Task runner', glia: 'Glia part', update: 'Update'};
    const items = S.items || [];
    c.innerHTML = `<h3 style="margin-top:0">Waiting, and why <span class="small dim" style="font-weight:normal">(${items.length})</span></h3>` +
      (items.length ? items.map(i => `<div style="display:grid;grid-template-columns:110px 220px 1fr 70px;gap:8px;padding:4px 0;border-top:1px solid var(--line,#333)" class="small">
        <span class="dim">${esc(K[i.kind] || i.kind)}</span><b style="overflow:hidden;text-overflow:ellipsis">${esc(i.name)}${i.what ? ' <span class="dim">(' + esc(i.what) + ')</span>' : ''}</b>
        <span>${esc(i.why)}</span><span class="dim">${esc(mins(i.mins))}</span></div>`).join('') : '<p class="small dim" style="margin:4px 0">Nothing is waiting.</p>');
  }
  const shown = id => { const s = $e(id); return s && (s.classList.contains('show') || s.offsetParent !== null); };
  async function load() {
    try {
      if (shown('neurons')) { const r = await fetch('/api/x/pcs'); if (r.ok) drawRest(await r.json()); }
      if (shown('jobs')) { const r = await fetch('/api/x/why'); if (r.ok) drawWhy(await r.json()); }
    } catch (e) {}
  }
  document.addEventListener('click', async e => {
    const t = e.target.closest && e.target.closest('#k8Rest [data-k8]');
    if (!t) { const n = e.target.closest && e.target.closest('nav [data-page="neurons"], nav [data-page="jobs"]'); if (n) setTimeout(load, 300); return; }
    const mode = t.dataset.k8; let why = '';
    if (mode !== 'work') { why = prompt(mode === 'rest' ? 'Why is it resting? (e.g. driver update, reboot, taking it to work)' : 'Why is it off?', ''); if (why === null) return; }
    t.disabled = true;
    try {
      const r = await fetch('/api/x/pcs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({pc: t.dataset.pc, mode, why})});
      const j = await r.json().catch(() => ({}));
      if (typeof toast === 'function') toast(j.message || j.error || '', !r.ok);
      if (r.ok) drawRest(j);
    } catch (err) {} finally { t.disabled = false; }
  });
  setInterval(load, 5000); setTimeout(load, 1000);
})();
