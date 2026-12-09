// Writers' room tab: pick a canon file, write the idea, press Open the room -> a Board Room with the writer, the critic and the canon keeper.
(function () {
  const ID = 'plugin-lore-room-writers', API = '/api/p/lore-room/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const post = async (url, b) => (await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)})).json();
  async function draw(msg) {
    const el = document.getElementById(ID); if (!el) return;
    const d = await (await fetch(API + 'state')).json();
    el.innerHTML = `
      <div class="card"><p style="margin-top:0">A Board Room for stories and worlds. One AI <b>writes</b>; one <b>condenses and challenges</b> it against your canon
        (A: the arc in 8 lines, B: contradictions + fixes, C: hard questions + better ideas, D: a rule and a reward per place, E: 8 sample lines);
        the librarian keeps the facts. In the room, <code>CANON</code> lists your canon files and <code>CANON name</code> brings one in.</p>
        <label class="small">Canon file<br><select id="lrCanon" style="max-width:560px"><option value="">none</option>
          ${d.files.map(f => `<option value="${esc(f.name)}" ${f.name === d.default ? 'selected' : ''}>${esc(f.name)} (${f.kb} KB, ${f.locked} Locked, from ${esc(f.from)})</option>`).join('')}</select></label>
        <div style="margin:8px 0"><label class="small">What should the room work on?<br>
          <textarea id="lrIdea" rows="4" style="width:100%;max-width:760px" placeholder="e.g. Write the backstory of the ferryman, then challenge it against the canon."></textarea></label></div>
        <div style="margin:4px 0">${d.presets.map((p, i) => `<label class="small" style="margin-right:14px"><input type="radio" name="lrSeats" value="${esc(p.id)}" ${i ? '' : 'checked'}> ${esc(p.name)} <span style="opacity:.7">(${p.seats.map(esc).join(', ')})</span></label>`).join('')}</div>
        <label class="small">Room name <input id="lrName" value="Writers room ${new Date().toISOString().slice(5, 10)}"></label>
        <div class="acts" style="margin-top:8px"><button class="btn go" id="lrGo" style="font-size:1.1em;padding:8px 22px">Open the room</button>
          <span class="small" id="lrSay">${esc(msg || '')}</span></div>
        ${d.say ? '' : '<div class="small" style="color:#f5a04a">This Local-Brain is older: CANON can only give a short answer in the room.</div>'}</div>
      <details class="card"><summary>Canon folders (${d.dirs.length})</summary>
        ${d.dirs.map(x => `<div class="small">${esc(x)} <button class="btn sm" data-drop="${esc(x)}">remove</button></div>`).join('')}
        <div style="margin-top:6px"><input id="lrDir" style="width:100%;max-width:560px" placeholder="another folder of .md canon files"> <button class="btn sm" id="lrAdd">Add folder</button></div>
        <div class="small" style="margin-top:6px">Files: ${d.files.map(f => `<a target="_blank" href="${API}file?p=${encodeURIComponent(f.path)}">${esc(f.name)}</a>`).join(' · ') || 'none'}</div></details>`;
    el.querySelector('#lrGo').onclick = async () => {
      const say = el.querySelector('#lrSay'), canon = el.querySelector('#lrCanon').value;
      const preset = (el.querySelector('input[name="lrSeats"]:checked') || {}).value || 'writers-free';
      const o = await post(API + 'do', {action: 'opening', canon, preset, idea: el.querySelector('#lrIdea').value});
      if (o.error) { say.textContent = o.error; return; }
      const r = await post('/api/x/room', {action: 'new', new: el.querySelector('#lrName').value.trim() || "Writers' room", preset});
      if (r.error || !r.room) { say.textContent = r.error || 'The room did not open.'; return; }
      await post(API + 'do', {action: 'default', name: canon});
      const s = await post('/api/x/room', {action: 'say', room: r.room, text: o.text});
      if (s.error) { say.textContent = s.error; return; }
      localStorage.setItem('lbRoom', r.room);
      const b = document.querySelector('nav button[data-page="room"]'); if (b) b.click(); else say.textContent = 'Opened: see the Board Rooms tab.';
    };
    el.querySelector('#lrAdd').onclick = async () => draw((await post(API + 'do', {action: 'add_dir', dir: el.querySelector('#lrDir').value})).message);
    el.querySelectorAll('[data-drop]').forEach(b => b.onclick = async () => draw((await post(API + 'do', {action: 'drop_dir', dir: b.dataset.drop})).message));
  }
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="p_writers"]')) setTimeout(draw, 30); });
})();
