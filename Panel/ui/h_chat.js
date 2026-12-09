/* Local-Brain new look: Chat page (h_chat.js). Moves the page's own elements (same ids, same handlers) into the Board Rooms
   layout (Dec 4, the owner: "make the chat window laid out like the board room tab"): conversations list | conversation |
   side panel (who answers, then Details / Library / Computer). Narrow windows: the who-answers row on top, the list and the
   side panel are drawers (CHATS / PANEL). Only when the new look is on. */
(function () {
  if (!document.documentElement.classList.contains('lb-shell')) return;
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const open = p => { const b = document.querySelector(`nav button[data-page="${p}"]`); if (b) b.click(); };
  const TILE = {local: ['LOC', '#FF9900'], gemini: ['GEM', '#99CCFF'], auto: ['AUTO', '#CC99CC'], escalate: ['1ST', '#FFCC99'],
    switchyard: ['SWY', '#9999FF'], nvidia: ['NV', '#33CC66'], openrouter: ['OR', '#99CCFF'], groq: ['GRQ', '#FF9966'],
    cerebras: ['CER', '#CC99CC'], google: ['GGL', '#99CCFF'], claude: ['CLD', '#FFCC99'], deepseek: ['DSK', '#9999FF']};
  const NODE = [[/cortex|z440|storage-pc/i, 'Z440'], [/shop|shop-laptop/i, 'SHOP'], [/thin|thin-laptop/i, 'THIN'], [/surface|arm-laptop/i, 'SURF'], [/am5|am5-pc/i, 'AM5'], [/ge76|gaming-laptop/i, 'MSI'], [/robot/i, 'COB']];

  function build() {
    const sec = $('chat'); if (!sec || $('lbChat')) return;
    const card = sec.querySelector(':scope > .card'); if (!card) return;
    sec.classList.add('lbChatSec');
    sec.insertAdjacentHTML('beforeend', `<div id="lbChat">
      <div id="lbList" aria-label="Conversations"><div class="lbListHead"><b>Conversations</b></div><div id="lbConvs"></div></div>
      <div id="lbConv"><div id="lbConvTop"><button type="button" id="lbListBtn" aria-expanded="false" aria-controls="lbList">CHATS</button><div id="lbConvT"><b id="lbConvName">New conversation</b><div class="lbConvSub"><span id="lbWhoChip"></span><span id="lbMeter"></span></div></div><button type="button" id="lbSideBtn" aria-expanded="false" aria-controls="lbSide">PANEL</button></div></div>
      <aside id="lbSide" aria-label="Chat settings">
        <div class="lbBlk lbWhoBlk"><div class="lbBlkH">WHO ANSWERS</div><div id="lbWho" role="group" aria-label="Who answers"></div></div>
        <div id="lbSideHead"><span id="lbSideIc"></span><b id="lbSideName"></b><small id="lbSideGood"></small></div>
        <div id="lbTabs" role="tablist"><button type="button" role="tab" data-t="d" aria-selected="true">DETAILS</button><button type="button" role="tab" data-t="l" aria-selected="false">LIBRARY</button><button type="button" role="tab" data-t="c" aria-selected="false">COMPUTER</button></div>
        <div class="lbPane" data-p="d" id="lbPaneD"></div>
        <div class="lbPane" data-p="l" id="lbPaneL" hidden></div>
        <div class="lbPane" data-p="c" id="lbPaneC" hidden>
          <label for="lbCcPc" style="margin:0">Where it works</label>
          <select id="lbCcPc"><option value="">Off</option></select>
          <div id="lbCcState" class="small dim"></div>
          <div id="lbCcView"><img id="lbCcImg" alt="What the AI sees" hidden><div id="lbCcEmpty" class="small dim">Pick a PC or the browser to see what the AI sees there.</div></div>
          <div id="lbCcPcBox" hidden>
            <label for="lbCcGoal" style="margin:0">Ask it to do something there</label>
            <textarea id="lbCcGoal" rows="2" placeholder="e.g. In Blender, open D:\\Models\\crate.blend and export it as FBX to the work folder."></textarea>
            <div class="acts" style="margin:0"><button type="button" class="btn go" id="lbCcGo">Start</button><button type="button" class="btn" id="lbCcStop" hidden>Stop</button></div>
            <div id="lbCcAsk" hidden></div>
            <div id="lbCcTask" class="small"></div>
          </div>
          <div id="lbCcBrBox" hidden>
            <div class="acts" style="margin:0"><button type="button" class="btn" id="lbCcBrVis">Open visible</button><button type="button" class="btn" id="lbCcBrHid">Open hidden</button><button type="button" class="btn" id="lbCcBrTake">Take over</button><button type="button" class="btn" id="lbCcBrStop">Close</button></div>
            <p class="small dim" style="margin:0">Ask in the chat itself ("look up ... on the web page ..."): the AI asks before it opens the browser, and before every click or typing.</p>
          </div>
          <div class="lbLinks"><button type="button" class="btn" data-go="pchelp">All PC help settings</button><button type="button" class="btn" data-go="browser">Browser page</button><button type="button" class="btn" data-go="agents">Agents and their queue</button></div></div>
        <div class="lbBlk"><div class="lbBlkH">THIS CONVERSATION</div><div id="lbThis" class="lbLinks"><input type="search" id="lbFind" placeholder="Find in conversation (Enter = next)" aria-label="Find in conversation"><div id="lbFindN" class="small dim"></div>
          <div id="lbCost" class="small"></div><button type="button" class="btn" data-go="usage">Usage</button><button type="button" class="btn" data-go="aitools">Activity (AI tools)</button></div></div>
      </aside></div>`);
    const mv = (id, to) => { const el = $(id); if (el && to) to.appendChild(el); return el; };
    // conversation column: the log, then the composer
    mv('chatLog', $('lbConv')); mv('chatBox', $('lbConv')); mv('chatCtxMeter', $('lbMeter'));
    // details: everything that was in the settings card, in its old order
    const D = $('lbPaneD');
    ['wsChatLine'].forEach(id => mv(id, D));
    const pairs = [...card.querySelectorAll(':scope > .pair')];
    if (pairs[0]) D.appendChild(pairs[0]);                       // Model + note
    ['provRow', 'chatLocalRow', 'chatCtxRow'].forEach(id => mv(id, D));
    const toggles = card.querySelector(':scope > .acts'); if (toggles) { toggles.classList.add('lbToggles'); D.appendChild(toggles); }
    mv('webMore', D);
    if (pairs[1]) $('lbPaneL').appendChild(pairs[1]);             // Use a library
    $('lbPaneL').insertAdjacentHTML('beforeend', '<div class="lbLinks"><button type="button" class="btn" data-go="library">Open the Library page</button></div>');
    // conversations: New chat (the real button), search, the saved chats
    const C = $('lbConvs'); const nc = $('chatClear'); if (nc) { nc.textContent = '+ New'; nc.classList.remove('quiet'); nc.classList.add('sm', 'go'); nc.title = 'Start a new conversation'; sec.querySelector('.lbListHead').appendChild(nc); }
    const find = $('chatFind'); if (find) C.appendChild(find.parentNode.contains($('chatList')) ? find.parentNode : find);
    if (!C.contains($('chatList'))) mv('chatList', C);
    mv('chatToMem', $('lbThis')); const tm = $('chatToMem'); if (tm) $('lbThis').insertBefore(tm, $('lbThis').firstChild);
    const fb = $('fBar'); if (fb) $('lbConv').insertBefore(fb, $('chatBox'));      // Skill / Check answers / Make artifacts (f_artifacts.js)
    [...card.children].forEach(el => { if (!el.classList.contains('chatWrap')) D.appendChild(el); });   // anything a later add-on put in the card stays reachable
    card.style.display = 'none';
    sec.querySelector('#lbTabs').onclick = e => { const b = e.target.closest('button[data-t]'); if (!b) return;
      sec.querySelectorAll('#lbTabs button').forEach(x => x.setAttribute('aria-selected', x === b));
      sec.querySelectorAll('.lbPane').forEach(p => p.hidden = p.dataset.p !== b.dataset.t); if (b.dataset.t === 'c') ccPoll(); };
    sec.querySelector('#lbSide').addEventListener('click', e => { const b = e.target.closest('button[data-go]'); if (b) open(b.dataset.go); });
    $('lbWho').onclick = e => { const b = e.target.closest('button[data-v]'); if (!b) return; const s = $('chatModel'); s.value = b.dataset.v; s.dispatchEvent(new Event('change', {bubbles: true})); who(); };
    $('chatModel').addEventListener('change', who);
    // narrow windows (a Neuron's Chat tab, the browser pane): the side panel and the conversations list are drawers (PANEL / CHATS)
    const drawer = (cls, btn, open) => { $('lbChat').classList.toggle(cls, open); $(btn).setAttribute('aria-expanded', open); };
    const side = open => drawer('lbSideOpen', 'lbSideBtn', open), list = open => drawer('lbListOpen', 'lbListBtn', open);
    $('lbSideBtn').onclick = e => { e.stopPropagation(); list(false); side(!$('lbChat').classList.contains('lbSideOpen')); };
    $('lbListBtn').onclick = e => { e.stopPropagation(); side(false); list(!$('lbChat').classList.contains('lbListOpen')); };
    $('lbConv').addEventListener('click', e => { if (e.target.closest('#lbSideBtn, #lbListBtn')) return; side(false); list(false); });
    $('lbConvs').addEventListener('click', e => { if (e.target.closest('[data-cid]')) setTimeout(() => list(false), 0); });
    nc && nc.addEventListener('click', () => list(false));
    addEventListener('keydown', e => { if (e.key === 'Escape') { side(false); list(false); } });
    // who answers: a list in the side panel on wide windows, the row of heads on top of the chat on narrow ones
    const mq = matchMedia('(max-width: 899px)');
    const placeWho = () => { const w = $('lbWho'), to = mq.matches ? $('lbChat') : sec.querySelector('.lbWhoBlk'); if (w && to && w.parentNode !== to) to.insertBefore(w, mq.matches ? to.firstChild : null); };
    placeWho(); mq.addEventListener ? mq.addEventListener('change', placeWho) : mq.addListener(placeWho);
    new MutationObserver(title).observe($('chatList') || C, {childList: true}); title();
    sizeIt(); addEventListener('resize', sizeIt); setInterval(sizeIt, 1000);
    faces(); findWire(); ccWire(); btwWire(); cost(); setInterval(cost, 4000); setInterval(ccPoll, 3000);
    who(); setInterval(who, 3000); setInterval(title, 3000);
  }
  function title() {          // the open conversation's name over the chat, like a room's name on Board Rooms
    const el = $('lbConvName'); if (!el) return;
    const id = typeof chatId !== 'undefined' ? chatId : null, rows = (typeof chatRows !== 'undefined' && chatRows) || [];
    const r = id ? rows.find(c => c.id === id) : null;
    const t = r && r.title ? r.title : id ? 'Conversation' : 'New conversation';
    if (el.textContent !== t) { el.textContent = t; el.title = t; }
  }

  // ---------------------------------------------------------------- /btw: a side question while an answer is still coming (idea 15).
  // Not added to the chat, not saved, no tools. While the main answer runs it goes to another chat AI (a Neuron, else the
  // free online choice in Free/Hybrid mode) so it does not wait in line behind the answer.
  const isBtw = () => /^\/btw(\s|$)/i.test(($('chatIn') || {}).value || '');
  function btwChoice() {
    const s = $('chatModel'), list = (typeof PRE !== 'undefined' && PRE && PRE.chat) || [];
    const cur = list.find(x => x.id === s.value) || list[0]; if (typeof chatBusy === 'undefined' || !chatBusy) return cur;
    const have = new Set([...s.options].map(o => o.value));
    return list.find(x => x.id !== cur.id && have.has(x.id) && x.id.startsWith('node:'))
      || ((typeof S !== 'undefined' && S && S.mode && S.mode !== 'offline') ? list.find(x => x.id === 'auto' && have.has('auto') && x.id !== cur.id) : null) || cur;
  }
  async function btw() {
    const inp = $('chatIn'), q = inp.value.replace(/^\/btw\s*/i, '').trim(); if (!q) { tell('Type your side question after /btw.', true); return; }
    inp.value = '';
    const p = btwChoice(); if (!p) { tell('No chat AI to ask.', true); return; }
    const log = $('chatLog'), idle = $('chatIdle'); if (idle) idle.remove();
    const u = document.createElement('div'); u.className = 'msg user lbBtw'; u.textContent = q;
    const a = document.createElement('div'); a.className = 'msg ai lbBtw';
    a.innerHTML = `<div class="lbBtwH">BY THE WAY · not saved · ${esc(p.name ? p.name.split(/ [—-] /)[0] : p.id)}</div><div class="lbBtwB">Thinking…</div>`;
    log.append(u, a); log.scrollTop = log.scrollHeight;
    const ctx = (typeof chat !== 'undefined' && Array.isArray(chat) ? chat : []).filter(m => m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string').slice(-8);
    let raw = '';
    try {
      const r = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({user: ws().user, pin: ws().pin, status: true,
        kind: p.kind, preset: p.id, messages: ctx.concat([{role: 'user', content: q + '\n\n(A quick side question during our chat: answer briefly.)'}]),
        chat_id: null, memory: !!($('chatMem') || {}).checked, past: false, web: 'off', effort: 'light', library: '', tools: false})});
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || ('answered ' + r.status)); }
      const rd = r.body.getReader(), dec = new TextDecoder(), body = a.querySelector('.lbBtwB');
      for (;;) { const {done, value} = await rd.read(); if (done) break; raw += dec.decode(value, {stream: true});
        let t = raw.replace(/\x1e([^\x1e\x1f]*)\x1f/g, ''); const cut = t.lastIndexOf('\x1e'); if (cut >= 0) t = t.slice(0, cut);
        body.textContent = t.trim() || 'Thinking…'; log.scrollTop = log.scrollHeight; }
      if (!body.textContent.trim() || body.textContent === 'Thinking…') body.textContent = 'No answer came back.';
    } catch (e) { a.querySelector('.lbBtwB').textContent = 'Could not ask: ' + (e.message || e); }
  }
  function btwWire() {
    const go = $('chatGo'), inp = $('chatIn'); if (!go || !inp || inp.dataset.lbBtw) return; inp.dataset.lbBtw = '1';
    const oGo = go.onclick, oKey = inp.onkeydown;
    go.onclick = e => { if (isBtw()) { if (e) e.preventDefault(); btw(); return; } return oGo && oGo.call(go, e); };
    inp.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && isBtw()) { e.preventDefault(); btw(); return; } return oKey && oKey.call(inp, e); };
    inp.addEventListener('input', () => { if (typeof chatBusy !== 'undefined' && chatBusy) go.disabled = !isBtw(); });   // Send works for /btw while an answer runs
    inp.placeholder = inp.placeholder.replace(/\)\s*$/, '') + '). /btw asks a side question while an answer is still coming (not saved)';
  }

  function bot(v, size, busy) { if (!window.LBBots) return ''; const c = LBBots.forChoice(v); return LBBots.svg(c.kind, size, {color: c.color, busy: !!busy, label: ''}); }
  function faces() {          // a little agent beside each AI message (the one that was answering when it arrived)
    const log = $('chatLog'); if (!log || log.dataset.lbFace) return; log.dataset.lbFace = '1';
    const add = n => { if (n.nodeType !== 1 || !n.classList.contains('msg') || !n.classList.contains('ai') || n.querySelector(':scope > .lbFace')) return;
      const f = document.createElement('span'); f.className = 'lbFace'; f.setAttribute('aria-hidden', 'true'); f.innerHTML = bot($('chatModel').value, 30); n.insertBefore(f, n.firstChild); };
    log.querySelectorAll('.msg.ai').forEach(add);
    new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(add))).observe(log, {childList: true});
  }
  function sizeIt() {          // fill the page area below wherever the chat box starts (a first-open hint above it moves it down)
    const c = $('lbChat'), m = document.querySelector('main'); if (!c || !m || !c.offsetParent) return;
    const top = c.getBoundingClientRect().top - m.getBoundingClientRect().top + m.scrollTop;
    const emb = document.documentElement.classList.contains('lb-embed');
    document.documentElement.style.setProperty('--lbH', Math.max(emb ? 300 : 480, m.clientHeight - top - (emb ? 14 : 24)) + 'px');
  }

  function tileFor(o) {
    const v = o.value; if (TILE[v]) return [TILE[v][0], TILE[v][1]];
    if (v.startsWith('node:') && v.endsWith(':auto')) { const t = o.text; for (const n of NODE) if (n[0].test(t)) return [n[1], '#CC99CC']; return ['PC', '#CC99CC']; }
    return null;
  }
  function who() {
    const s = $('chatModel'); if (!s) return;
    const opts = [...s.options]; const sig = opts.map(o => o.value).join('|') + '#' + s.value;
    const w = $('lbWho');
    if (w.dataset.sig !== sig) {
      w.dataset.sig = sig;
      w.innerHTML = opts.map(o => { const t = tileFor(o); if (!t) return '';
        const cur = o.value === s.value || (s.value.startsWith(o.value.replace(/:auto$/, ':')) && o.value.endsWith(':auto'));
        return `<button type="button" data-v="${esc(o.value)}" class="${cur ? 'cur' : ''}" style="--tc:${t[1]}" title="${esc(o.text)}" aria-label="${esc(o.text)}" aria-pressed="${cur}">${bot(o.value, 34) || esc(t[0])}<span>${esc(t[0])}</span><em>${esc(o.text.split(' — ')[0].split(/:\s| \(/)[0])}</em></button>`; }).join('');
    }
    const o = s.options[s.selectedIndex]; const full = o ? o.text : ''; const [name, good] = full.split(' — ');
    const t = o ? (tileFor(o) || ['AI', '#FF9900']) : ['AI', '#FF9900'];
    $('lbWhoChip').innerHTML = (o && bot(o.value, 22) || `<i style="background:${t[1]}"></i>`) + esc(name || '');
    $('lbSideName').textContent = name || ''; $('lbSideGood').textContent = good ? 'Good at ' + good.replace(/^good at /, '') : '';
    const big = o && bot(o.value, 64, typeof chatBusy !== 'undefined' && chatBusy);
    if (big) { if ($('lbSideIc').dataset.k !== o.value + (typeof chatBusy !== 'undefined' && chatBusy)) { $('lbSideIc').innerHTML = big; $('lbSideIc').dataset.k = o.value + (typeof chatBusy !== 'undefined' && chatBusy); } $('lbSideIc').style.background = 'none'; }
    else { $('lbSideIc').textContent = t[0]; $('lbSideIc').style.background = t[1]; }
  }

  const onChat = () => !!document.querySelector('nav button[data-page="chat"][aria-current="page"]');

  // ---------------------------------------------------------------- find in conversation: marks whole messages, never edits their text
  function findWire() {
    const inp = $('lbFind'); let hits = [], at = -1;
    const run = () => { const q = inp.value.trim().toLowerCase(); document.querySelectorAll('#chatLog .lbHit, #chatLog .lbCur').forEach(m => m.classList.remove('lbHit', 'lbCur'));
      hits = q ? [...document.querySelectorAll('#chatLog .msg')].filter(m => m.textContent.toLowerCase().includes(q)) : []; hits.forEach(m => m.classList.add('lbHit')); at = -1;
      $('lbFindN').textContent = !q ? '' : hits.length ? hits.length + ' message' + (hits.length === 1 ? '' : 's') + ' - Enter jumps to the next' : 'Not in this conversation'; if (hits.length) step(1); };
    const step = d => { if (!hits.length) return; if (at >= 0 && hits[at]) hits[at].classList.remove('lbCur'); at = (at + d + hits.length) % hits.length;
      hits[at].classList.add('lbCur'); hits[at].scrollIntoView({block: 'center', behavior: 'smooth'}); $('lbFindN').textContent = (at + 1) + ' of ' + hits.length; };
    inp.addEventListener('input', run);
    inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); step(e.shiftKey ? -1 : 1); } if (e.key === 'Escape') { inp.value = ''; run(); } });
  }

  // ---------------------------------------------------------------- what this conversation would have cost (an estimate)
  let PRICES = null, pricesAt = 0;
  async function cost() {
    const el = $('lbCost'); if (!el || !onChat()) return;
    let msgs = []; try { msgs = (typeof chat !== 'undefined' && chat) || []; } catch (e) {}
    if (!msgs.length) { el.textContent = ''; return; }
    if (!PRICES || Date.now() - pricesAt > 600000) { try { const t = await fetch('/api/tokens').then(r => r.json()); if (t && t.prices) { PRICES = t.prices; pricesAt = Date.now(); } } catch (e) {} }
    let tin = 0, tout = 0, seen = 0;                       // every answer re-reads the conversation so far
    msgs.forEach(m => { const n = Math.ceil(String(m.content || '').length / 4); if (m.role === 'assistant') { tin += seen; tout += n; } seen += n; });
    const k = n => n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n), usd = x => x < 0.01 ? 'under $0.01' : '$' + x.toFixed(2);
    let h = `<b>This conversation:</b> about ${k(tout)} tokens written, ${k(tin)} read.`;
    if (PRICES) h += `<br>Hosted, that is <b>${usd(tin / 1e6 * PRICES.in + tout / 1e6 * PRICES.out)}</b> (${esc(PRICES.label || 'cheap rate')}) to <b>${usd(tin / 1e6 * PRICES.in2 + tout / 1e6 * PRICES.out2)}</b> (${esc(PRICES.label2 || 'premium rate')}). Local and Neuron answers cost only electricity.`;
    el.innerHTML = h + ' <span class="dim">Estimate: 4 letters per token.</span>';
  }

  // ---------------------------------------------------------------- Computer tab: PC help and the browser, from inside the chat.
  // Uses the same routes as the PC help and Browser pages (/api/g/pchelp, /api/g/browser): every safety rule lives there, none here.
  let CC = {pcs: [], tasks: [], br: {}, seq: 0, live: false, task: null, err: ''};
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const wsq = () => 'user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin);
  const tell = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  async function pcPost(b, again) { const r = await fetch('/api/g/pchelp', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && /PIN/i.test(j.error || '')) { CC.err = j.error; throw new Error('This workspace has a PIN. Enter it in the Computer tab first.'); }
    if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; }
  async function brPost(b) { const r = await fetch('/api/g/browser', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)}); const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; }
  // No pop-up prompt box: the Claude desktop browser and other embedded windows do not show one. The PIN box is drawn in the page instead.
  function pinSet(v) { try { ws().pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} CC.pinTried = true; $('lbCcState').textContent = 'Checking...'; ccPoll(); }
  const ccOn = () => onChat() && $('lbPaneC') && !$('lbPaneC').hidden;
  const act = (fn, btn) => async () => { if (btn) btn.disabled = true; try { const r = await fn(); if (r && r.message) tell(r.message); } catch (e) { tell(e.message || String(e), true); } finally { if (btn) btn.disabled = false; ccPoll(); } };

  // Access card. "Allow once" = PC help goes on for this one task and off again the moment it ends (ONCE_MIN is only the
  // fallback if this window is closed mid-task). "Allow for this session" = on for SESSION_MIN, the longest the PC help
  // rules allow (240), or until "Take access back". Other PCs cannot be switched on from here: that rule lives in 89k_pchelp.py.
  const ONCE_MIN = 60, SESSION_MIN = 240;
  function ccAskClose(v) { const box = $('lbCcAsk'), d = CC.askDone; CC.askDone = null; if (box) { box.hidden = true; box.innerHTML = ''; } if (d) d(v); }
  function ccAsk(p, goal) {
    ccAskClose(null);
    return new Promise(done => { const box = $('lbCcAsk'), here = p.hub && CC.local; CC.askDone = done;
      box.innerHTML = `<div class="lbAskT">Allow Local-Brain to use ${here ? 'this PC' : esc(p.name)}?</div><div class="small">It wants the mouse and keyboard there to do this: <b>${esc(goal.slice(0, 240))}</b></div>`
        + (here ? `<div class="lbAskB"><button type="button" class="btn" data-a="once">Allow once</button><button type="button" class="btn" data-a="session">Allow for this session</button><button type="button" class="btn" data-a="">Don't allow</button></div>
            <div class="small dim"><b>Once:</b> access ends when this task ends. <b>This session:</b> it can take more tasks without asking, for up to ${SESSION_MIN / 60} hours or until you take access back. The red bar shows while it works; Pause/Break stops it at once.</div>`
          : `<div class="small dim">PC help is off on ${esc(p.name)}, and access can only be given at that PC itself (Neuron window &gt; PC help). Without it the task stops at its first step.</div>
            <div class="lbAskB"><button type="button" class="btn" data-a="go">Start anyway</button><button type="button" class="btn" data-a="">Cancel</button></div>`);
      box.hidden = false; box.scrollIntoView({block: 'nearest'}); });
  }
  function onceEnd(msg) { CC.once = null; try { sessionStorage.removeItem('lb-cc-once'); } catch (x) {} return pcPost({action: 'hub_stop'}).then(() => tell(msg), e => tell('Could not switch PC help off: ' + (e.message || e), true)).then(ccPoll); }
  function onceWatch() {               // runs on any page, so access still ends when the task ends while you look at another tab
    if (CC.onceT) return; let miss = 0;
    CC.onceT = setInterval(async () => {
      if (!CC.once) { clearInterval(CC.onceT); CC.onceT = null; return; }
      try { const j = await fetch('/api/g/pchelp?' + wsq()).then(r => r.json()); if (j.error) return;
        const t = (j.tasks || []).find(x => x.id === CC.once);
        if (t && (t.status === 'running' || t.status === 'approved')) { miss = 0; return; }
        if (!t && ++miss < 3) return;
        onceEnd('The task ended, so access to this PC is off again.');
      } catch (e) {}
    }, 3000);
  }

  function ccWire() {
    $('lbCcPc').onchange = () => { CC.task = null; ccAskClose(null); ccDraw(); ccPoll(); };
    $('lbCcAsk').addEventListener('click', e => { const b = e.target.closest('button[data-a]'); if (b) ccAskClose(b.dataset.a || null); });
    try { const o = sessionStorage.getItem('lb-cc-once'); if (o) { CC.once = o; onceWatch(); } } catch (x) {}
    $('lbCcGo').onclick = act(async () => {
      const pc = $('lbCcPc').value, goal = $('lbCcGoal').value.trim(); if (!goal) { tell('Say what it should do first.', true); return; }
      const p = CC.pcs.find(x => (x.hub ? 'hub' : x.name) === pc);
      if (CC.once) { tell('"Allow once" covers one task. Wait for it to finish, or stop it, then ask again.', true); return; }
      let how = '';
      if (p && !['watch', 'away'].includes(p.help) && !CC.grant) {   // PC help is off there and this account has no approval from the Dell: ask in the page
        how = await ccAsk(p, goal); if (!how) return;
        if (how === 'once' || how === 'session') await pcPost({action: 'hub_start', mode: 'watch', minutes: how === 'once' ? ONCE_MIN : SESSION_MIN});
      }
      let r;
      try { r = await pcPost({action: 'ask', pc, goal}); }
      catch (e) { if (how === 'once') await pcPost({action: 'hub_stop'}).catch(() => {}); throw e; }
      $('lbCcGoal').value = ''; CC.task = r.id;
      if (how === 'once') { CC.once = r.id; try { sessionStorage.setItem('lb-cc-once', r.id); } catch (x) {} onceWatch(); }
      return r; }, $('lbCcGo'));
    $('lbCcStop').onclick = act(() => pcPost({action: 'stop_task', id: CC.task}), $('lbCcStop'));
    $('lbCcBrVis').onclick = act(() => brPost({action: 'start', mode: 'visible'}), $('lbCcBrVis'));
    $('lbCcBrHid').onclick = act(() => brPost({action: 'start', mode: 'hidden'}), $('lbCcBrHid'));
    $('lbCcBrStop').onclick = act(() => brPost({action: 'stop'}), $('lbCcBrStop'));
    $('lbCcBrTake').onclick = act(() => brPost({action: 'take', on: !CC.br.owner_has}), $('lbCcBrTake'));
    $('lbCcState').addEventListener('click', e => { if (e.target.id === 'lbCcPinOk') { e.preventDefault(); const i = $('lbCcPinIn'); if (i && i.value) pinSet(i.value); } });
    $('lbCcState').addEventListener('click', e => { if (e.target.id === 'lbCcRevoke') { e.preventDefault(); if (CC.once) onceEnd('Access taken back. PC help is off on this PC.'); else act(() => pcPost({action: 'hub_stop'}))(); } });
    $('lbCcState').addEventListener('keydown', e => { if (e.target.id === 'lbCcPinIn' && e.key === 'Enter' && e.target.value) { e.preventDefault(); pinSet(e.target.value); } });
  }
  async function ccPoll() {
    if (!ccOn()) { CC.live = false; return; }
    try { const r = await fetch('/api/g/pchelp?' + wsq()); const j = await r.json(); if (j.error) CC.err = j.error; else { CC.err = ''; CC.pcs = j.pcs || []; CC.tasks = j.tasks || []; CC.local = j.local; CC.grant = j.grant || null; } } catch (e) { CC.err = 'PC help did not answer.'; }
    try { CC.br = await fetch('/api/g/browser').then(r => r.json()); } catch (e) {}
    ccDraw();
    if ($('lbCcPc').value === 'browser' && CC.br.running && !CC.live) { CC.live = true; ccFrames(); }
  }
  async function ccFrames() {          // the browser's live picture, only while this tab shows it
    while (CC.live && ccOn() && $('lbCcPc').value === 'browser') {
      try { const r = await fetch('/api/g/browser/frame?since=' + CC.seq);
        if (r.status === 200) { const s2 = +r.headers.get('X-Seq') || CC.seq + 1, u = URL.createObjectURL(await r.blob()), img = $('lbCcImg'), old = img.src; img.src = u; img.hidden = false; $('lbCcEmpty').hidden = true; if (old.startsWith('blob:')) setTimeout(() => URL.revokeObjectURL(old), 1000); CC.seq = s2; }
        else await new Promise(ok => setTimeout(ok, 1500));
      } catch (e) { await new Promise(ok => setTimeout(ok, 2000)); }
    }
    CC.live = false;
  }
  const MODE = {off: 'off', watch: 'on while someone watches', away: 'approved tasks only', unavailable: 'not available', 'n/a': 'needs Neuron 2.9'};
  function ccDraw() {
    const sel = $('lbCcPc'), keep = sel.value;
    if (document.activeElement !== sel) { sel.innerHTML = '<option value="">Off</option>' + CC.pcs.filter(p => p.online !== false).map(p => `<option value="${esc(p.hub ? 'hub' : p.name)}">${esc(p.name)}${p.hub ? ' (this PC)' : ''} - PC help ${esc(MODE[p.help] || p.help)}</option>`).join('') + (document.documentElement.classList.contains('lb-node') ? '' : '<option value="browser">Browser on this PC</option>');
      if ([...sel.options].some(o => o.value === keep)) sel.value = keep; }
    const v = sel.value, img = $('lbCcImg'), empty = $('lbCcEmpty');
    $('lbCcPcBox').hidden = !v || v === 'browser'; $('lbCcBrBox').hidden = v !== 'browser';
    if (CC.err && v !== 'browser') { if (/PIN/i.test(CC.err)) { if (!$('lbCcPinIn')) $('lbCcState').innerHTML = (CC.pinTried ? '<b>That PIN did not work.</b> ' : 'This workspace has a PIN. ') + 'Type it here to use PC help: <input type="password" id="lbCcPinIn" placeholder="PIN" autocomplete="off"> <button id="lbCcPinOk">Unlock</button>'; } else $('lbCcState').innerHTML = esc(CC.err); }
    if (!v) { if (!CC.err) $('lbCcState').textContent = 'The AI is not using any computer from this chat.'; img.hidden = true; empty.hidden = false; empty.textContent = 'Pick a PC or the browser to see what the AI sees there.'; return; }
    if (v === 'browser') { const b = CC.br || {};
      $('lbCcState').textContent = b.lock ? 'Local only is on, so the browser stays closed.' : b.running ? (b.mode === 'visible' ? 'Open (visible Edge window)' : 'Open (hidden)') + (b.busy ? ' - the AI is working' : '') + (b.title ? ': ' + b.title : '') : 'The browser is closed.';
      $('lbCcBrTake').textContent = b.owner_has ? 'Hand back to the AI' : 'Take over'; $('lbCcBrTake').disabled = !b.running; $('lbCcBrStop').disabled = !b.running;
      if (!b.running) { img.hidden = true; empty.hidden = false; empty.textContent = 'Nothing to show until the browser is open.'; }
      else if (img.hidden) { empty.hidden = false; empty.textContent = 'The browser is open on a blank page. A picture shows once it loads a page.'; }
      return; }
    const p = CC.pcs.find(x => (x.hub ? 'hub' : x.name) === v);
    if (!CC.err) { const st = $('lbCcState'), here = p && p.hub && CC.local, left = p && p.secs_left != null ? ' (' + Math.ceil(p.secs_left / 60) + ' min left)' : '';
      if (!p) st.textContent = '';
      else if (p.help === 'watch') st.innerHTML = (CC.once ? 'Access is allowed for this one task. It ends when the task does.' : 'PC help is on there' + left + '.') + (here ? ' <a href="#" id="lbCcRevoke">Take access back</a>' : '');
      else if (p.help === 'away') st.textContent = 'Only approved tasks run there right now.';
      else if (CC.grant) st.textContent = 'Your account is approved for PC help on any PC (' + CC.grant.length + ', until ' + CC.grant.until + '). Tasks start without asking; risky steps are still refused.';
      else st.textContent = here ? 'PC help is off on this PC. It asks for access when you give it a task.' : 'PC help is off there. It has to be switched on at that PC, or your account approved on the Dell.'; }
    const mine = CC.tasks.filter(t => !t.pc || !p || t.pc === p.name || (p.hub && /hub|this pc/i.test(t.pc)));
    const t = (CC.task && CC.tasks.find(x => x.id === CC.task)) || mine.find(x => x.status === 'running') || mine[0];
    const live = t && (t.status === 'running' || t.status === 'approved'); $('lbCcStop').hidden = !live; if (live) CC.task = t.id;
    if (!t) { $('lbCcTask').textContent = ''; img.hidden = true; empty.hidden = false; empty.textContent = 'No PC help task here yet. The picture of each step shows here.'; return; }
    const steps = t.steps || [], last = [...steps].reverse().find(s => s.pic), ls = steps[steps.length - 1];
    $('lbCcTask').innerHTML = `<b>${esc(t.status)}</b> - ${t.steps_n != null ? t.steps_n : steps.length} step(s)<br>${esc(t.goal || '')}` + (ls ? `<div class="dim" style="margin-top:4px">${esc(ls.thought || '')}${ls.tool ? ' <code>' + esc(ls.tool) + '</code>' : ''}</div>` : '') + (t.result ? `<div style="white-space:pre-wrap;margin-top:4px">${esc(t.result)}</div>` : '');
    if (last) { const u = last.pic + '&' + wsq(); if (img.dataset.u !== u) { img.src = u; img.dataset.u = u; } img.hidden = false; empty.hidden = true; }
    else { img.hidden = true; empty.hidden = false; empty.textContent = 'No picture yet for this task.'; }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(build, 300)); else setTimeout(build, 300);
})();
