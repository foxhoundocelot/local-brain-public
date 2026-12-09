// f_walk.js - guided setup (block F11-W). One reusable "Your turn" window (walkPopup), the "Set up phone access" walk-through
// (opened from the Phone app card on the Neurons page) and the "Things to finish" card (First run page).
// Server side: parts\89w_walk.py (/api/f/walk, /api/f/finish).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const api = async (path, body) => { const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    let j = {}; try { j = await r.json(); } catch (e) { throw new Error('no answer (' + r.status + ')'); }
    if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };

  const css = document.createElement('style');
  css.textContent = `.lbw-shade{position:fixed;inset:0;background:rgba(5,9,14,.72);z-index:9000;display:flex;align-items:flex-start;justify-content:center;overflow:auto;padding:5vh 12px}
  .lbw-box{background:var(--panel,#1c2733);border:1px solid var(--line,#33465a);border-radius:12px;max-width:620px;width:100%;padding:18px 20px;box-shadow:0 10px 40px #0008}
  .lbw-box h2{margin:0 0 4px;font-size:20px} .lbw-box .lbw-sub{color:var(--dim,#9db0c2);font-size:13px;margin-bottom:12px}
  .lbw-box ol{margin:8px 0 12px 0;padding-left:22px} .lbw-box ol li{margin:7px 0;line-height:1.45}
  .lbw-why{margin:10px 0;padding:9px 11px;border-radius:8px;background:#3a1f22;color:#ffb4ac;font-size:14px}
  .lbw-ok{margin:10px 0;padding:9px 11px;border-radius:8px;background:#1d3a2a;color:#9be7b8;font-size:14px}
  .lbw-acts{display:flex;gap:8px;align-items:center;margin-top:12px;flex-wrap:wrap} .lbw-ready{font-size:17px;padding:11px 26px!important;flex:1}
  .lbw-extra{margin:8px 0} .lbw-extra pre{background:#0f161e;border:1px solid var(--line,#33465a);border-radius:8px;padding:10px;font-size:12px;max-height:180px;overflow:auto;white-space:pre}
  .lbw-qr{display:flex;gap:16px;align-items:center;flex-wrap:wrap} .lbw-qr svg{width:210px;height:210px;border-radius:8px}
  .lbw-code{font-size:28px;letter-spacing:4px;font-weight:700}
  .lbw-steps .lbw-step{display:flex;gap:10px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--line,#33465a)} .lbw-steps .lbw-step:first-child{border-top:0}
  .lbw-mark{flex:0 0 26px;height:26px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;background:#2b3a4a;color:var(--dim,#9db0c2)}
  .lbw-step.done .lbw-mark{background:#2f7a4f;color:#fff} .lbw-step.next .lbw-mark{background:var(--heat,#f2b441);color:#10161d} .lbw-step.skipped .lbw-mark{background:#3b3b3b}
  .lbw-step .lbw-t{font-weight:600} .lbw-step.done .lbw-t{color:#9be7b8} .lbw-step.skipped .lbw-t,.lbw-step.blocked .lbw-t{color:var(--dim,#9db0c2);text-decoration:line-through}
  .lbw-step .lbw-s{font-size:13px;color:var(--dim,#9db0c2);margin:2px 0 6px} .lbw-tag{font-size:11px;border:1px solid var(--line,#33465a);border-radius:10px;padding:1px 7px;margin-left:6px;color:var(--dim,#9db0c2);font-weight:400}
  .lbw-progress{font-size:13px;color:var(--load,#56c4c9)}`;
  document.head.appendChild(css);

  // ---------------------------------------------------------------- the reusable "Your turn" window
  // walkPopup({title, sub, steps: [html], extra: html, check: async () => ({ok, why}), manualNote, onDone, readyText})
  function walkPopup(o) {
    const shade = document.createElement('div'); shade.className = 'lbw-shade';
    shade.innerHTML = `<div class="lbw-box" role="dialog" aria-modal="true"><h2>Your turn: ${esc(o.title)}</h2>${o.sub ? `<div class="lbw-sub">${o.sub}</div>` : ''}
      <ol>${(o.steps || []).map(s => `<li>${s}</li>`).join('')}</ol><div class="lbw-extra">${o.extra || ''}</div>
      ${o.manualNote ? `<div class="lbw-sub">${o.manualNote}</div>` : ''}<div class="lbw-msg"></div>
      <div class="lbw-acts"><button class="btn go lbw-ready">${esc(o.readyText || 'Ready')}</button><button class="btn lbw-later">Not now</button></div></div>`;
    document.body.appendChild(shade);
    const box = shade.querySelector('.lbw-box'), msg = shade.querySelector('.lbw-msg'), ready = shade.querySelector('.lbw-ready');
    const close = () => { shade.remove(); document.removeEventListener('keydown', esc_); };
    const esc_ = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', esc_);
    shade.querySelector('.lbw-later').onclick = () => { close(); if (o.onLater) o.onLater(); };
    shade.onclick = e => { if (e.target === shade) close(); };
    ready.onclick = async () => {
      ready.disabled = true; ready.textContent = 'Checking...'; msg.innerHTML = '';
      let r; try { r = await o.check(); } catch (e) { r = {ok: false, why: e.message}; }
      ready.disabled = false; ready.textContent = o.readyText || 'Ready';
      if (r && r.ok) { msg.innerHTML = '<div class="lbw-ok">Done.</div>'; setTimeout(() => { close(); if (o.onDone) o.onDone(); }, 600); }
      else msg.innerHTML = `<div class="lbw-why">${esc((r && r.why) || 'Not done yet.')}</div>`;
    };
    if (o.wire) o.wire(box);
    return {close, box};
  }

  // ---------------------------------------------------------------- "Set up phone access"
  let W = null, poll = 0;
  async function openWalk() {
    let shade = $e('lbwWalk');
    if (!shade) {
      shade = document.createElement('div'); shade.className = 'lbw-shade'; shade.id = 'lbwWalk';
      shade.innerHTML = `<div class="lbw-box"><h2>Set up phone access</h2><div class="lbw-sub">Follow the steps in order. Local-Brain does the ones it can by itself;
        for yours, a window shows what to do. You can close this and come back: it remembers where you were.</div><div class="lbw-steps" id="lbwSteps">Loading...</div>
        <div class="lbw-acts"><button class="btn" id="lbwClose">Close</button></div></div>`;
      document.body.appendChild(shade);
      $e('lbwClose').onclick = () => { shade.remove(); clearInterval(poll); };
      shade.onclick = e => { if (e.target === shade) { shade.remove(); clearInterval(poll); } };
    }
    await drawWalk(true); clearInterval(poll); poll = setInterval(() => { if ($e('lbwWalk')) drawWalk(false); else clearInterval(poll); }, 3000);
  }
  async function drawWalk(first) {
    try { W = await api('/api/f/walk'); } catch (e) { if ($e('lbwSteps')) $e('lbwSteps').textContent = e.message; return; }
    const el = $e('lbwSteps'); if (!el) return;
    if (el.contains(document.activeElement) && !first) return;
    el.innerHTML = W.steps.map((s, i) => {
      const cls = s.state === 'done' ? 'done' : s.state === 'skipped' ? 'skipped' : s.state === 'blocked' ? 'blocked' : s.id === W.next ? 'next' : '';
      const mark = s.state === 'done' ? '&#10003;' : s.state === 'skipped' || s.state === 'blocked' ? '&ndash;' : i + 1;
      const job = s.job && s.job.state === 'waiting' ? `<div class="lbw-progress">Waiting for Windows (${s.job.secs} s)...</div>` : s.job && s.job.state === 'failed' ? `<div class="lbw-why">${esc(s.job.text)}</div>` : '';
      const acts = s.id === 'phone' && s.state !== 'blocked' && s.state !== 'skipped' ? `<button class="btn sm ${s.state !== 'done' && s.id === W.next ? 'go' : ''}" data-go="phone">${s.state === 'done' ? 'Add another phone' : esc(s.button)}</button> <button class="btn sm" data-panel="1" title="A wall screen or tablet that only shows status: no screen lock needed, cannot change anything, the hub can reload it and switch its screen">Add a status panel (view only)</button>`
        : s.state === 'done' ? ''
        : s.state === 'skipped' ? `<button class="btn sm" data-unskip="${s.id}">Do it after all</button>`
        : s.state === 'blocked' ? `<span class="lbw-s">Needs an earlier step.</span>`
        : `<button class="btn sm ${s.id === W.next ? 'go' : ''}" data-go="${s.id}">${esc(s.button)}</button>${s.optional ? ` <button class="btn sm" data-skip="${s.id}">Skip</button>` : ''}`;
      const extra = s.id === 'phone' && s.phones && s.phones.length ? `<div class="lbw-s">Paired: ${s.phones.map(esc).join(', ')}</div>` : '';
      return `<div class="lbw-step ${cls}"><div class="lbw-mark">${mark}</div><div style="flex:1"><div class="lbw-t">${esc(s.title)}${s.who === 'you' ? '<span class="lbw-tag">your turn</span>' : ''}${s.optional ? '<span class="lbw-tag">optional</span>' : ''}</div>
        <div class="lbw-s">${esc(s.say)}${s.skip_cost && s.state !== 'done' ? ' <i>' + esc(s.skip_cost) + '</i>' : ''}</div>${extra}${job}<div>${acts}</div></div></div>`;
    }).join('') + (W.all_done ? '<div class="lbw-ok">All set. Your phones can reach this hub.</div>' : '') + (W.demo ? '<div class="lbw-sub">Demo mode: the steps pretend to work.</div>' : '');
    el.querySelectorAll('[data-go]').forEach(b => b.onclick = () => runStep(b.dataset.go));
    el.querySelectorAll('[data-panel]').forEach(b => b.onclick = () => runStep('phone', true));
    el.querySelectorAll('[data-skip]').forEach(b => b.onclick = async () => { await api('/api/f/walk', {step: b.dataset.skip, action: 'skip'}); drawWalk(true); });
    el.querySelectorAll('[data-unskip]').forEach(b => b.onclick = async () => { await api('/api/f/walk', {step: b.dataset.unskip, action: 'unskip'}); drawWalk(true); });
  }
  const ready = sid => async () => { const r = await api('/api/f/walk', {step: sid, action: 'ready'}); drawWalk(true); return r; };
  async function runStep(sid, panel) {
    const s = W.steps.find(x => x.id === sid); if (!s) return;
    if (s.who === 'me') { try { await api('/api/f/walk', {step: sid}); } catch (e) { alert(e.message); } drawWalk(true); return; }
    if (sid === 'acl') {
      walkPopup({title: s.title, steps: s.your_turn, check: ready(sid), onDone: () => drawWalk(true),
        extra: `<pre id="lbwAcl">${esc(s.snippet)}</pre><div class="lbw-acts" style="margin-top:6px"><button class="btn sm" id="lbwCopy">Copy</button><a class="btn sm" href="${esc(s.admin_url)}" target="_blank" rel="noopener">Open the access page</a></div>`,
        manualNote: 'Local-Brain cannot see your Tailscale account, so Ready just ticks this step.',
        wire: box => { box.querySelector('#lbwCopy').onclick = async e => { try { await navigator.clipboard.writeText(s.snippet); e.target.textContent = 'Copied'; } catch (x) { const r = document.createRange(); r.selectNode(box.querySelector('#lbwAcl')); getSelection().removeAllRanges(); getSelection().addRange(r); e.target.textContent = 'Selected: press Ctrl+C'; } }; }});
      return;
    }
    let started = {};
    if (sid !== 'away_test' || s.state !== 'done') { try { started = await api('/api/f/walk', panel ? {step: sid, panel: true} : {step: sid}); } catch (e) { alert(e.message); return; } }
    if (sid === 'phone') {
      const pSteps = ['Install <b>Local-Brain.apk</b> (or the lite one) on the panel.', 'Scan the QR code below with its camera and open the link, or open the app, choose <b>It is a status panel</b> and type the code.',
        'No screen lock is needed. The panel can only look (Cluster, Queue, Assets); the hub can reload it, switch its screen and send app updates (Neurons > Phone app).', 'Press <b>Ready</b> when the app says it is paired.'];
      walkPopup({title: panel ? 'Add a status panel (view only)' : s.title, steps: panel ? pSteps : s.your_turn, check: ready(sid), onDone: () => drawWalk(true), readyText: 'Ready',
        extra: `<div class="lbw-qr">${started.qr || ''}<div><div class="lbw-sub">Or type this code in the app:</div><div class="lbw-code">${esc(started.code)}</div>
          <div class="lbw-sub">Good for ${started.minutes} minutes, one phone. Hub code to compare: <b>${esc(W.hub_code)}</b></div></div></div>`});
      return;
    }
    if (sid === 'ts_signin') {
      const p = walkPopup({title: s.title, steps: s.your_turn, check: ready(sid), onDone: () => drawWalk(true),
        extra: `<div id="lbwAuth" class="lbw-progress">Asking Tailscale for the sign-in page...</div>`});
      const t0 = Date.now(); const tick = async () => { if (!document.body.contains(p.box)) return; let w; try { w = await api('/api/f/walk'); } catch (e) { return; }
        const st = w.steps.find(x => x.id === 'ts_signin'), el = p.box.querySelector('#lbwAuth');
        if (st.ok) { el.innerHTML = '<span style="color:#9be7b8">Signed in. Press Ready.</span>'; return; }
        if (st.auth_url) el.innerHTML = `<a class="btn go" href="${esc(st.auth_url)}" target="_blank" rel="noopener">Open the sign-in page</a>`;
        else if (Date.now() - t0 > 30000) el.innerHTML = '<span class="lbw-why">Tailscale has not offered a sign-in page yet. Close this, press Start sign-in again, or open the Tailscale icon by the clock and choose Log in.</span>';
        setTimeout(tick, 2500); };
      tick(); return;
    }
    walkPopup({title: s.title, sub: started.message ? esc(started.message) : '', steps: s.your_turn, check: ready(sid), onDone: () => drawWalk(true)});
  }

  // ---------------------------------------------------------------- "Things to finish" (First run page)
  async function finishCard() {
    const sec = $e('firstrun'); if (!sec) return;
    let d; try { d = await api('/api/f/finish'); } catch (e) { return; }
    let c = $e('lbwFinish');
    if (!d.items.length) { if (c) c.remove(); return; }
    if (!c) { c = document.createElement('div'); c.className = 'card'; c.id = 'lbwFinish'; sec.insertBefore(c, sec.firstElementChild ? sec.firstElementChild.nextSibling : null); }
    if (c.contains(document.activeElement)) return;
    c.innerHTML = `<h3 style="margin-top:0">Things to finish <span class="dim small">(${d.done} of ${d.total} done)</span></h3>
      <div class="note small">One-off jobs before sharing Local-Brain. Each opens a window with the steps; ticked ones disappear.</div>
      ${d.items.map(i => `<div class="acts" style="gap:8px;margin-top:6px"><span style="flex:1">${esc(i.title)}</span><button class="btn sm go" data-fin="${esc(i.id)}">Show me</button></div>`).join('')}`;
    c.querySelectorAll('[data-fin]').forEach(b => b.onclick = () => {
      const it = d.items.find(x => x.id === b.dataset.fin);
      walkPopup({title: it.title, steps: it.steps, onDone: finishCard,
        extra: it.input ? `<input type="text" id="lbwIn" placeholder="${esc(it.placeholder || '')}" style="width:100%">` : '',
        manualNote: it.check ? '' : 'Local-Brain cannot see this one, so Ready just ticks it.',
        check: () => api('/api/f/finish', {id: it.id, value: it.input ? ($e('lbwIn') || {}).value : ''})});
    });
  }

  window.LBWalk = {popup: walkPopup, open: openWalk, finishCard};
  const hook = () => { const cur = document.querySelector('nav button[aria-current=page]'); if (cur && cur.dataset.page === 'firstrun') finishCard(); };
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="firstrun"]')) setTimeout(finishCard, 200); });
  setInterval(hook, 10000); setTimeout(hook, 1500);
})();
