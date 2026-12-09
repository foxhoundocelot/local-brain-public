// f_skills.js - the Skills page (parts\89b_skills.py): reusable instructions for one kind of job, each with an optional
// finished example. The chat picks one by the words of your message (the chip above the message box shows which).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const get = async p => { const r = await fetch(p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const go = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) say(r.message); } catch (e) { say(e.message || String(e), true); } finally { if (btn) btn.disabled = false; } };
  const NEW_TEXT = 'name: \nwhen: one sentence: the kind of message this skill is for\n\nThe instructions, in plain words.';

  let skills = [], cur = null;
  function addPage() {
    if ($e('skills')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'skills'; b.textContent = 'Skills';
    const after = nav.querySelector('button[data-page="agents"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'skills';
    s.innerHTML = `<h2>Skills</h2>
      <div class="card"><p class="note" style="margin:0 0 6px">A skill is a set of instructions for one kind of job, plus an optional finished example ("a finished one looks like this").
        The chat picks the best-matching skill for each message from its name and its "when" line, and shows it as a chip above the message box (the x drops it for that message).
        Agents use a skill with a line <code>skill: id</code> in their file.</p><p class="small dim" id="skFolder" style="margin:0"></p></div>
      <div style="display:grid;grid-template-columns:minmax(200px,260px) 1fr;gap:12px;align-items:start">
        <div class="card"><h3 style="margin-top:0">Skills</h3><div id="skList"></div><div class="acts"><button class="btn" id="skNew">New skill</button></div>
          <label for="skTry">Try a message</label><input type="text" id="skTry" placeholder="e.g. flash my ESP32-S3"><p class="small dim" id="skTryOut" style="margin:4px 0 0"></p></div>
        <div class="card" id="skEdit"><p class="dim" style="margin:0">Pick a skill on the left.</p></div>
      </div>`;
    document.querySelector('main').appendChild(s);
    $e('skNew').onclick = () => edit({id: '', text: NEW_TEXT, example: '', isNew: true});
    let t = null; $e('skTry').oninput = () => { clearTimeout(t); t = setTimeout(async () => { const q = $e('skTry').value.trim(); if (!q) { $e('skTryOut').textContent = ''; return; }
      try { const r = await get('/api/f/skills?pick=1&q=' + encodeURIComponent(q)); $e('skTryOut').textContent = r.skill ? 'Would use: ' + r.skill.name + ' (score ' + r.score + ')' : 'No skill matches strongly enough (best score ' + r.score + ').'; } catch (e) {} }, 300); };
    b.addEventListener('click', () => setTimeout(load, 60));
  }
  async function load() {
    let r; try { r = await get('/api/f/skills'); } catch (e) { return; }
    skills = r.skills || []; $e('skFolder').textContent = 'Kept in ' + r.folder;
    $e('skList').innerHTML = skills.map(s => `<button class="cItem ${cur && cur.id === s.id ? 'on' : ''}" data-sk="${esc(s.id)}" style="width:100%;text-align:left"><b>${esc(s.name)}</b><span>${esc(s.when).slice(0, 90)}</span></button>`).join('') || '<p class="small dim">No skills yet.</p>';
    $e('skList').querySelectorAll('[data-sk]').forEach(b => b.onclick = () => edit(skills.find(x => x.id === b.dataset.sk)));
  }
  function edit(s) {
    cur = s;
    $e('skEdit').innerHTML = `<label for="skId" style="margin-top:0">Id (letters, numbers, dashes)</label><input type="text" id="skId" value="${esc(s.id)}" ${s.isNew ? '' : 'readonly'}>
      <label for="skText">skill.md (first lines name: and when:, a blank line, then the instructions)</label><textarea id="skText" rows="12" style="width:100%;font-family:var(--num,monospace)">${esc(s.text)}</textarea>
      <label for="skEx">Example: a finished one looks like this (optional)</label><textarea id="skEx" rows="8" style="width:100%;font-family:var(--num,monospace)">${esc(s.example)}</textarea>
      <div class="acts"><button class="btn go" id="skSave">${s.isNew ? 'Make skill' : 'Save'}</button>${s.isNew ? '' : '<button class="btn quiet" id="skDel">Delete…</button>'}</div>`;
    $e('skSave').onclick = go(async () => { const r = await post('/api/f/skills', {action: s.isNew ? 'new' : 'save', id: $e('skId').value, text: $e('skText').value, example: $e('skEx').value});
      cur = {id: r.id}; await load(); edit(skills.find(x => x.id === r.id) || cur); if (window.LBF && LBF.reloadSkills) LBF.reloadSkills(); return r; }, $e('skSave'));
    if ($e('skDel')) $e('skDel').onclick = go(async () => { if (!confirm('Delete this skill? It moves to Skills\\_old.')) return {}; const r = await post('/api/f/skills', {action: 'delete', id: s.id});
      cur = null; $e('skEdit').innerHTML = '<p class="dim" style="margin:0">Pick a skill on the left.</p>'; await load(); if (window.LBF && LBF.reloadSkills) LBF.reloadSkills(); return r; });
    load();
  }
  function start() { addPage(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
