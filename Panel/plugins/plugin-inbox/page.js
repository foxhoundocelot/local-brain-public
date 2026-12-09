// Plug-in ideas tab: the list the plug-in inbox keeps. Fills <div id="plugin-plugin-inbox-ideas">.
(function () {
  const ID = 'plugin-plugin-inbox-ideas', API = '/api/p/plugin-inbox/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COLOUR = {new: '#6fb1ff', merged: '#b79cf0', built: '#6fd3a0', skipped: '#888'};
  const WORDS = {new: 'New', merged: 'Reported more than once', built: 'Made into a plug-in', skipped: 'Not wanted'};
  async function post(body) {
    const r = await fetch(API + 'do', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    return r.json();
  }
  async function draw(msg) {
    const el = document.getElementById(ID); if (!el) return;
    const d = await (await fetch(API + 'state')).json();
    const rows = (d.candidates || []).map(c => `
      <div class="card" style="border-left:4px solid ${COLOUR[c.status] || '#888'}">
        <div style="display:flex;gap:8px;align-items:center"><b style="flex:1">${esc(c.name || c.id)}</b>
          <span class="small" style="color:${COLOUR[c.status] || '#888'}">${esc(WORDS[c.status] || c.status)}</span></div>
        <div>${esc(c.what || '(no description yet)')}</div>
        <div class="small">${c.games ? 'For: ' + esc(c.games) + ' · ' : ''}${c.public ? esc(c.public) + ' · ' : ''}Reported by: ${esc((c.sources || []).join(', '))}</div>
        ${c.run ? `<details><summary class="small">How it runs</summary><pre style="white-space:pre-wrap">${esc(c.run)}</pre>${(c.paths || []).length ? '<div class="small">Files: ' + esc(c.paths.join('; ')) + '</div>' : ''}</details>` : ''}
        <div class="acts">${['new', 'built', 'skipped'].filter(s => s !== c.status).map(s => `<button class="btn sm" data-st="${s}" data-id="${esc(c.id)}">Mark ${esc(WORDS[s].toLowerCase())}</button>`).join(' ')}</div>
      </div>`).join('');
    const n = d.counts || {};
    el.innerHTML = `
      <div class="card"><p style="margin-top:0">Other chats drop a short note here for every new tool they make: <b>${esc(d.folder)}</b>.
        Every night at <b>${d.hour}:00</b> Local-Brain reads the new notes, puts reports of the same tool together, and remembers the list
        (so you can ask the brain "what plug-in ideas do we have?"). It never installs or builds anything by itself.</p>
        <div class="acts"><button class="btn go" id="piScan">Read the inbox now</button>
        <span class="small">${d.waiting} note${d.waiting === 1 ? '' : 's'} waiting · last read ${esc(d.last_scan || 'never')} ·
        ${n.new || 0} new, ${n.merged || 0} reported twice, ${n.built || 0} made, ${n.skipped || 0} skipped</span></div>
        <div class="small" id="piSay">${esc(msg || '')}</div></div>
      ${rows || '<div class="card">No ideas yet. Copy TEMPLATE.md in the inbox folder, fill it in and save it there.</div>'}`;
    el.querySelector('#piScan').onclick = async () => { el.querySelector('#piSay').textContent = 'Reading...'; const r = await post({action: 'scan'}); draw(r.message || r.error); };
    el.querySelectorAll('button[data-st]').forEach(b => b.onclick = async () => { const r = await post({action: 'status', id: b.dataset.id, status: b.dataset.st}); draw(r.message || r.error); });
  }
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="p_ideas"]')) setTimeout(draw, 30); });
})();
