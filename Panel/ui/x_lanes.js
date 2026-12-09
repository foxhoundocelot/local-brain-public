// x_lanes.js - "Cluster work" card on the Neurons page (parts\90f_lanes_ui.py, Nov 23): what each runner lane is doing (one lane
// per PC; same PC = in order, different PCs = side by side; "free" = quick reads that run at once) and the Blender script jobs
// spread over the Neurons (queue, running, finished, free PCs). Looks only: nothing here starts or stops anything.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => (typeof v === 'number' && isFinite(v)) ? v : 0;
  const ago = s => { s = Math.max(0, Math.round(num(s))); return s < 60 ? s + ' s' : s < 3600 ? Math.floor(s / 60) + ' min ' + (s % 60) + ' s' : Math.floor(s / 3600) + ' h ' + Math.floor(s % 3600 / 60) + ' min'; };
  function card() {
    let c = $e('lnCard'); if (c) return c;
    const top = $e('nrTop'); if (!top) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'lnCard';
    top.parentNode.insertBefore(c, top.nextSibling); return c;
  }
  // a two-colour bar: the lit part shows how long the job has run against a scale (10 min for lanes, 60 min for Blender jobs)
  const bar = (secs, scale, col) => `<div class="bar" style="height:6px;margin:3px 0 0;background:var(--line,#333);border-radius:3px;overflow:hidden">` +
    `<i style="display:block;height:100%;width:${Math.min(100, Math.round(100 * num(secs) / scale))}%;background:${col}"></i></div>`;
  const pill = (txt, col) => `<span style="display:inline-block;min-width:74px;text-align:center;padding:1px 8px;border-radius:9px;background:${col};color:#000;font-weight:600;font-size:12px">${esc(txt)}</span>`;
  function draw(S) {
    const c = card(); if (!c || !S) return;
    const R = S.runner || {}, B = S.blendjobs || {}, G = S.gpus || {};
    const freeWord = w => !w || /^(ready|standby|idle)$/i.test(String(w));      // a Neuron's engine state 'ready' means free
    const gpuRows = (G.cards || []).map(g => `<div style="display:grid;grid-template-columns:150px 86px 1fr;gap:8px;align-items:start;padding:5px 0;border-top:1px solid var(--line,#333)">
        <b>${esc(g.card)}</b>${g.doing ? pill('working', 'var(--heat,#f90)') : !freeWord(g.why_not) ? pill('not free', 'var(--lc-idle,#7a8fb8)') : pill('free', 'var(--good,#5fcf8c)')}
        <div class="small">${g.doing ? esc(g.doing) + ' <span class="dim">for ' + ago(g.secs) + '</span>' + bar(g.secs, 600, 'var(--heat,#f90)')
                                     : '<span class="dim">' + esc(freeWord(g.why_not) ? 'ready for the next picture' : g.why_not) + '</span>'}${g.last ? ' <span class="dim">- last: ' + esc(g.last) + '</span>' : ''}</div></div>`).join('');
    const lanes = (R.lanes || []).slice().sort((a, b) => (b.busy ? 1 : 0) - (a.busy ? 1 : 0) || String(a.lane).localeCompare(String(b.lane)));
    const laneRows = lanes.length ? lanes.map(l => {
      const busy = !!l.busy, free = l.lane === 'free';
      return `<div style="display:grid;grid-template-columns:150px 86px 1fr;gap:8px;align-items:start;padding:5px 0;border-top:1px solid var(--line,#333)">
        <b>${esc(free ? 'free (quick reads)' : l.lane)}</b>
        ${busy ? pill('working', 'var(--heat,#f90)') : pill('idle', 'var(--lc-idle,#7a8fb8)')}
        <div class="small">${busy ? esc(l.busy) + ' <span class="dim">for ' + ago(l.secs) + '</span>' + bar(l.secs, 600, 'var(--heat,#f90)')
                                   : '<span class="dim">last: ' + esc(l.last || 'nothing yet') + '</span>'}</div></div>`;
    }).join('') : '<p class="small dim" style="margin:4px 0">No runner task since Local-Brain started.</p>';
    const run = (B.running || []).map(r => `<div style="padding:4px 0;border-top:1px solid var(--line,#333)"><b>${esc(r.name)}</b> on <b>${esc(r.pc)}</b> ` +
      `<span class="small dim">${esc(r.state)}, ${num(r.mins)} min</span>${bar(num(r.mins) * 60, 3600, 'var(--good,#5fcf8c)')}</div>`).join('');
    const queue = (B.queue || []).map(j => `<span class="small" style="display:inline-block;margin:2px 8px 2px 0">${esc(j.name)}${(j.tried_on || []).length ? ' <span class="dim">(failed on ' + esc(j.tried_on.join(', ')) + ')</span>' : ''}</span>`).join('');
    const done = (B.done || []).slice(0, 6).map(d => `<div class="small" style="padding:2px 0">${d.ok ? '<span class="good">done</span>' : '<span class="bad" style="color:var(--bad,#d78)">failed</span>'} ` +
      `<b>${esc(d.name)}</b> on ${esc(d.pc)} <span class="dim">${esc(d.at)}${d.secs ? ', ' + ago(d.secs) : ''}${d.ok ? '' : ' - ' + esc(d.note)}</span></div>`).join('');
    const freePcs = (B.free_pcs || []).map(p => pill(p, 'var(--good,#5fcf8c)')).join(' ');
    c.innerHTML = `<h3 style="margin-top:0">Cluster work <span class="small dim" style="font-weight:normal">(runner lanes and Blender jobs, updated ${esc(S.at || '')})</span></h3>
      <p class="small dim" style="margin:0 0 6px">One lane per PC: tasks for the same PC run in order, tasks for different PCs run side by side. ${R.lanes_on === false ? '<b>Lanes are off (one task at a time).</b>' : ''}</p>
      ${laneRows}
      <h4 style="margin:12px 0 4px">GPU cards <span class="small dim" style="font-weight:normal">(pictures and shapes on different cards at the same time${G.on === false ? ' - the P40 slot is switched off' : ''})</span></h4>
      ${G.error ? '<p class="small" style="color:var(--bad,#d78)">' + esc(G.error) + '</p>' : gpuRows || '<p class="small dim" style="margin:2px 0">No picture cards online.</p>'}
      <h4 style="margin:12px 0 4px">Blender jobs on the other PCs</h4>
      ${B.error ? '<p class="small" style="color:var(--bad,#d78)">' + esc(B.error) + '</p>' : ''}
      ${run || '<p class="small dim" style="margin:2px 0">Nothing running.</p>'}
      <div class="small" style="margin-top:6px"><b>Waiting:</b> ${queue || '<span class="dim">none</span>'}</div>
      <div class="small" style="margin-top:6px"><b>Free Blender PCs:</b> ${freePcs || '<span class="dim">none right now</span>'}</div>
      ${done ? '<div style="margin-top:6px"><b class="small">Finished lately</b>' + done + '</div>' : ''}`;
  }
  async function load() {
    const sec = $e('neurons'); if (!sec || !(sec.classList.contains('show') || sec.offsetParent !== null)) return;
    try { const r = await fetch('/api/x/lanes'); if (r.ok) draw(await r.json()); } catch (e) {}
  }
  setInterval(load, 3000); setTimeout(load, 800);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav [data-page="neurons"]'); if (b) setTimeout(load, 300); });
})();
