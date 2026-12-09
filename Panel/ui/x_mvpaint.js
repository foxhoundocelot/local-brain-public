// x_mvpaint.js - "6-view painting" card under the 3D engines card (Asset queue page if that tab is missing) (parts\89v_mvpaint.py, Nov 22): read-only progress of the
// paint jobs - auto on/off, what the backfill still has to paint, every job of this panel run (newest first) with its state,
// minutes so far, last log lines and the 4 check renders (click one for the full picture).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  function card() {
    let c = $e('mvpCard'); if (c) return c;
    const after = $e('s3dCard') || $e('bhCard') || $e('pcCard'); if (!after) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'mvpCard'; c.style.padding = '10px 14px';
    after.parentNode.insertBefore(c, after.nextSibling); return c;
  }
  const mins = t => { const m = /(\d\d):(\d\d)/.exec(t || ''); if (!m) return null;
    const d = new Date(); let a = d.getHours() * 60 + d.getMinutes() - (+m[1] * 60 + +m[2]); if (a < 0) a += 1440; return a; };
  const STATE = s => /^done/.test(s) ? '<span class="good">done</span>' : /^failed/.test(s) ? '<span class="err">failed</span>'
    : /^waiting/.test(s) ? '<span class="dim">' + esc(s) + '</span>' : '<span class="warnc">' + esc(s) + '</span>';
  let S = null, open = {};
  function draw() {
    const c = card(); if (!c || !S) return;
    const live = S.jobs.filter(j => j.live), done = S.jobs.filter(j => !j.live);
    const row = j => {
      const m = j.live ? mins(j.started) : null;
      const pics = j.pics.filter(p => p.f !== 'views.jpg').map(p =>
        `<a href="/api/x/mvpaint/pic?n=${encodeURIComponent(j.name)}&f=${p.f}&t=${p.t}" target="_blank"><img src="/api/x/mvpaint/pic?n=${encodeURIComponent(j.name)}&f=${p.f}&t=${p.t}" style="width:84px;height:84px;object-fit:contain;background:#eee;border-radius:4px;margin:2px"></a>`).join('');
      const views = j.pics.find(p => p.f === 'views.jpg');
      const key = j.name + j.started, isOpen = !!open[key];
      return `<li style="margin:4px 0"><b>${esc(j.name)}</b> ${STATE(j.state)}${m != null ? ' <span class="small dim">(' + m + ' min, a paint takes ~7-9)</span>' : ''}
        <span class="small dim">${j.install ? 'installs into the game' : 'test only'}${j.auto ? ', auto' : ''}${j.v2 ? ', v2 drawing' : ''} - started ${esc(j.started)}</span>
        ${j.error ? '<div class="small err">' + esc(j.error) + '</div>' : ''}
        <a class="small" href="#" data-k="${esc(key)}">${isOpen ? 'hide' : 'log + pictures'}</a>
        ${isOpen ? `<div class="small dim" style="white-space:pre-wrap;margin:2px 0">${esc(j.log.join('\n'))}</div>
          <div>${pics || '<span class="small dim">no check pictures yet</span>'}${views ? ` <a class="small" target="_blank" href="/api/x/mvpaint/pic?n=${encodeURIComponent(j.name)}&f=views.jpg&t=${views.t}">the 6 drawn views</a>` : ''}</div>` : ''}</li>`;
    };
    const bf = S.backfill || [];
    c.innerHTML = `<b>6-view painting</b> <span class="small dim">(repaints finished models from 6 views drawn by MV-Adapter on the 5060, one at a time; read-only here)</span>
      <div class="small" style="margin-top:4px">Auto: ${S.auto ? '<span class="good">on</span>' : '<span class="dim">off</span>'} &nbsp; 3D fill for unseen spots: ${esc(S.v2fill)}
        &nbsp; Backfill left: <b>${bf.length}</b>${bf.length ? ' <span class="dim">(next: ' + bf.slice(0, 4).map(esc).join(', ') + (bf.length > 4 ? ' ...' : '') + ')</span>' : ''}</div>
      ${live.length ? '<div class="small" style="margin-top:6px"><b>Now</b><ul style="margin:2px 0 0;padding-left:18px">' + live.map(row).join('') + '</ul></div>' : '<div class="small dim" style="margin-top:6px">Nothing painting right now.</div>'}
      ${done.length ? '<div class="small" style="margin-top:6px"><b>Finished this run</b> <span class="dim">(' + done.filter(j => j.state === 'done').length + ' done, ' + done.filter(j => j.state === 'failed').length + ' failed)</span><ul style="margin:2px 0 0;padding-left:18px">' + done.slice(0, 12).map(row).join('') + '</ul></div>' : ''}`;
    c.querySelectorAll('a[data-k]').forEach(a => a.onclick = e => { e.preventDefault(); open[a.dataset.k] = !open[a.dataset.k]; draw(); });
  }
  const shown = () => { const c = $e('mvpCard'); return !!(c && c.offsetParent); };          // its page (3D engines, or Asset queue) is open
  async function poll() {
    if (document.hidden || !($e('s3dCard') || $e('bhCard') || $e('pcCard')) || (S && !shown())) return;          // only while the card can be seen (the first poll fills it)
    try { const r = await fetch('/api/x/mvpaint'); if (r.ok) { S = await r.json(); draw(); } } catch (e) {}
  }
  poll(); setInterval(poll, 10000);
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page]')) setTimeout(poll, 100); });
})();
