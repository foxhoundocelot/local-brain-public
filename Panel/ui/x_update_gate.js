// x_update_gate.js - the update strip at the top of the panel (parts\94z_update_gate.py, Dec 7 2026).
// Shows only when something is going on: an update waiting at the gate (and what it waits for), an update on disk waiting for
// Apply, a hold the owner set ("I'm testing"), or a handoff that failed. Buttons: Hold updates / Lift hold, Apply, Restart now, Cancel.
// Dec 8 (k8s round 1): a merge cut off by a crash shows in red with a Check button (it looks at git and says what to do).
(function () {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let S = null, shut = '';
  function bar() {
    let b = document.getElementById('ugBar'); if (b) return b;
    b = document.createElement('div'); b.id = 'ugBar';
    b.style.cssText = 'display:none;margin:6px 12px;padding:6px 10px;border:1px solid var(--line,#444);border-left:4px solid var(--warn,#e8c547);border-radius:6px;font-size:13px;background:var(--card,rgba(0,0,0,.25))';
    const main = document.querySelector('main') || document.body;
    main.insertBefore(b, main.firstChild); return b;
  }
  const btn = (a, label, extra) => `<button class="small" data-ug="${a}" ${extra || ''} style="margin-left:6px">${esc(label)}</button>`;
  function draw() {
    const b = bar(); if (!S) { b.style.display = 'none'; return; }
    const p = S.pending, lines = [];
    let col = 'var(--warn,#e8c547)';
    if (p) {
      const what = `<b>${esc(p.what)}</b> <span class="dim">(since ${esc(p.at)})</span>`;
      if (S.state === 'ready') lines.push(`Update ready: ${what}. It goes in when you press Apply (then it still waits until nothing is running).${btn('apply', 'Apply')}${btn('cancel', 'Not now')}`);
      else if (S.state === 'handing over' || S.state === 'merging') lines.push(`${what}: ${S.state === 'merging' ? 'merging' : 'restarting'} now…`);
      else lines.push(`${what} waits for: ${(S.waiting_for || []).map(esc).join('; ') || 'checking…'}` +
                      `${S.drain ? '<div class="small dim">No new Neuron pictures / shapes start until it is in; running ones finish.</div>' : ''}` +
                      `<div style="margin-top:3px">${btn('now', 'Restart now')}${btn('cancel', 'Cancel')}` +
                      `${(S.waiting_for || []).some(w => /^hub work: /.test(w)) ? btn('skipwork', "Don't wait for hub work", 'title="Hub work is its own program: a restart does not stop it, but a script that talks to Local-Brain can fail a call while it restarts. This update then goes in without waiting for it."') : ''}</div>`);
    } else if (S.state === 'handing over' || S.state === 'merging') lines.push('Restarting…');
    if (S.hold_until) lines.push(`Updates held until <b>${esc(S.hold_until)}</b> (you are testing).${btn('unhold', 'Lift hold')}`);
    else if (p) lines.push(`<span class="small dim">Testing something the hub can't see?</span>${btn('hold', 'Hold updates 2 h', 'data-h="2"')}`);
    if (S.cutoff) { col = 'var(--bad,#d78)'; lines.push(`<span style="color:var(--bad,#d78)">${esc(S.error || 'A merge was cut off.').replace(/\n/g, '<br>')}</span>${btn('check', 'Check')}`); }
    else if (S.error && S.error !== shut) { col = 'var(--bad,#d78)'; lines.push(`<span style="color:var(--bad,#d78)">${esc(S.error).replace(/\n/g, '<br>')}</span>${btn('dismiss', 'OK')}`); }
    if (!lines.length) { b.style.display = 'none'; return; }
    b.style.borderLeftColor = col; b.innerHTML = lines.map(l => `<div style="margin:2px 0">${l}</div>`).join(''); b.style.display = 'block';
  }
  async function load() {
    try { const r = await fetch('/api/x/update-gate'); if (r.ok) { S = await r.json(); draw(); } } catch (e) {}
  }
  document.addEventListener('click', async e => {
    const t = e.target.closest && e.target.closest('#ugBar [data-ug]'); if (!t) return;
    const a = t.dataset.ug;
    if (a === 'dismiss') { shut = S && S.error; draw(); return; }
    t.disabled = true;
    try {
      const r = await fetch('/api/x/update-gate', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: a, hours: Number(t.dataset.h || 2)})});
      const j = await r.json().catch(() => ({}));
      if (typeof toast === 'function') toast(j.message || j.error || '', !r.ok);
      if (r.ok) { S = j; draw(); }
    } catch (err) {} finally { t.disabled = false; }
  });
  setInterval(load, 5000); setTimeout(load, 1200);
})();
