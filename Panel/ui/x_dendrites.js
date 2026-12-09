// x_dendrites.js - Dec 8: the Dendrites column on the Board Rooms page (parts\94n_dendrites.py).
// "Branch it" next to Dispatch: the room's lead writes a plan of branches; the plan card shows each branch with its lane, why, the
// climb lane and an estimate; Approve runs them; one line per branch comes back into the room. Colours are theme variables only.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = n => String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const put = (el, html) => { if (el && el._h !== html) { el._h = html; el.innerHTML = html; } };
  const room = () => localStorage.getItem('lbRoom') || 'main';
  let D = null, openB = null, busy = false, goalOpen = false, timer = null;
  const STATE = {waiting: 'waiting', blocked: 'blocked', working: 'working', checking: 'checking', done: 'done', failed: 'failed', needs_you: 'needs you',
                 skipped: 'skipped', cancelled: 'cancelled', interrupted: 'interrupted', card: 'plan card', running: 'running', finished: 'finished', stopped: 'stopped'};

  async function api(body) {
    if (busy) return null; busy = true;
    try {
      const r = await fetch('/api/x/dendrites', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({room: room()}, body))});
      const j = await r.json(); if (j.error) { note(j.error, true); return null; } return j;
    } catch (e) { note(String(e.message || e), true); return null; } finally { busy = false; }
  }
  function note(t, bad) { const n = $e('dnNote'); if (n) { n.textContent = t; n.className = 'dnNote' + (bad ? ' bad' : ''); } }
  async function load() {
    if (!$e('dnCard') || document.hidden) return;
    try { const r = await fetch('/api/x/dendrites?room=' + encodeURIComponent(room())); D = await r.json(); draw(); } catch (e) {}
  }

  function add() {
    const aside = document.querySelector('#rmWrap aside.rmR'); const disp = $e('rmDisp');
    if (!aside || $e('dnCard')) return !!$e('dnCard');
    const st = document.createElement('style'); st.textContent = `
      #dnCard{--dn-easy:var(--lcars-blue,#7fb2f0);--dn-med:var(--lcars-amber,#f0a54a);--dn-hard:var(--lcars-red,#e8705f);margin:0}
      #dnCard h3{margin:0 0 6px;font-size:15px;display:flex;gap:8px;align-items:center} #dnCard h3 small{font-weight:400;opacity:.7}
      #dnCard .dnPlan{border:1px solid var(--line,#444);border-radius:8px;padding:8px;margin-top:8px}
      #dnCard .dnGoal{font-weight:600;margin-bottom:4px} #dnCard .dnMeta{font-size:12px;opacity:.8;margin-bottom:6px}
      #dnCard .dnB{border-left:4px solid var(--dn-med);padding:5px 7px;margin:5px 0;background:var(--panel2,rgba(255,255,255,.03));border-radius:4px;font-size:13px}
      #dnCard .dnB.easy{border-left-color:var(--dn-easy)} #dnCard .dnB.hard{border-left-color:var(--dn-hard)}
      #dnCard .dnB .t{display:flex;gap:6px;align-items:center;flex-wrap:wrap} #dnCard .dnB .t b{flex:1;min-width:90px}
      #dnCard .dnPill{font-size:11px;padding:1px 7px;border-radius:9px;border:1px solid var(--line,#555);white-space:nowrap}
      #dnCard .dnPill.done{color:var(--ok,#5fd38a)} #dnCard .dnPill.failed,#dnCard .dnPill.needs_you,#dnCard .dnPill.blocked,#dnCard .dnPill.interrupted{color:var(--dn-hard)}
      #dnCard .dnPill.working,#dnCard .dnPill.checking{color:var(--dn-med)}
      #dnCard .dnLv{font-size:10px;font-weight:700;letter-spacing:.05em;text-transform:uppercase}
      #dnCard .dnSub{font-size:12px;opacity:.85;margin-top:3px} #dnCard select{width:auto;font-size:12px;padding:1px 4px}
      #dnCard .dnRow{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px}
      #dnCard .dnNote{font-size:12px;margin-top:6px} #dnCard .dnNote.bad{color:var(--dn-hard)}
      #dnCard .dnRes{white-space:pre-wrap;font-family:ui-monospace,Consolas,monospace;font-size:12px;max-height:320px;overflow:auto;background:var(--bg,#111);padding:6px;border-radius:4px;margin-top:4px}
      #dnCard .dnTree{display:block;margin:6px auto 0} #dnCard details{font-size:12px} #dnCard .dnTip{font-size:11.5px;opacity:.75;margin-top:6px}`;
    document.head.appendChild(st);
    const c = document.createElement('div'); c.className = 'card'; c.id = 'dnCard';
    c.innerHTML = '<h3>Dendrites <small id="dnLead"></small></h3><div id="dnTop"></div><div id="dnPlans"></div><div class="dnNote" id="dnNote" aria-live="polite"></div>';
    aside.insertBefore(c, aside.firstChild);
    if (disp && !$e('dnBranch')) {
      const b = document.createElement('button'); b.className = 'btn sm go'; b.id = 'dnBranch'; b.type = 'button'; b.textContent = 'Branch it';
      b.title = 'Split what the room agreed on into branches that the best-fit models do side by side. You see a plan card first; nothing runs until you Approve.';
      disp.parentNode.insertBefore(b, disp); b.addEventListener('click', () => { goalOpen = true; draw(); const g = $e('dnGoalIn'); if (g) g.focus(); });
    }
    c.addEventListener('click', click); c.addEventListener('change', change);
    return true;
  }

  function tree(P) {
    const bs = P.branches || [], n = bs.length || 1, W = 230, H = 70;
    const colr = s => s === 'done' ? 'var(--ok,#5fd38a)' : ['working', 'checking'].includes(s) ? 'var(--dn-med)' : ['failed', 'needs_you', 'blocked', 'interrupted'].includes(s) ? 'var(--dn-hard)' : 'var(--line,#666)';
    let arms = '';
    bs.forEach((b, i) => { const x = 20 + (W - 40) * (n === 1 ? 0.5 : i / (n - 1)); arms += `<path d="M115 54 Q${Math.round((115 + x) / 2)} 30 ${Math.round(x)} 10" fill="none" stroke="${colr(b.state)}" stroke-width="${['working', 'checking'].includes(b.state) ? 4 : 2.5}"/><circle cx="${Math.round(x)}" cy="10" r="5" fill="${colr(b.state)}"/>`; });
    return `<svg class="dnTree" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">${arms}<circle cx="115" cy="56" r="10" fill="var(--dn-med)"/></svg>`;
  }

  function laneSel(P, b) {
    if (!['card', 'needs_you', 'finished', 'stopped'].includes(P.state) || ['done', 'skipped', 'cancelled'].includes(b.state)) return `<span class="dnPill">${esc(b.lane_name || 'no lane')}</span>`;
    return `<select data-dn="lane" data-p="${esc(P.id)}" data-b="${esc(b.id)}" aria-label="Lane for branch ${esc(b.id)}"><option value="">auto: ${esc(b.lane_name || 'none free')}</option>${(D.lanes || []).filter(l => l.on).map(l => `<option value="${esc(l.id)}">${esc(l.name)} (${esc((D.bill_words || {})[l.bill] || l.bill)})</option>`).join('')}</select>`;
  }

  function who(P, b) {        // Staff phase 4: the person doing this branch (an employee is a lane with a name)
    if (!P.use_staff) return '';
    const canPick = ['card', 'needs_you'].includes(P.state) && !['done', 'skipped', 'cancelled'].includes(b.state) && (P.staff || []).length;
    const face = b.emp_pic ? `<img src="${esc(b.emp_pic)}" alt="" width="22" height="22" style="border-radius:50%;vertical-align:middle;margin-right:4px">` : '';
    const sel = canPick ? ` <select data-dn="set_emp" data-p="${esc(P.id)}" data-b="${esc(b.id)}" aria-label="Who does branch ${esc(b.id)}"><option value="">a temp (plain lane)</option>${P.staff.map(e => `<option value="${esc(e.id)}" ${e.id === b.emp ? 'selected' : ''}>${esc(e.name)} (${esc(e.title)})</option>`).join('')}</select>` : '';
    return `<div class="dnSub">${b.emp ? face + '<b>' + esc(b.emp_name) + '</b> ' + esc(b.emp_title) + (b.head_name ? ' · head check: ' + esc(b.head_name) : '') : 'A temp: ' + esc(b.emp_why || 'nobody on staff fits')}${sel}</div>`;
  }
  function branchHtml(P, b) {
    const lv = b.level === 'easy' ? 'easy' : b.level === 'hard' ? 'hard' : 'medium';
    const acts = [];
    if (['failed', 'needs_you', 'interrupted', 'blocked'].includes(b.state)) acts.push(`<button class="btn sm" data-dn="retry" data-p="${esc(P.id)}" data-b="${esc(b.id)}">Retry</button>`, `<button class="btn sm quiet" data-dn="skip" data-p="${esc(P.id)}" data-b="${esc(b.id)}">Skip</button>`);
    if (b.ask_climb) acts.unshift(`<button class="btn sm go" data-dn="climb_ok" data-p="${esc(P.id)}" data-b="${esc(b.id)}">Let it climb</button>`);
    if (P.state === 'card' && b.state !== 'skipped') acts.push(`<button class="btn sm quiet" data-dn="drop" data-p="${esc(P.id)}" data-b="${esc(b.id)}">Drop</button>`);
    if (b.result) acts.push(`<button class="btn sm quiet" data-dn="open" data-p="${esc(P.id)}" data-b="${esc(b.id)}">${openB === P.id + '/' + b.id ? 'Close' : 'Open'}</button>`);
    const isOpen = openB === P.id + '/' + b.id;
    return `<div class="dnB ${lv}"><div class="t"><span>${esc(b.id)}</span><b>${esc(b.title)}</b><span class="dnLv">${esc(b.kind)} · ${esc(b.level)}</span><span class="dnPill ${esc(b.state)}">${esc(STATE[b.state] || b.state)}</span></div>
      ${who(P, b)}<div class="dnSub">${laneSel(P, b)} ${b.climb_name ? 'climbs to ' + esc(b.climb_name) : ''} ${b.checker_name ? '· checked by ' + esc(b.checker_name) + (b.same_family ? ' (same family: no 2nd family here)' : '') : ''}</div>
      <div class="dnSub">${P.state === 'card' ? esc((b.estimate || {}).words || '') : num(b.tokens) + ' tokens' + (b.plan_calls ? ' · ' + num(b.plan_calls) + (b.plan_calls === 1 ? ' plan call' : ' plan calls') : '') + (b.secs ? ' · ' + num(b.secs) + ' s' : '')}${b.needs && b.needs.length ? ' · waits on #' + b.needs.map(esc).join(', #') : ''}${b.verdict ? ' · check: ' + esc(b.verdict) : ''}</div>
      ${b.note ? `<div class="dnSub">${esc(b.note)}</div>` : ''}
      ${(b.skipped || []).length || b.why ? `<details><summary>why this lane</summary>${esc(b.why)}${(b.skipped || []).map(s => `<div>skipped ${esc(s[0])}: ${esc(s[1])}</div>`).join('')}<div>Task: ${esc(b.task)}</div>${b.done_when ? `<div>Done when: ${esc(b.done_when)}</div>` : ''}</details>` : ''}
      ${acts.length ? `<div class="dnRow">${acts.join('')}</div>` : ''}
      ${isOpen ? `<div class="dnRes">${esc(b.result)}</div>${b.check_note ? `<div class="dnSub">Checker: ${esc(b.check_note)}</div>` : ''}` : ''}</div>`;
  }

  function planHtml(P) {
    const t = P.totals || {};
    const card = P.state === 'card' ? `<div class="dnRow"><label class="small">Profile <select data-dn="profile" data-p="${esc(P.id)}">${(D.profiles || []).map(p => `<option value="${esc(p)}" ${p === P.profile ? 'selected' : ''}>${esc({thrifty: 'Thrifty (local and free first)', balanced: 'Balanced', best: 'Best (one tier up)'}[p] || p)}</option>`).join('')}</select></label>
        <label class="small"><input type="checkbox" data-dn="allow_climbs" data-p="${esc(P.id)}" ${P.allow_climbs ? 'checked' : ''}> Allow plan climbs</label>
        ${Array.isArray(P.staff) ? `<label class="small"><input type="checkbox" data-dn="use_staff" data-p="${esc(P.id)}" ${P.use_staff ? 'checked' : ''}> Use my staff</label>` : ''}
        <label class="small"><input type="checkbox" data-dn="local_only" data-p="${esc(P.id)}" ${P.local_only ? 'checked' : ''}> Local only</label></div>
      <div class="dnSub">${(P.plan_seats || []).length ? 'Approving names these plan seats: ' + P.plan_seats.map(esc).join(', ') + '.' : 'No plan seats on this card: local and free lanes only.'}</div>
      <div class="dnRow"><button class="btn sm go" data-dn="approve" data-p="${esc(P.id)}">Approve</button><button class="btn sm quiet" data-dn="cancel" data-p="${esc(P.id)}">Cancel</button></div>`
      : ['running', 'needs_you'].includes(P.state) ? `<div class="dnRow"><button class="btn sm quiet" data-dn="cancel" data-p="${esc(P.id)}">Cancel plan</button></div>` : '';
    return `<div class="dnPlan"><div class="dnGoal">${esc(P.goal)}</div>
      <div class="dnMeta"><span class="dnPill ${esc(P.state)}">${esc(STATE[P.state] || P.state)}</span> by ${esc(P.by)} · ${num(t.tokens)} tokens · ${num(t.plan_calls)} plan call${t.plan_calls === 1 ? '' : 's'}${t.cost_usd ? ' · $' + esc(Number(t.cost_usd).toFixed(2)) : ' · $0.00'}</div>
      ${tree(P)}${(P.branches || []).map(b => branchHtml(P, b)).join('')}${card}</div>`;
  }

  function draw() {
    if (!add() || !D) return;
    put($e('dnLead'), D.lead ? 'planner: ' + esc(D.lead) : '');
    put($e('dnTop'), goalOpen ? `<label class="small">Goal (optional: empty = what the room agreed on)<input type="text" id="dnGoalIn" maxlength="400" style="width:100%;box-sizing:border-box"></label>
        <div class="dnRow"><button class="btn sm go" data-dn="branch">Write the plan</button><button class="btn sm quiet" data-dn="nogoal">Cancel</button></div>`
      : `<div class="dnTip">${D.plans && D.plans.length ? '' : 'Talk the job through, then press Branch it (next to Dispatch plan). '}${esc(D.limits_note || '')}</div>`);
    put($e('dnPlans'), (D.plans || []).slice(0, 5).map(planHtml).join(''));
  }

  async function click(ev) {
    const b = ev.target.closest('[data-dn]'); if (!b || b.tagName === 'SELECT' || b.type === 'checkbox') return;
    const a = b.dataset.dn, plan = b.dataset.p, branch = b.dataset.b;
    if (a === 'nogoal') { goalOpen = false; return draw(); }
    if (a === 'open') { openB = openB === plan + '/' + branch ? null : plan + '/' + branch; return draw(); }
    if (a === 'branch') {
      const g = $e('dnGoalIn') ? $e('dnGoalIn').value : ''; note('The lead is writing the plan...');
      const r = await api({action: 'branch', goal: g}); if (r) { goalOpen = false; note(r.message || ''); await load(); } return;
    }
    if (a === 'drop') { const r = await api({action: 'set', plan, branch, drop: true}); if (r) load(); return; }
    const r = await api({action: a, plan, branch}); if (r) { note(''); load(); }
  }
  async function change(ev) {
    const el = ev.target; const a = el.dataset.dn; if (!a) return;
    const plan = el.dataset.p, branch = el.dataset.b;
    let r = null;
    if (a === 'lane') r = await api({action: 'set', plan, branch, lane: el.value});
    else if (a === 'profile') r = await api({action: 'profile', plan, profile: el.value});
    else if (a === 'allow_climbs' || a === 'local_only' || a === 'use_staff') r = await api({action: a, plan, on: el.checked});
    else if (a === 'set_emp') r = await api({action: 'set_emp', plan, branch, emp: el.value});
    if (r) load();
  }

  function tick() {
    const sec = $e('room'); if (sec && !$e('dnCard')) add();
    if (sec && sec.offsetParent !== null) load();
  }
  timer = setInterval(tick, 2500); setTimeout(tick, 600);
  window.addEventListener('storage', e => { if (e.key === 'lbRoom') load(); });
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('#rmRooms [data-room], #rmPick')) setTimeout(load, 300); }, true);
})();
