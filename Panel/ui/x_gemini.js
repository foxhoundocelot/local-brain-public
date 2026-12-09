// x_gemini.js - the Gemini tab (parts\94q_gemini_desk.py, Dec 8 2026). Open Gemini in its own window, switch the review
// bridge on/off, send things for review and read Gemini's answers. Gemini can't be shown inside this page (Google blocks
// framing), so "Open Gemini" starts an Edge app window locked to gemini.google.com with its own profile.
// Everything drawn from data goes through esc(); buttons carry data-act and one click handler reads them.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); else if (bad) console.warn(m); };
  const put = (el, html) => { if (el && el._h !== html) { el._h = html; el.innerHTML = html; } };
  const isOn = () => { const w = $e('gmWrap'); return !!w && w.offsetParent !== null; };
  const when = s => String(s || '').replace('T', ' ').slice(0, 16);
  const ASK = 'Check the Local-Brain review inbox with lb_inbox_list, read the newest waiting item with lb_inbox_read, and answer it with lb_reply_submit.';
  const KIND = {code_review: 'Code review', video_check: 'Video check', plan_review: 'Plan review', log_triage: 'Log check', question: 'Question'};
  let S = null, filt = 'waiting', sel = '', D = null, busy = false;

  async function get(u) { const r = await fetch(u); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status)); return j; }
  async function post(body) {
    try {
      const r = await fetch('/api/x/gemini', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status));
      return j;
    } catch (e) { say(e.message, true); return null; }
  }
  async function copy(t) { try { await navigator.clipboard.writeText(t); return true; } catch (e) { return false; } }

  const CSS = `
#gmWrap{max-width:1180px;margin:0 auto;padding:6px 4px 30px;font-size:14px;line-height:1.45}
#gmWrap h1{font-size:22px;margin:0 0 4px} #gmWrap .gmSub{opacity:.75;margin:0 0 14px}
#gmWrap .gmGrid{display:grid;grid-template-columns:340px 1fr;gap:14px;align-items:start}
#gmWrap .gmCard{border:1px solid rgba(127,127,127,.35);border-radius:10px;padding:12px 14px;margin-bottom:12px;background:rgba(127,127,127,.06)}
#gmWrap .gmCard h2{font-size:15px;margin:0 0 8px}
#gmWrap button.gmBtn{padding:7px 12px;border-radius:7px;border:1px solid rgba(127,127,127,.5);background:rgba(127,127,127,.12);color:inherit;cursor:pointer;margin:3px 6px 3px 0;font:inherit}
#gmWrap button.gmBtn.big{font-size:16px;padding:10px 18px;background:#3d6df2;color:#fff;border-color:#3d6df2}
#gmWrap button.gmBtn:disabled{opacity:.45;cursor:default}
#gmWrap .gmDot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;background:#888;vertical-align:middle}
#gmWrap .gmDot.on{background:#3c3} #gmWrap .gmDot.off{background:#c44}
#gmWrap .gmTabs button{border:0;background:none;color:inherit;padding:5px 10px;border-bottom:2px solid transparent;cursor:pointer;font:inherit}
#gmWrap .gmTabs button.cur{border-bottom-color:#3d6df2;font-weight:600}
#gmWrap .gmRow{padding:8px 10px;border-radius:7px;cursor:pointer;border:1px solid transparent}
#gmWrap .gmRow:hover{background:rgba(127,127,127,.1)} #gmWrap .gmRow.cur{border-color:#3d6df2}
#gmWrap .gmTag{font-size:11px;padding:1px 7px;border-radius:9px;background:rgba(127,127,127,.2);margin-right:6px}
#gmWrap .gmV{font-weight:700} #gmWrap .gmV.bad{color:#e55} #gmWrap .gmV.good{color:#3b3}
#gmWrap pre{white-space:pre-wrap;word-break:break-word;background:rgba(127,127,127,.1);padding:8px;border-radius:6px;max-height:420px;overflow:auto;font-size:12.5px}
#gmWrap select{padding:6px;border-radius:6px;max-width:100%;font:inherit}
#gmWrap .gmMuted{opacity:.7;font-size:12.5px} #gmWrap ol{margin:4px 0 0 18px;padding:0}
@media (max-width:900px){#gmWrap .gmGrid{grid-template-columns:1fr}}`;

  function vclass(v) { v = String(v || ''); return /NO-GO|PROBLEM/.test(v) ? 'bad' : /^(GO|OK)$/.test(v) ? 'good' : ''; }

  function drawSide() {
    const b = S.bridge;
    let br;
    if (!b.installed) br = '<p>The bridge is not installed yet.</p>';
    else if (!b.set_up) br = '<p>Not set up yet: double-click <b>Tools\\Gemini-Bridge-Setup.bat</b> once.</p>';
    else br = `<p><span class="gmDot ${b.on ? 'on' : 'off'}"></span><b>${b.on ? 'On' : 'Off'}</b>${b.on && b.host ? ' <span class="gmMuted">(' + esc(b.host) + ')</span>' : ''}</p>
      ${b.switched_off ? '<p class="gmMuted">The panic switch is set (Review-Queue\\BRIDGE-OFF): Gemini gets "switched off" until you delete that file.</p>' : ''}
      <button class="gmBtn" data-act="bridge_on" ${b.on || busy ? 'disabled' : ''}>Turn on</button>
      <button class="gmBtn" data-act="bridge_off" ${!b.on || busy ? 'disabled' : ''}>Turn off</button>
      <button class="gmBtn" data-act="address" ${!b.on ? 'disabled' : ''}>Copy Gemini address</button>
      <p class="gmMuted">Stops by itself after ${esc(b.idle_off_minutes ?? 120)} minutes with no calls. The address is like a password.</p>`;
    const st = (S.staged || []).map(f => `<option value="${esc(f.name)}">${esc(f.name)} (${esc(f.when)})</option>`).join('');
    put($e('gmSide'), `
      <div class="gmCard"><h2>Gemini</h2>
        <button class="gmBtn big" data-act="open" ${S.edge ? '' : 'disabled'}>Open Gemini</button>
        <p class="gmMuted">${S.edge ? 'Opens in its own window (no address bar, its own sign-in). Google doesn’t allow it inside this page.' : 'Microsoft Edge was not found on this PC.'}</p></div>
      <div class="gmCard"><h2>Review bridge</h2>${br}</div>
      <div class="gmCard"><h2>Send for review</h2>
        <select id="gmStaged"><option value="">Pick a staged folder…</option>${st}</select><br>
        <button class="gmBtn" data-act="queue_staged">Send to the queue</button>
        <p class="gmMuted">Takes the folder's brief (.md) and diff (.patch). Then tell Gemini:</p>
        <pre>${esc(ASK)}</pre><button class="gmBtn" data-act="copy_ask">Copy that</button></div>
      <div class="gmCard"><h2>First time only</h2><ol>
        <li>Turn the bridge on, then <b>Copy Gemini address</b>.</li>
        <li>Open Gemini, sign in, and add the address as a custom MCP app (no sign-in for the app).</li>
        <li>After that, just turn the bridge on when you want Gemini to check things.</li></ol></div>`);
  }

  function drawList() {
    const c = S.counts || {};
    const tabs = ['waiting', 'answered', 'done'].map(k => `<button data-act="filt" data-k="${k}" class="${filt === k ? 'cur' : ''}">${k[0].toUpperCase() + k.slice(1)} (${esc(c[k] || 0)})</button>`).join('');
    const rows = (S.items || []).filter(i => i.state === filt).map(i => `<div class="gmRow ${sel === i.id ? 'cur' : ''}" data-act="pick" data-id="${esc(i.id)}">
        <span class="gmTag">${esc(KIND[i.kind] || i.kind)}</span><b>${esc(i.title)}</b>
        ${i.verdict ? ` <span class="gmV ${vclass(i.verdict)}">${esc(i.verdict)}</span>` : ''}
        <div class="gmMuted">${esc(when(i.created))}${i.from ? ' · from ' + esc(i.from) : ''}${i.replies ? ' · ' + esc(i.replies) + ' repl' + (i.replies > 1 ? 'ies' : 'y') : ''}${i.clips.length ? ' · needs a clip uploaded' : ''}</div></div>`).join('');
    put($e('gmList'), `<div class="gmCard"><div class="gmTabs">${tabs}</div>${rows || '<p class="gmMuted">Nothing here.</p>'}</div>`);
  }

  function drawItem() {
    if (!D) { put($e('gmItem'), sel ? '<div class="gmCard">Loading…</div>' : ''); return; }
    const e = D.item || {};
    const clips = (e.attachments || []).map(a => `<div>\u{1F3AC} ${esc(a.name)} <button class="gmBtn" data-act="reveal" data-name="${esc(a.name)}">Show in folder</button></div>`).join('');
    const reps = (D.replies || []).map(r => `<div class="gmCard"><h2>Reply ${esc(r.rev)} · <span class="gmV ${vclass(r.verdict)}">${esc(r.verdict)}</span> <span class="gmMuted">${esc(r.by)} ${esc(when(r.at))}</span></h2>
        <p>${esc(r.summary)}</p>
        ${(r.findings || []).length ? '<ul>' + r.findings.map(f => `<li><b>${esc(f.severity)}</b> ${f.file ? esc(f.file) + (f.line ? ':' + esc(f.line) : '') + ' — ' : ''}${esc(f.text)}</li>`).join('') + '</ul>' : ''}
        ${r.body_markdown ? '<pre>' + esc(r.body_markdown) + '</pre>' : ''}
        ${r._patch ? '<p class="gmMuted">Patch draft (saved, not applied):</p><pre>' + esc(r._patch) + '</pre>' : ''}</div>`).join('');
    put($e('gmItem'), `<div class="gmCard"><h2>${esc(e.title)}</h2>
        <p class="gmMuted">${esc(KIND[e.kind] || e.kind)} · ${esc(when(e.created))} · ${esc(e.id)}</p>
        <p>${esc(e.ask)}</p>${e.context ? '<pre>' + esc(e.context) + '</pre>' : ''}
        ${clips ? '<p><b>Gemini needs this uploaded in its chat:</b></p>' + clips : ''}
        ${D.bucket === 'pending' ? '<button class="gmBtn" data-act="archive">Move to done</button>' : ''}</div>
      ${reps || '<p class="gmMuted">No reply from Gemini yet.</p>'}`);
  }

  function draw() { if (!S) return; drawSide(); drawList(); drawItem(); }

  async function load() {
    try { S = await get('/api/x/gemini'); } catch (e) { put($e('gmSide'), '<div class="gmCard">' + esc(e.message) + '</div>'); return; }
    if (sel) { try { D = await get('/api/x/gemini/item?id=' + encodeURIComponent(sel)); } catch (e) { sel = ''; D = null; } }
    draw();
  }

  async function click(ev) {
    const b = ev.target.closest('[data-act]'); if (!b) return;
    const a = b.dataset.act;
    if (a === 'filt') { filt = b.dataset.k; sel = ''; D = null; return draw(); }
    if (a === 'pick') { sel = b.dataset.id; D = null; draw(); return load(); }
    if (a === 'copy_ask') { say(await copy(ASK) ? 'Copied. Paste it into Gemini.' : 'Could not copy: select the text instead.', false); return; }
    if (a === 'address') { const j = await post({action: 'address'}); if (j) say(await copy(j.address) ? j.message : 'Could not copy the address.', false); return; }
    if (a === 'queue_staged') {
      const f = ($e('gmStaged') || {}).value; if (!f) return say('Pick a folder first.', true);
      const j = await post({action: 'queue_staged', folder: f}); if (j) { say(j.message); filt = 'waiting'; load(); } return;
    }
    if (a === 'archive') { const j = await post({action: 'archive', id: sel}); if (j) { say(j.message); load(); } return; }
    if (a === 'reveal') { const j = await post({action: 'reveal', id: sel, name: b.dataset.name}); if (j) say(j.message); return; }
    if (a === 'open' || a === 'bridge_on' || a === 'bridge_off') {
      busy = true; draw(); const j = await post({action: a}); if (j) say(j.message);
      setTimeout(() => { busy = false; load(); }, a === 'open' ? 500 : 8000); return;
    }
  }

  function add() {
    if ($e('gemini')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'gemini'; b.textContent = 'Gemini';
    const after = nav.querySelector('button[data-page="staff"]') || nav.querySelector('button[data-page="room"]') || nav.querySelector('button[data-page="chat"]');
    nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'gemini';
    s.innerHTML = `<style>${CSS}</style><div id="gmWrap"><h1>Gemini</h1><p class="gmSub">Gemini as an outside checker: you talk to it in its own window; it reads the review queue and writes answers through the bridge.</p>
      <div class="gmGrid"><div id="gmSide"></div><div><div id="gmList"></div><div id="gmItem"></div></div></div></div>`;
    (document.querySelector('main') || document.body).appendChild(s);
    $e('gmWrap').addEventListener('click', e => { click(e).catch(x => say(x.message, true)); });
    nav.addEventListener('click', e => { if (e.target.dataset && e.target.dataset.page === 'gemini') setTimeout(load, 0); });
  }
  function start() { add(); load(); setInterval(() => { if (isOn()) load(); }, 5000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
