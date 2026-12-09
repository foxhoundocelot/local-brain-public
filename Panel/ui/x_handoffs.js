// x_handoffs.js - TALK > Handoffs (parts\90l_handoffs.py, Nov 26). Every PC's HANDOFF.md: the entries per PC, one entry in full,
// copy its resume line, and a form to save an entry to any PC that is on (the hub's own file directly, a Neuron's by command).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const isOn = () => { const sec = $e('handoffs'); return !!sec && (sec.classList.contains('show') || sec.offsetParent !== null); };
  const COL = {'in progress': '#99CCFF', 'done': '#33CC66', 'parked': '#9999FF'};
  const pill = st => `<span class="hoPill" style="background:${COL[String(st).toLowerCase()] || '#6E6A80'}">${esc(st || '?')}</span>`;
  const md = t => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>');
  let D = null, pick = null, filt = '';

  function add() {
    if ($e('handoffs')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'handoffs'; b.textContent = 'Handoffs';
    const after = nav.querySelector('button[data-page="library"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'handoffs';
    s.innerHTML = `<style>
      #handoffs .hoGrid{display:grid;grid-template-columns:minmax(260px,340px) 1fr;gap:12px;align-items:start}
      #handoffs .hoPc{margin:0 0 10px}
      #handoffs .hoPc h4{margin:0 0 4px;display:flex;gap:8px;align-items:center}
      #handoffs .hoDot{width:9px;height:9px;border-radius:50%;display:inline-block}
      #handoffs .hoRow{display:grid;grid-template-columns:1fr auto;align-items:center;gap:6px;width:100%;text-align:left;background:none;border:1px solid transparent;border-radius:6px;padding:5px 7px;color:inherit;cursor:pointer;font:inherit}
      #handoffs .hoRow:hover{border-color:var(--line,#444)} #handoffs .hoRow.on{border-color:#CC99CC;background:var(--panel2,rgba(255,255,255,.04))}
      #handoffs .hoPill{display:inline-block;padding:1px 8px;border-radius:9px;color:#000;font-weight:600;font-size:12px;white-space:nowrap}
      #handoffs .hoBody{white-space:pre-wrap;line-height:1.45;margin:8px 0 0}
      #handoffs .hoForm label{display:block;font-size:12px;opacity:.75;margin:6px 0 2px}
      #handoffs .hoForm input,#handoffs .hoForm textarea,#handoffs .hoForm select{width:100%;box-sizing:border-box}
      @media (max-width:900px){#handoffs .hoGrid{grid-template-columns:1fr}}</style>
      <h2>Handoffs</h2>
      <div class="hoGrid">
        <div><div class="card" style="padding:8px 10px"><input id="hoFind" placeholder="Filter" style="width:100%;box-sizing:border-box"></div><div id="hoList"></div></div>
        <div><div class="card" id="hoShow"><p class="small dim" style="margin:0">Pick an entry.</p></div>
          <div class="card hoForm"><h3 style="margin-top:0" id="hoFormT">New entry</h3>
            <div style="display:grid;grid-template-columns:1fr 1fr 150px;gap:8px">
              <div><label for="hoPcSel">PC</label><select id="hoPcSel"></select></div>
              <div><label for="hoTitle">Project / chat</label><input id="hoTitle" maxlength="120"></div>
              <div><label for="hoStatus">Status</label><select id="hoStatus"><option>in progress</option><option>done</option><option>parked</option></select></div></div>
            <label for="hoWhere">Where things are</label><textarea id="hoWhere" rows="2"></textarea>
            <label for="hoDone">Done so far</label><textarea id="hoDone" rows="3"></textarea>
            <label for="hoNext">Next steps</label><textarea id="hoNext" rows="3"></textarea>
            <label for="hoGot">Gotchas / decisions</label><textarea id="hoGot" rows="2"></textarea>
            <label for="hoRes">Resume prompt</label><input id="hoRes">
            <div class="acts" style="gap:6px;margin-top:8px"><button class="btn sm go" id="hoSave">Save</button><button class="btn sm quiet" id="hoClear">Clear</button><span class="small dim" id="hoStat"></span></div></div></div>
      </div>`;
    document.querySelector('main').appendChild(s);
    b.addEventListener('click', () => setTimeout(load, 30));
    $e('hoFind').oninput = e => { filt = e.target.value.toLowerCase(); draw(); };
    $e('hoList').addEventListener('click', e => { const r = e.target.closest('.hoRow'); if (r) open(r.dataset.pc, r.dataset.t); });
    $e('hoSave').onclick = save;
    $e('hoClear').onclick = () => fill({});
  }

  function draw() {
    const el = $e('hoList'); if (!el || !D) return;
    const pcs = D.pcs || [];
    el.innerHTML = pcs.map(p => {
      const es = p.entries.filter(x => !filt || (x.title + ' ' + x.status).toLowerCase().includes(filt));
      if (filt && !es.length) return '';
      return `<div class="card hoPc"><h4><span class="hoDot" style="background:${p.online ? '#33CC66' : '#6E6A80'}"></span>${esc(p.pc)}${p.hub ? ' <span class="small dim">hub</span>' : ''}
          <span class="small dim" style="margin-left:auto;font-weight:normal">${p.count}</span></h4>
        ${es.map(x => `<button class="hoRow${pick && pick.pc === p.pc && pick.t === x.title ? ' on' : ''}" data-pc="${esc(p.pc)}" data-t="${esc(x.title)}">
          <span><b>${esc(x.title)}</b><br><span class="small dim">${esc(x.date)} ${esc(x.time)}</span></span>${pill(x.status)}</button>`).join('') || '<p class="small dim" style="margin:2px 0">Nothing yet.</p>'}</div>`;
    }).join('') + (D.problem ? `<p class="small" style="color:var(--bad,#d78)">${esc(D.problem)}</p>` : '');
    const sel = $e('hoPcSel'), cur = sel.value;
    sel.innerHTML = pcs.map(p => `<option value="${esc(p.pc)}"${p.online ? '' : ' disabled'}>${esc(p.pc)}${p.hub ? ' (hub)' : p.online ? '' : ' (off)'}</option>`).join('');
    if (cur && pcs.some(p => p.pc === cur && p.online)) sel.value = cur; else sel.value = D.hub;
  }

  async function open(pc, t) {
    pick = {pc, t}; draw();
    try {
      const r = await fetch('/api/x/handoffs?pc=' + encodeURIComponent(pc) + '&title=' + encodeURIComponent(t)); const j = await r.json();
      if (!r.ok || j.error) throw new Error(j.error || r.status);
      const e = j.entry; pick.e = e;
      $e('hoShow').innerHTML = `<div class="acts" style="margin:0;gap:8px;align-items:center;flex-wrap:wrap"><h3 style="margin:0">${esc(e.title)}</h3>${pill(e.status)}
          <span class="small dim">${esc(j.pc)} · ${esc(e.date)} ${esc(e.time)}</span><span style="flex:1"></span>
          ${e.resume ? '<button class="btn sm go" id="hoCopyR">Copy resume prompt</button>' : ''}<button class="btn sm" id="hoCopyA">Copy entry</button><button class="btn sm quiet" id="hoEdit">Edit</button></div>
        <div class="hoBody">${md(e.md.split('\n').slice(1).join('\n'))}</div>`;
      const cp = (txt, m) => navigator.clipboard.writeText(txt).then(() => say(m), () => say('Could not copy', true));
      if ($e('hoCopyR')) $e('hoCopyR').onclick = () => cp(e.resume, 'Resume prompt copied');
      $e('hoCopyA').onclick = () => cp(e.md, 'Entry copied');
      $e('hoEdit').onclick = () => fill(Object.assign({pc: j.pc}, parse(e)));
    } catch (err) { $e('hoShow').innerHTML = `<p class="small">${esc(err.message)}</p>`; }
  }

  function parse(e) {          // entry markdown -> form fields
    const out = {title: e.title, status: e.status}; const map = {'Where things are': 'where', 'Done so far': 'done', 'Next steps': 'next', 'Gotchas / decisions': 'gotchas', 'Resume prompt': 'resume'};
    let key = null;
    e.md.split('\n').slice(1).forEach(line => {
      const m = /^\*\*(.+?):\*\*\s*(.*)$/.exec(line);
      if (m) { key = map[m[1]] || null; if (key) out[key] = m[2]; return; }
      if (key) out[key] = (out[key] ? out[key] + '\n' : '') + line;
    });
    for (const k in out) if (typeof out[k] === 'string') out[k] = out[k].trim();
    return out;
  }

  function fill(f) {
    $e('hoFormT').textContent = f.title ? 'Update entry' : 'New entry';
    if (f.pc) $e('hoPcSel').value = f.pc;
    $e('hoTitle').value = f.title || ''; $e('hoStatus').value = f.status || 'in progress';
    $e('hoWhere').value = f.where || ''; $e('hoDone').value = f.done || ''; $e('hoNext').value = f.next || ''; $e('hoGot').value = f.gotchas || ''; $e('hoRes').value = f.resume || '';
    $e('hoTitle').focus();
  }

  async function save() {
    const b = {action: 'save', pc: $e('hoPcSel').value, title: $e('hoTitle').value.trim(), status: $e('hoStatus').value, where: $e('hoWhere').value,
               done: $e('hoDone').value, next: $e('hoNext').value, gotchas: $e('hoGot').value, resume: $e('hoRes').value};
    if (!b.title) return say('Give it a project / chat name', true);
    $e('hoSave').disabled = true; $e('hoStat').textContent = 'saving...';
    try {
      const r = await fetch('/api/x/handoffs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)});
      const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status);
      $e('hoStat').textContent = ''; say(j.message || 'Saved');
      setTimeout(async () => { await load(); open(b.pc, b.title); }, b.pc === (D && D.hub) ? 200 : 8000);
    } catch (e) { $e('hoStat').textContent = ''; say(e.message, true); } finally { $e('hoSave').disabled = false; }
  }

  async function load() {
    if (!isOn()) return;
    try { const r = await fetch('/api/x/handoffs'); if (r.ok) { D = await r.json(); draw(); } } catch (e) {}
  }
  function start() { add(); setInterval(load, 15000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
