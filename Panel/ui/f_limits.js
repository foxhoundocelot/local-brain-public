// f_limits.js - "Account limits" card on the Users page (parts\89h_limits.py): per workspace (not your own) a daily message cap,
// local only, which chat choices it may use, chat hours, and web search / artifacts / projects / Check answers on or off.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const get = async p => { const r = await fetch(p); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  let D = null;

  function card() {
    const sec = $e('users'); if (!sec || $e('fLimCard')) return;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'fLimCard';
    c.innerHTML = `<h3 style="margin-top:0">Account limits</h3>
      <p class="note" style="margin:0 0 8px">Limits for other people's workspaces (yours is never limited). Everything is off until you set it. They apply on this page, the phone app and the Chat tab in Neuron windows.</p>
      <div class="pair" style="grid-template-columns:minmax(200px,300px) 1fr;align-items:end"><div><label for="limWho" style="margin-top:0">Account</label><select id="limWho"></select></div><p class="note" id="limUsed" style="margin:0 0 8px"></p></div>
      <div id="limBody"></div>`;
    sec.appendChild(c);
    $e('limWho').onchange = draw;
    load();
  }
  async function load() {
    try { D = await get('/api/f/limits'); } catch (e) { return; }
    const keep = $e('limWho').value;
    $e('limWho').innerHTML = D.users.map(u => `<option value="${esc(u.id)}">${esc(u.name)}</option>`).join('') || '<option value="">(no other accounts yet)</option>';
    if (keep && D.users.some(u => u.id === keep)) $e('limWho').value = keep;
    draw();
  }
  function draw() {
    const u = D && D.users.find(x => x.id === $e('limWho').value);
    if (!u) { $e('limBody').innerHTML = '<p class="small dim">Make an account in "Who is chatting" first.</p>'; $e('limUsed').textContent = ''; return; }
    const L = u.limits, chk = (k, label) => `<label class="chk" style="margin:0"><input type="checkbox" data-f="${k}" ${L[k] ? 'checked' : ''}> ${label}</label>`;
    $e('limUsed').textContent = `${u.used} message${u.used === 1 ? '' : 's'} today` + (L.daily ? ` of ${L.daily}` : '');
    $e('limBody').innerHTML = `
      <div class="acts" style="margin:0;gap:14px;flex-wrap:wrap;align-items:end">
        <label style="margin:0">Messages per day (0 = no limit)<input type="text" id="limDaily" value="${L.daily || 0}" style="width:90px"></label>
        <label style="margin:0">Chat hours from<input type="text" id="limFrom" value="${esc((L.hours || {}).from || '')}" placeholder="07:00" style="width:80px"></label>
        <label style="margin:0">to<input type="text" id="limTo" value="${esc((L.hours || {}).to || '')}" placeholder="22:00" style="width:80px"></label></div>
      <label class="chk" style="margin-top:8px"><input type="checkbox" id="limLocal" ${L.sources === 'local' ? 'checked' : ''}> Local only: never leaves the house (no online models, no web search)</label>
      <div class="acts" style="margin:6px 0 0;gap:14px;flex-wrap:wrap">${chk('web', 'Web search')}${chk('artifacts', 'Artifacts')}${chk('projects', 'Projects')}${chk('check', 'Check answers')}${chk('pictures', 'Pictures from chat')}</div>
      <label style="margin-top:8px">Chat choices it may use (none ticked = any)</label>
      <div id="limCh" style="max-height:180px;overflow:auto;border:1px solid var(--line);border-radius:6px;padding:6px">${(D.choices || []).map(c => `<label class="chk" style="margin:2px 0;display:flex"><input type="checkbox" value="${esc(c.id)}" ${(L.choices || []).includes(c.id) ? 'checked' : ''}> ${esc(c.name)}</label>`).join('')}</div>
      <div class="acts"><button class="btn go" id="limSave">Save limits</button><button class="btn quiet" id="limClear">Remove all limits</button></div>`;
    const collect = () => ({daily: $e('limDaily').value.trim() || 0, sources: $e('limLocal').checked ? 'local' : 'any', hours: {from: $e('limFrom').value.trim(), to: $e('limTo').value.trim()},
      choices: [...$e('limCh').querySelectorAll('input:checked')].map(x => x.value), ...Object.fromEntries([...$e('limBody').querySelectorAll('[data-f]')].map(x => [x.dataset.f, x.checked]))});
    const save = async lim => { const b = $e('limSave'); b.disabled = true; try { const r = await post('/api/f/limits', {id: u.id, limits: lim}); say(r.message); await load(); } catch (e) { say(e.message, true); } finally { b.disabled = false; } };
    $e('limSave').onclick = () => save(collect());
    $e('limClear').onclick = () => save({daily: 0, sources: 'any', hours: {}, choices: [], web: true, artifacts: true, projects: true, check: true, pictures: true});
  }
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav button[data-page="users"]'); if (b) setTimeout(() => { card(); load(); }, 80); });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', card); else card();
})();
