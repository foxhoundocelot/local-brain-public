// lb_extras.js - the page side of lb_extras.py (kept out of panel.html so two chats can work on the panel at once).
// Adds: a "Test harness" card on the Models page, a "Shop bench" card on the Neurons page.
(function () {
  const $x = id => document.getElementById(id);
  const escx = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const xapi = async (path, body) => { const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || r.status); return j; };
  const CATS = {code: 'Code (runs)', format: 'Format', tools: 'Tools', reasoning: 'Reasoning', memory: 'Long read'};

  // ---------------------------------------------------------------- test harness card (Models page)
  function addHarnessCard() {
    const sec = $x('models'); if (!sec || $x('hxCard')) return;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'hxCard';
    c.innerHTML = `<div class="acts" style="margin:0 0 6px;justify-content:space-between"><h3 style="margin:0">Test harness</h3>
      <span><label class="small" style="display:inline-flex;gap:6px;align-items:center;margin:0 10px 0 0"><input type="checkbox" id="hxNight"> test untested models at night</label>
      <button class="btn sm" id="hxUntested">Test every untested model</button></span></div>
      <p class="note" style="margin:0 0 6px">The same 10 checks for every chat model on every PC: <b>code that has to actually run</b> (2), strict formats (3), picking the right tool, reasoning (3) and finding one line in a long document, plus a speed run. A model a PC has to load first takes longer. <span id="hxNow"></span></p>
      <div style="max-height:380px;overflow:auto"><table class="small" id="hxTable" style="width:100%;border-collapse:collapse"></table></div>
      <div class="acts" style="margin:8px 0 0;gap:6px;flex-wrap:wrap"><select id="hxPick" style="max-width:520px"></select><button class="btn sm go" id="hxGo">Test this one</button></div>`;
    const before = $x('mwCard') || sec.querySelector('.card');
    sec.insertBefore(c, before);
    $x('hxGo').onclick = async () => { try { const r = await xapi('/api/x/harness', {action: 'test', key: $x('hxPick').value}); $x('hxNow').textContent = r.message; } catch (e) { $x('hxNow').textContent = e.message; } loadHx(); };
    $x('hxUntested').onclick = async () => { try { const r = await xapi('/api/x/harness', {action: 'untested'}); $x('hxNow').textContent = r.message; } catch (e) { $x('hxNow').textContent = e.message; } loadHx(); };
    $x('hxNight').onchange = () => xapi('/api/x/harness', {action: 'night', on: $x('hxNight').checked}).catch(() => {});
  }
  let hxOpen = '';
  async function loadHx() {
    if (!$x('hxCard')) return;
    let d; try { d = await xapi('/api/x/harness'); } catch (e) { return; }
    if (document.activeElement !== $x('hxNight')) $x('hxNight').checked = d.night;
    const busy = d.running ? 'Testing now: <b>' + escx(d.running) + '</b>' + (d.queue.length ? ' · ' + d.queue.length + ' waiting' : '') : d.queue.length ? d.queue.length + ' waiting' : '';
    if (busy || !$x('hxNow').dataset.msg) $x('hxNow').innerHTML = busy;
    const opts = d.targets.map(k => `<option value="${escx(k)}">${escx(k.replace('|', ' · '))}</option>`).join('');
    if ($x('hxPick').dataset.k !== opts) { const v = $x('hxPick').value; $x('hxPick').innerHTML = opts || '<option value="">No chat model is reachable right now</option>'; $x('hxPick').dataset.k = opts; if (v) $x('hxPick').value = v; }
    const cats = Object.keys(CATS);
    const head = '<tr style="text-align:left"><th>Model</th><th>PC</th><th>Score</th>' + cats.map(k => `<th>${CATS[k]}</th>`).join('') + '<th>tok/s</th><th>Tested</th><th></th></tr>';
    const rows = d.results.map(r => { const key = r.pc + '|' + r.model, open = hxOpen === key;
      const cell = k => { const v = (r.cats || {})[k]; if (!v) return '<td class="dim">-</td>'; const col = v[0] === v[1] ? '#5fcf8c' : v[0] === 0 ? 'var(--bad)' : 'var(--heat,#ffcc66)'; return `<td style="color:${col}">${v[0]}/${v[1]}</td>`; };
      const detail = open ? `<tr><td colspan="${cats.length + 6}"><div style="border-left:2px solid var(--line);padding:4px 10px;margin:4px 0">${r.results.map(t => `<div style="margin:3px 0"><b style="color:${t.ok ? '#5fcf8c' : 'var(--bad)'}">${t.ok ? 'pass' : 'fail'}</b> ${escx(t.name)} <span class="dim">${t.secs}s ${escx(t.why || '')}</span><div class="dim" style="white-space:pre-wrap;max-height:90px;overflow:auto;font-size:11px">${escx(t.answer)}</div></div>`).join('')}</div></td></tr>` : '';
      return `<tr style="border-top:1px solid var(--line)"><td style="word-break:break-all">${escx(r.model.split('/').pop())}</td><td>${escx(r.pc)}</td><td><b>${r.passed}/${r.total}</b>${r.note ? ` <span class="dim" title="${escx(r.note)}">(too slow)</span>` : ''}</td>${cats.map(cell).join('')}<td>${r.tps ?? '--'}</td><td class="dim">${escx(r.at)}</td>
        <td><button class="btn sm" data-hxo="${escx(key)}">${open ? 'Hide' : 'Answers'}</button> <button class="btn sm" data-hxt="${escx(key)}">Again</button></td></tr>${detail}`; }).join('');
    $x('hxTable').innerHTML = d.results.length ? head + rows : '<tr><td class="dim">No model tested yet.</td></tr>';
    $x('hxTable').querySelectorAll('button[data-hxo]').forEach(b => b.onclick = () => { hxOpen = hxOpen === b.dataset.hxo ? '' : b.dataset.hxo; loadHx(); });
    $x('hxTable').querySelectorAll('button[data-hxt]').forEach(b => b.onclick = async () => { try { const r = await xapi('/api/x/harness', {action: 'test', key: b.dataset.hxt}); $x('hxNow').textContent = r.message; } catch (e) { $x('hxNow').textContent = e.message; } loadHx(); });
  }

  // ---------------------------------------------------------------- shop bench card (Neurons page)
  function addShopCard() {
    const sec = $x('neurons'); if (!sec || $x('shopCard')) return;
    const c = document.createElement('div'); c.className = 'card'; c.id = 'shopCard';
    c.innerHTML = `<div class="acts" style="margin:0 0 6px;justify-content:space-between"><h3 style="margin:0">Shop bench (shop laptop)</h3><button class="btn sm" id="shopScan">What is plugged in?</button></div>
      <p class="note" style="margin:0">Read-only for now: list the COM ports, programmers and flashing tools on the shop laptop, and (through the <b>Shop</b> agent) back up an ESP chip's whole flash before a repair. Nothing writes to a chip from here.</p>
      <pre id="shopOut" class="small" style="white-space:pre-wrap;max-height:260px;overflow:auto;display:none;margin-top:8px"></pre>`;
    const before = $x('xfCard'); if (before) sec.insertBefore(c, before); else sec.appendChild(c);
    $x('shopScan').onclick = async () => { const o = $x('shopOut'); o.style.display = ''; o.textContent = 'Asking the shop laptop…';
      try { const r = await xapi('/api/x/shop', {action: 'devices'}); o.textContent = r.report || '(no answer)'; } catch (e) { o.textContent = 'Could not ask it: ' + e.message; } };
  }

  function tick() { try { addHarnessCard(); addShopCard(); const sec = $x('models'); if (sec && sec.classList.contains('show')) loadHx(); } catch (e) { console.error('lb_extras', e); } }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => { tick(); loadHx(); }); else { tick(); loadHx(); }
  setInterval(tick, 8000);
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('button[data-page="models"]')) setTimeout(loadHx, 300); });
})();
