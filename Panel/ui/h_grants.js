/* PC help account approvals (parts\90c_pchelp_grants.py): a card on the Dell's PC help page. Approve an account once for
   1 week, 1 month, 6 months or 1 year; its PC help tasks then run on any PC without anyone switching PC help on there. */
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const tell = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const LEN = [['1w', '1 week'], ['1m', '1 month'], ['6m', '6 months'], ['1y', '1 year']];
  let sig = '';

  async function post(b) {
    const r = await fetch('/api/g/pchelp', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j;
  }
  function card() {
    const sec = $('pchelp'); if (!sec) return null;
    let c = $('pcGrants'); if (c) return c;
    c = document.createElement('div'); c.className = 'card'; c.id = 'pcGrants'; c.hidden = true;
    c.innerHTML = `<h3 style="margin-top:0">Accounts approved for PC help</h3>
      <p class="note" style="margin:0 0 8px">Approve an account once, here on the Dell: its PC help tasks then run on <b>any PC</b>, asked from any PC, without anyone switching PC help on there, until the time runs out.
        Each PC still shows the red bar, stops on Pause/Break (and refuses approvals for an hour after it), pauses when someone moves the mouse, never does risky steps (nothing that sends, deletes, installs, buys or closes), and can refuse approvals in its own PC help tab.</p>
      <div class="acts" style="margin:0 0 8px;align-items:center"><select id="pcgAcc" style="width:auto;min-width:160px" aria-label="Account"></select>
        ${LEN.map(([k, l]) => `<button type="button" class="btn" data-len="${k}">${l}</button>`).join('')}</div>
      <div id="pcgList" class="small"></div>`;
    const anchor = sec.querySelector(':scope > .note') || sec.querySelector(':scope > h2');
    if (anchor) anchor.after(c); else sec.prepend(c);
    c.addEventListener('click', async e => {
      const b = e.target.closest('button[data-len],button[data-revoke]'); if (!b) return;
      b.disabled = true;
      try {
        const r = b.dataset.len ? await post({action: 'grant_set', account: $('pcgAcc').value, length: b.dataset.len})
                                : (confirm('Take back the PC help approval?') ? await post({action: 'grant_revoke', account: b.dataset.revoke}) : null);
        if (r && r.message) tell(r.message); sig = ''; poll();
      } catch (x) { tell(x.message || String(x), true); } finally { b.disabled = false; }
    });
    return c;
  }
  async function poll() {
    const sec = $('pchelp'); if (!sec || !sec.classList.contains('show')) return;
    const c = card(); if (!c) return;
    let j; try { j = await fetch('/api/g/pchelp?user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin)).then(r => r.json()); } catch (e) { return; }
    if (!j || !Array.isArray(j.grants)) { c.hidden = true; return; }          // only the Dell itself, in the owner's workspace
    c.hidden = false;
    const s = JSON.stringify([j.grants, j.accounts]); if (s === sig) return; sig = s;
    const sel = $('pcgAcc'), keep = sel.value;
    sel.innerHTML = (j.accounts || []).map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('');
    if ([...sel.options].some(o => o.value === keep)) sel.value = keep;
    const rows = (j.grants || []);
    $('pcgList').innerHTML = rows.length ? `<table style="width:100%;border-collapse:collapse"><tr class="dim"><th align="left">Account</th><th align="left">For</th><th align="left">Until</th><th align="left">Made</th><th></th></tr>` +
      rows.map(g => `<tr><td><b>${esc(g.name)}</b></td><td>${esc(g.length)}</td><td>${g.valid ? esc(g.until) + ` <span class="dim">(${g.days_left} days left)</span>` : '<span class="err">ran out</span>'}</td><td class="dim">${esc(g.made)}</td>
        <td align="right"><button type="button" class="btn sm quiet" data-revoke="${esc(g.account)}">Take back</button></td></tr>`).join('') + '</table>'
      : '<span class="dim">No account is approved. Without an approval, PC help works only after someone switches it on at the PC.</span>';
  }
  setInterval(poll, 4000);
  document.addEventListener('click', e => { if (e.target.closest('nav button[data-page="pchelp"]')) setTimeout(poll, 300); });
})();
