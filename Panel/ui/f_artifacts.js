// f_artifacts.js - Block F on the Chat page (parts\89*.py): the bar above the message box (project, job skill, "Check answers",
// "Make artifacts", Local only), the project binding for every chat request, and artifacts: a ```artifact block in an answer is
// saved, replaced by a card, and opened in a side panel (sandboxed: it cannot reach Local-Brain or the internet).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const wsq = () => 'user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin);
  const get = async p => { const r = await fetch(p + (p.includes('?') ? '&' : '?') + wsq()); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const post = async (p, b) => { const r = await fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem('lbf-' + k); localStorage.setItem('lbf-' + k, v); } catch (e) {} };
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };

  const F = window.LBF = window.LBF || {};
  F.project = null;                                   // {id, name} while the Chat page is inside a project
  try { F.project = JSON.parse(sessionStorage.getItem('lbf-project') || 'null'); } catch (e) {}
  F.check = store('check') === '1';
  F.art = store('art') !== '0';
  F.skill = 'auto';                                   // 'auto' | 'off' | a skill id
  F.autoSkill = null; F.skillOff = false;

  // ------------------------------------------------------------------ every chat request carries the project (and the chat switches)
  const realFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    try {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      if (/^\/api\/(chat$|chat\?|chats)/.test(url)) {
        const pid = F.project && F.project.id;
        if (init && init.method === 'POST' && typeof init.body === 'string') {
          const b = JSON.parse(init.body);
          if (pid) b.project = pid;
          if (/^\/api\/chat$/.test(url)) {
            b.artifacts = !!F.art;
            b.check = !!F.check;
            if (F.skill === 'off' || F.skillOff) b.skill = '';
            else if (F.skill !== 'auto') b.skill = F.skill;
            F.skillOff = false; setTimeout(drawSkill, 0);
          }
          init = Object.assign({}, init, {body: JSON.stringify(b)});
        } else if (pid && (!init || !init.method || init.method === 'GET')) {
          input = url + (url.includes('?') ? '&' : '?') + 'project=' + encodeURIComponent(pid);
        }
      }
    } catch (e) { /* never break a request */ }
    return realFetch(input, init);
  };

  // ------------------------------------------------------------------ the bar above the message box
  function bar() {
    const box = $e('chatBox'); if (!box || $e('fBar')) return;
    const d = document.createElement('div'); d.id = 'fBar'; d.className = 'acts';
    d.style.cssText = 'margin:6px 0;gap:8px;align-items:center;flex-wrap:wrap';
    d.innerHTML = `<span id="fProj"></span><span id="fSkill"></span>
      <label style="margin:0;display:flex;align-items:center;gap:6px" title="Force one job skill for the next messages, or let the chat pick">Skill
        <select id="fSkillSel" style="width:auto;padding:3px 6px"><option value="auto">pick by the message</option><option value="off">none</option></select></label>
      <label class="chk" style="margin:0" title="A second model checks each answer and the writer fixes what it finds. About 3x slower. Minerva only, no tools."><input type="checkbox" id="fCheck"> Check answers</label>
      <label class="chk" style="margin:0" title="The chat AI may make pages, tables, charts and documents you keep (they open beside the chat)"><input type="checkbox" id="fArt"> Make artifacts</label>
      <span id="fLock" class="small" style="display:none;color:var(--heat,#f2b441)">Local only — nothing leaves the cluster</span>`;
    box.parentNode.insertBefore(d, box);
    $e('fCheck').checked = F.check; $e('fArt').checked = F.art;
    $e('fCheck').onchange = () => { F.check = $e('fCheck').checked; store('check', F.check ? '1' : '0'); };
    $e('fArt').onchange = () => { F.art = $e('fArt').checked; store('art', F.art ? '1' : '0'); };
    $e('fSkillSel').onchange = () => { F.skill = $e('fSkillSel').value; drawSkill(); };
    const inp = $e('chatIn'); let t = null;
    if (inp) inp.addEventListener('input', () => { clearTimeout(t); t = setTimeout(pickSkill, 450); });
    loadSkills(); drawProj(); lockBadge();
  }
  async function loadSkills() {
    try { const r = await get('/api/f/skills'); const sel = $e('fSkillSel'); if (!sel) return;
      sel.innerHTML = '<option value="auto">pick by the message</option><option value="off">none</option>' + (r.skills || []).map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
      sel.value = F.skill; } catch (e) {}
  }
  F.reloadSkills = loadSkills;
  async function pickSkill() {
    if (F.skill !== 'auto') return;
    const q = ($e('chatIn') || {}).value || '';
    if (q.trim().length < 6) { F.autoSkill = null; drawSkill(); return; }
    try { const r = await get('/api/f/skills?pick=1&q=' + encodeURIComponent(q.slice(-1500))); F.autoSkill = r.skill; } catch (e) { F.autoSkill = null; }
    drawSkill();
  }
  function chip(html, title) { return `<span class="fchip" title="${esc(title || '')}" style="display:inline-flex;gap:6px;align-items:center;border:1px solid var(--line);border-radius:12px;padding:2px 4px 2px 10px;font-size:12px">${html}</span>`; }
  function drawSkill() {
    const el = $e('fSkill'); if (!el) return;
    let s = null;
    if (F.skill !== 'auto' && F.skill !== 'off') { const o = [...($e('fSkillSel') || {options: []}).options].find(x => x.value === F.skill); s = {name: o ? o.textContent : F.skill, forced: true}; }
    else if (F.skill === 'auto' && F.autoSkill && !F.skillOff) s = F.autoSkill;
    el.innerHTML = s ? chip(`Skill: <b>${esc(s.name)}</b><button class="btn sm quiet" id="fSkillX" title="Not for this message" style="padding:0 6px">×</button>`, s.forced ? 'Chosen in the Skill list' : 'Picked from your message') : '';
    if ($e('fSkillX')) $e('fSkillX').onclick = () => { if (s.forced) { F.skill = 'auto'; $e('fSkillSel').value = 'auto'; } else F.skillOff = true; drawSkill(); };
  }
  function drawProj() {
    const el = $e('fProj'); if (!el) return;
    el.innerHTML = F.project ? chip(`Project: <b>${esc(F.project.name)}</b><button class="btn sm quiet" id="fProjX" title="Leave the project (chats go back to your normal list)" style="padding:0 6px">×</button>`, 'Chats here use the project\'s instructions, memory and files, and are saved in the project') : '';
    if ($e('fProjX')) $e('fProjX').onclick = () => F.setProject(null);
    const idle = $e('chatIdle'); if (idle) idle.textContent = F.project ? 'Ask something to start. This chat is inside the project "' + F.project.name + '" and is saved there.' : 'Ask something to start.';
  }
  F.setProject = function (p, chatId) {
    F.project = p ? {id: p.id, name: p.name} : null;
    try { sessionStorage.setItem('lbf-project', JSON.stringify(F.project)); } catch (e) {}
    drawProj();
    try { if (typeof chatBusy !== 'undefined' && chatBusy) return; if (typeof newChat === 'function') newChat(); drawProj(); if (typeof loadChats === 'function') loadChats();
      if (chatId && typeof openChat === 'function') setTimeout(() => openChat(chatId), 200); } catch (e) {}
  };
  async function lockBadge() {
    try { const r = await get('/api/f/models'); F.lock = !!r.lock; } catch (e) { return; }
    const el = $e('fLock'); if (el) el.style.display = F.lock ? '' : 'none';
    let hb = $e('fLockTop');
    if (F.lock && !hb) { hb = document.createElement('div'); hb.id = 'fLockTop'; hb.textContent = 'Local only — nothing leaves the cluster';
      hb.style.cssText = 'position:fixed;top:6px;right:340px;z-index:50;font-size:12px;padding:3px 10px;border-radius:10px;background:#3a2a00;color:#fc6;border:1px solid #fc6'; document.body.appendChild(hb); }
    if (!F.lock && hb) hb.remove();
  }
  F.lockBadge = lockBadge;

  // ------------------------------------------------------------------ artifacts in answers
  const BLOCK = /```artifact([^\n]*)\n([\s\S]*?)\n```/g;
  // Nov 25: local models sometimes write <artifact title="..."> ... </artifact> instead (the tag style they learned elsewhere),
  // sometimes inside a ```html fence. Those count too, so the page gets a card instead of raw HTML.
  const TAG = /(```[a-z]*\s*\n)?<artifact\b([^>]*)>[ \t]*\n?([\s\S]*?)\n?[ \t]*<\/artifact>(\s*\n```)?/gi;
  function findArts(text) {
    const out = []; let m;
    BLOCK.lastIndex = 0; while ((m = BLOCK.exec(text))) out.push({all: m[0], head: m[1], content: m[2], at: m.index, style: 'fence'});
    TAG.lastIndex = 0; while ((m = TAG.exec(text))) {
      // keep a surrounding ``` fence only when both ends are there
      let all = m[0], at = m.index;
      if (m[1] && !m[4]) { all = all.slice(m[1].length); at += m[1].length; }
      if (m[4] && !m[1]) all = all.slice(0, all.length - m[4].length);
      if (out.some(f => at < f.at + f.all.length && f.at < at + all.length)) continue;   // inside a ```artifact block: that one wins
      let head = m[2] || '';
      const a = attrs(head), c = m[3];
      if (!a.kind) {   // no kind=: guess it from type= or from the content
        const t = String(a.type || '').toLowerCase();
        const k = /html/.test(t) || /^\s*</.test(c) ? 'page' : /csv/.test(t) ? 'sheet' : /json/.test(t) ? 'chart' : 'doc';
        head += ' kind=' + k;
      }
      out.push({all, head, content: c, at, style: 'tag', tagHead: m[2] || ''});
    }
    return out.sort((x, y) => x.at - y.at);
  }
  // ------------------------------------------------------------------ tidy answers (Nov 25)
  // The local model's answer can end with "[Checked: tool, tool]" and start with "[Saved to memory: ...]": those go behind the
  // steps arrow (closed until clicked). HTML written straight into an answer (not in a ``` block) is turned into plain words,
  // or, when "Make artifacts" is on and it is a whole page, into an artifact card. Code in ``` blocks is never touched.
  const KEEP = /```[\s\S]*?(?:```|$)|<artifact\b[^>]*>[\s\S]*?<\/artifact>/gi;
  function htmlToText(h) {
    let t = h.replace(/<!DOCTYPE[^>]*>/gi, '').replace(/<(head|style|script)\b[\s\S]*?<\/\1>/gi, '').replace(/<!--[\s\S]*?-->/g, '');
    t = t.replace(/<br\s*\/?>/gi, '\n').replace(/<li\b[^>]*>/gi, '\n• ').replace(/<\/(p|div|h[1-6]|li|tr|ul|ol|section|article|header|footer|table)>/gi, '\n')
         .replace(/<(h[1-6])\b[^>]*>/gi, '\n').replace(/<\/t[dh]>/gi, '  ').replace(/<[^>]+>/g, '');
    t = t.replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
    return t.split('\n').map(l => l.replace(/[ \t]+/g, ' ').trim()).join('\n').replace(/\n{3,}/g, '\n\n').trim();
  }
  function tidyPlain(seg, artOn) {
    // a whole page written straight into the answer
    const pg = /(<!DOCTYPE html[^>]*>\s*)?<html\b[\s\S]*?<\/html>/i.exec(seg);
    if (pg) {
      const title = (/<title>([^<]*)<\/title>/i.exec(pg[0]) || [])[1] || 'Page';
      const repl = artOn ? '\n```artifact kind=page title="' + title.replace(/"/g, "'").trim() + '"\n' + pg[0].trim() + '\n```\n' : '\n' + htmlToText(pg[0]) + '\n';
      seg = seg.slice(0, pg.index) + repl + seg.slice(pg.index + pg[0].length);
      if (artOn) return seg;
    }
    // only real layout HTML counts (two or more block tags), so "temp < 80" or one <b>word</b> stays as it is
    const blocks = seg.match(/<\/?(?:div|p|br|h[1-6]|ul|ol|li|table|tr|td|section|article|header|footer|html|body|span)\b[^>]*>/gi) || [];
    return blocks.length >= 2 ? htmlToText(seg) : seg;
  }
  function tidyText(text, artOn) {
    let t = String(text || ''), checked = [], saved = '';
    const c = /\n*\[Checked: ([^\]\n]*)\]\s*$/.exec(t);
    if (c) { checked = c[1].split(/,\s*/).filter(Boolean); t = t.slice(0, c.index); }
    const sv = /^\s*\[Saved to memory: ([^\]]*)\]\s*/.exec(t);
    if (sv) { saved = sv[1]; t = t.slice(sv[0].length); }
    let out = '', pos = 0, m; KEEP.lastIndex = 0;
    while ((m = KEEP.exec(t))) { out += tidyPlain(t.slice(pos, m.index), artOn) + m[0]; pos = m.index + m[0].length; if (!m[0].length) KEEP.lastIndex++; }
    out += tidyPlain(t.slice(pos), artOn);
    out = out.replace(/\n{3,}/g, '\n\n').trim();
    return {text: out, checked, saved, changed: out !== String(text || '').trim()};
  }
  // the steps arrow: a fresh answer already has one (panel.html); an answer from a saved chat gets one when there is something to show
  function addNotes(box, body, t) {
    const lines = [];
    if (t.checked.length) lines.push('Checked: ' + t.checked.join(', '));
    if (t.saved) lines.push('Saved to memory: ' + t.saved);
    if (!lines.length) return;
    let cst = box.querySelector(':scope > .cst'), cs = box.querySelector(':scope > .csteps');
    if (!cst) {
      cst = document.createElement('div'); cst.className = 'cst done old';
      cst.innerHTML = '<span class="sp"></span><span class="t">Steps</span><span class="tm"></span>';
      cs = document.createElement('div'); cs.className = 'csteps';
      box.insertBefore(cs, body); box.insertBefore(cst, cs);
    }
    const live = !cst.classList.contains('old'), had = cs.children.length;   // a fresh answer already lists its "Checking ..." steps
    for (const l of lines) if (!(live && had && /^Checked/.test(l))) { const d = document.createElement('div'); d.textContent = l; cs.appendChild(d); }
    if (!cst.querySelector('.ar')) {
      cst.insertAdjacentHTML('beforeend', '<span class="ar">▸</span>'); cst.title = 'Show the steps';
      cst.onclick = () => { const o = cs.classList.toggle('open'); cst.querySelector('.ar').textContent = o ? '▾' : '▸'; };
    }
  }

  function attrs(h) { const a = {}; h.replace(/(\w+)=("([^"]*)"|'([^']*)'|(\S+))/g, (m, k, _v, q1, q2, bare) => { a[k.toLowerCase()] = q1 ?? q2 ?? bare; return ''; }); return a; }
  async function processMsg(box, fresh) {
    if (!box || box.dataset.fArt) return;
    let body = box.querySelector(':scope > div:not(.cst):not(.csteps)') || box;
    let text = body.textContent || '';
    const artOn = !!($e('fArt') && $e('fArt').checked);
    const td = tidyText(text, artOn);
    if (td.changed || td.checked.length || td.saved) {
      box.dataset.fArt = '1';
      if (body === box) {   // an answer from a saved chat: words straight in the box, so give them their own div first
        body = document.createElement('div'); box.textContent = ''; box.appendChild(body);
      }
      if (td.changed) { body.textContent = td.text; text = td.text; try { if (typeof madePlayers === 'function') madePlayers(text, body); } catch (e) {} }
      addNotes(box, body, td);
    }
    if (!text.includes('```artifact') && !/<artifact\b/i.test(text)) return;
    box.dataset.fArt = '1';
    const found = findArts(text);
    if (!found.length) return;
    const saved = [];
    for (const f of found) {
      const a = attrs(f.head);
      try { const r = await post('/api/f/artifact', {action: 'save', project: F.project && F.project.id, kind: a.kind || 'doc', title: a.title || '', id: a.id || '', text: f.content, by: 'chat'});
        saved.push(Object.assign({}, f, {r})); }
      catch (e) { saved.push(Object.assign({}, f, {err: e.message})); }
    }
    // the answer again: words as they were, each block replaced by a card
    body.textContent = ''; let pos = 0;
    for (const s of saved) {
      body.appendChild(document.createTextNode(text.slice(pos, s.at))); pos = s.at + s.all.length;
      const c = document.createElement('div'); c.className = 'fart';
      c.style.cssText = 'border:1px solid var(--line);border-left:4px solid var(--heat,#f2b441);border-radius:8px;padding:8px 10px;margin:8px 0;display:flex;gap:10px;align-items:center;white-space:normal';
      if (s.err) c.innerHTML = `<span>Artifact could not be saved: ${esc(s.err)}</span>`;
      else { c.innerHTML = `<span style="flex:1"><b>${esc(s.r.title)}</b><br><span class="small dim">${esc(s.r.kind)} · version ${s.r.v}${s.r.same ? ' (unchanged)' : ''}</span></span><button class="btn sm go">Open</button>`;
        c.querySelector('button').onclick = () => F.openArt(F.project && F.project.id, s.r.id); }
      body.appendChild(c);
    }
    body.appendChild(document.createTextNode(text.slice(pos)));
    // the chat keeps the block (the model needs it to make version 2) but with its id, so an edit becomes a new version
    try {
      if (fresh && typeof chat !== 'undefined') {
        for (let i = chat.length - 1; i >= 0; i--) if (chat[i].role === 'assistant') {
          let t = chat[i].content;
          for (const s of saved) if (s.r && !attrs(s.head).id) {
            if (s.style === 'tag') t = t.replace('<artifact' + s.tagHead + '>', '<artifact' + s.tagHead + ' id=' + s.r.id + '>');
            else t = t.replace('```artifact' + s.head + '\n', '```artifact' + s.head + ' id=' + s.r.id + '\n');
          }
          chat[i].content = t; break; }
      }
    } catch (e) {}
    const first = saved.find(s => s.r && !s.r.same);
    if (fresh && first) F.openArt(F.project && F.project.id, first.r.id);
  }
  function watch() {
    const log = $e('chatLog'); if (!log || log.dataset.fWatch) return; log.dataset.fWatch = '1';
    new MutationObserver(muts => {
      for (const mu of muts) {
        if (mu.type === 'attributes' && mu.target.classList && mu.target.classList.contains('cst') && mu.target.classList.contains('done')) processMsg(mu.target.parentNode, true);
        for (const n of mu.addedNodes || []) if (n.nodeType === 1 && n.classList.contains('msg') && n.classList.contains('ai') && !n.querySelector('.cst:not(.old)')) setTimeout(() => processMsg(n, false), 50);
      }
    }).observe(log, {childList: true, subtree: true, attributes: true, attributeFilter: ['class']});
  }

  // ------------------------------------------------------------------ the side panel
  function panel() {
    let p = $e('artPanel'); if (p) return p;
    p = document.createElement('div'); p.id = 'artPanel';
    p.style.cssText = 'position:fixed;top:0;right:0;width:min(46vw,760px);height:100vh;background:var(--panel,#1c2733);border-left:2px solid var(--heat,#f2b441);z-index:60;display:none;flex-direction:column;box-shadow:-8px 0 24px #0008';
    p.innerHTML = `<div style="display:flex;gap:6px;align-items:center;padding:8px;border-bottom:1px solid var(--line)">
        <b id="apTitle" style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></b>
        <select id="apVer" style="width:auto;padding:3px 6px" title="Version"></select>
        <button class="btn sm" id="apFull" title="Open on its own page">Full screen</button><button class="btn sm" id="apCopy">Copy</button><button class="btn sm" id="apDl">Download</button><button class="btn sm quiet" id="apClose">Close</button></div>
      <iframe id="apFrame" sandbox="allow-scripts" referrerpolicy="no-referrer" style="flex:1;border:0;background:#111;width:100%"></iframe>
      <div class="small dim" style="padding:4px 8px">Runs sandboxed: it cannot reach Local-Brain or the internet.</div>`;
    document.body.appendChild(p);
    $e('apClose').onclick = () => { p.style.display = 'none'; };
    $e('apVer').onchange = () => F.openArt(p.dataset.proj || null, p.dataset.id, $e('apVer').value);
    $e('apFull').onclick = () => window.open('/api/f/artifact/raw?' + wsq() + '&p=' + encodeURIComponent(p.dataset.proj || '') + '&id=' + encodeURIComponent(p.dataset.id) + '&v=' + encodeURIComponent(p.dataset.v), '_blank', 'noopener');
    $e('apCopy').onclick = async () => { try { await navigator.clipboard.writeText(F.cur.text); say('Copied.'); } catch (e) { say('Copy did not work here: ' + e.message, true); } };
    $e('apDl').onclick = () => { const ext = {page: 'html', sheet: 'csv', chart: 'json', doc: 'md'}[F.cur.kind] || 'txt';
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([F.cur.text], {type: 'text/plain'})); a.download = (F.cur.id || 'artifact') + '-v' + F.cur.v + '.' + ext; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); };
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && p.style.display !== 'none' && !document.querySelector('dialog[open]')) p.style.display = 'none'; });
    return p;
  }
  F.openArt = async function (proj, id, v) {
    const p = panel();
    let a; try { a = await get('/api/f/artifact?p=' + encodeURIComponent(proj || '') + '&id=' + encodeURIComponent(id) + (v ? '&v=' + encodeURIComponent(v) : '')); } catch (e) { say('Could not open it: ' + e.message, true); return; }
    F.cur = a; p.dataset.proj = proj || ''; p.dataset.id = a.id; p.dataset.v = a.v;
    $e('apTitle').textContent = a.title + '  (' + a.kind + ')';
    $e('apVer').innerHTML = a.versions.slice().reverse().map(x => `<option value="${x.n}" ${x.n === a.v ? 'selected' : ''}>v${x.n} · ${esc(String(x.at).slice(5, 16))}</option>`).join('');
    $e('apFrame').srcdoc = a.html;
    p.style.display = 'flex';
  };
  window.LBArt = {open: (proj, id, v) => F.openArt(proj, id, v)};

  function start() { bar(); watch(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  setInterval(() => { bar(); watch(); }, 3000);
  setInterval(lockBadge, 30000);
})();
