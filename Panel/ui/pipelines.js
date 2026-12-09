// pipelines.js - the Pipelines page (parts\92_pipelines.py, Dec 4 2026, modular-core): your pipelines and the starters, each with
// its inputs and a Run button, the runs with each step's state, Approve / Stop, and what each step wrote.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const api = async (body) => { const r = await fetch('/api/e/pipelines', body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    let j = {}; try { j = await r.json(); } catch (e) { throw new Error('no answer (' + r.status + ')'); }
    if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const ICON = {done: '✓', failed: '✗', running: '…', waiting: '⏸', stopped: '■', skipped: '–'};
  let D = null, timer = null;

  function addPage() {
    if ($e('pipelines')) return;
    const n = document.querySelector('nav'); if (!n) return;
    const b = document.createElement('button'); b.dataset.page = 'pipelines'; b.textContent = 'Pipelines';
    n.insertBefore(b, $e('navNow') || null);
    const s = document.createElement('section'); s.id = 'pipelines';
    s.innerHTML = `<h2>Pipelines</h2><p class="note">Your own step-by-step workflows: read files, ask the local AI, look at pictures, run a script, save notes,
      post to a Board Room, wait for your OK. A pipeline is a folder with a pipeline.json; yours live in <code id="plFolder"></code>.
      Starters run as they are, or copy one to edit it.</p><div id="plSay" class="small"></div><div id="plRuns"></div><div id="plList"></div>
      <details class="card"><summary>Step kinds</summary><div id="plKinds" class="small"></div></details>`;
    document.querySelector('main').appendChild(s);
  }

  function inputs(p) {
    return Object.entries(p.inputs || {}).map(([k, v]) => `<label style="display:block;margin:4px 0"><span class="small">${esc((v && v.label) || k)}${v && v.required ? ' *' : ''}</span>
      <input type="text" data-plin="${esc(p.id)}" data-k="${esc(k)}" value="${esc((v && v.default) || '')}" style="width:100%;box-sizing:border-box"
      placeholder="${v && v.type === 'folder' ? 'a folder, e.g. D:\\Notes' : ''}"></label>`).join('');
  }

  function draw() {
    if (!D) return;
    $e('plFolder').textContent = D.folder;
    $e('plList').innerHTML = D.pipelines.map(p => `<div class="card"><div style="display:flex;gap:8px;align-items:baseline;flex-wrap:wrap">
        <h3 style="margin:0">${esc(p.name || p.id)}</h3><span class="small dim">${p.source === 'starter' ? 'starter' : 'yours'} · ${p.steps.map(s => esc(s.kind)).join(' → ')}</span></div>
      <p class="small" style="margin:4px 0">${esc(p.about || '')}</p>
      ${p.problems.length ? `<p class="small" style="color:var(--bad)">Fix before it runs: ${p.problems.map(esc).join('; ')}</p>` : inputs(p)}
      <div class="acts">${p.problems.length ? '' : `<button class="btn go sm" data-plrun="${esc(p.id)}">Run</button>`}
        ${p.source === 'starter' ? `<button class="btn sm" data-plcopy="${esc(p.id)}">Copy to my pipelines</button>` : ''}</div></div>`).join('') || '<p class="note">No pipelines yet.</p>';
    $e('plRuns').innerHTML = D.runs.length ? '<h3>Runs</h3>' + D.runs.map(r => `<div class="card"><div style="display:flex;gap:8px;align-items:baseline;flex-wrap:wrap">
        <b>${esc(r.name)}</b><span class="small">${esc(r.status)}${r.error ? ': ' + esc(r.error) : ''}</span><span class="small dim">${esc(r.started)}${r.ended ? ' – ' + esc(r.ended.slice(11)) : ''}</span>
        ${['running', 'waiting'].includes(r.status) ? `<button class="btn sm" data-plstop="${esc(r.id)}">Stop</button>` : ''}</div>
      ${r.steps.map(s => `<details ${s.status === 'waiting' || s.status === 'failed' ? 'open' : ''} style="margin:3px 0"><summary class="small">${ICON[s.status] || '·'} ${esc(s.id)} <span class="dim">(${esc(s.kind)}${s.secs ? ', ' + s.secs + ' s' : ''})</span></summary>
        ${s.error ? `<div class="small" style="color:var(--bad)">${esc(s.error)}</div>` : ''}
        ${s.out ? `<pre class="small" style="white-space:pre-wrap;max-height:240px;overflow:auto;margin:4px 0">${esc(s.out.slice(0, 4000))}</pre>` : ''}
        ${s.status === 'waiting' && s.kind === 'approve' ? `<div class="acts"><button class="btn go sm" data-plok="${esc(r.id)}">Approve</button><button class="btn sm" data-plno="${esc(r.id)}">No, stop</button></div>` : ''}
      </details>`).join('')}<div class="small dim">Run folder: ${esc(r.dir)}</div></div>`).join('') : '';
    $e('plKinds').innerHTML = D.kinds.map(k => `<div><b>${esc(k.kind)}</b> ${esc(k.about)}${k.need.length ? ' <span class="dim">needs: ' + k.need.map(esc).join(', ') + '</span>' : ''}${k.by !== 'Local-Brain' ? ' <span class="dim">(from ' + esc(k.by) + ')</span>' : ''}</div>`).join('');
    const say = m => { $e('plSay').textContent = m; };
    const act = async (body) => { try { say((await api(body)).message || ''); load(); } catch (e) { say(e.message); } };
    document.querySelectorAll('[data-plrun]').forEach(b => b.onclick = () => {
      const id = b.dataset.plrun, ins = {}; document.querySelectorAll(`[data-plin="${id}"]`).forEach(i => { ins[i.dataset.k] = i.value; });
      act({action: 'run', id, inputs: ins}); });
    document.querySelectorAll('[data-plcopy]').forEach(b => b.onclick = () => act({action: 'copy', id: b.dataset.plcopy}));
    document.querySelectorAll('[data-plstop]').forEach(b => b.onclick = () => act({action: 'stop', run: b.dataset.plstop}));
    document.querySelectorAll('[data-plok]').forEach(b => b.onclick = () => act({action: 'approve', run: b.dataset.plok, yes: true}));
    document.querySelectorAll('[data-plno]').forEach(b => b.onclick = () => act({action: 'approve', run: b.dataset.plno, yes: false}));
  }

  async function load() {
    try { D = await api(); } catch (e) { if ($e('plSay')) $e('plSay').textContent = e.message; return; }
    if (document.activeElement && document.activeElement.matches('#pipelines input')) return;     // do not redraw under typing
    draw();
    clearTimeout(timer);
    if (D.runs.some(r => ['running', 'waiting'].includes(r.status))) timer = setTimeout(() => { if (isOpen()) load(); }, 2000);
  }
  const isOpen = () => { const b = document.querySelector('nav button[data-page="pipelines"]'); return b && b.getAttribute('aria-current') === 'page'; };
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav button[data-page="pipelines"]'); if (b) setTimeout(load, 80); });
  function init() { addPage(); if (isOpen()) load(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
