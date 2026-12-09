// x_callosum.js - "Who holds what" card on the Neurons page (parts\89zzzz_callosum.py, Nov 26): the Corpus Callosum board,
// C:\LocalAI\Callosum\chats\*.json. One row per Claude chat or Local-Brain job: what it holds, until when, doing what.
// Stale holds (done_by + 15 min passed) are greyed: they count as free. Looks only: nothing here changes the board.
// Dec 8 (per-part bookings): first one line per PC in plain words: free, partly in use (and what is still free), or whole PC.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const hhmm = s => { const m = /T(\d\d:\d\d)/.exec(String(s || '')); return m ? m[1] : ''; };
  const left = m => m == null ? '' : m === 0 ? 'now' : m > 0 ? (m >= 90 ? 'in ' + (m / 60).toFixed(1) + ' h' : 'in ' + m + ' min')
                                                      : (-m >= 90 ? (-m / 60).toFixed(1) + ' h ago' : -m + ' min ago');
  const pill = (txt, col) => `<span style="display:inline-block;min-width:64px;text-align:center;padding:1px 8px;border-radius:9px;background:${col};color:#000;font-weight:600;font-size:12px">${esc(txt)}</span>`;
  const chip = (txt, dim) => `<code style="display:inline-block;margin:1px 4px 1px 0;padding:0 6px;border-radius:4px;border:1px solid var(--line,#444);${dim ? 'text-decoration:line-through;' : ''}">${esc(txt)}</code>`;
  function card() {
    let c = $e('cbCard'); if (c) return c;
    const top = $e('nrTop'); if (!top) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'cbCard';
    top.parentNode.insertBefore(c, top.nextSibling); return c;
  }
  function row(e) {
    const stale = e.status === 'stale' || e.status === 'broken';
    const p = e.status === 'live' ? (e.why ? pill('overdue', 'var(--warn,#e8c547)') : pill('holding', 'var(--heat,#f90)'))
            : e.status === 'stale' ? pill('stale', 'var(--lc-idle,#7a8fb8)') : pill('broken', 'var(--bad,#d78)');
    const who = `<div><b>${esc(e.chat)}</b>${e.panel_job ? '<div class="small dim">Local-Brain job</div>' : ''}</div>`;
    const until = e.done_by ? `until <b>${esc(hhmm(e.done_by))}</b> <span class="dim">(${esc(left(e.mins_left))})</span>` : '';
    return `<div class="cb-row cb-${esc(e.status)}" style="display:grid;grid-template-columns:150px 86px 1fr;gap:8px;align-items:start;padding:5px 0;border-top:1px solid var(--line,#333);${stale ? 'opacity:.45' : ''}">
      ${who}${p}<div class="small">${(e.holds || []).map(h => chip(h, stale)).join('')} ${until}
      ${e.doing ? '<div>' + esc(e.doing) + (e.pc ? ' <span class="dim">on ' + esc(e.pc) + '</span>' : '') + '</div>' : ''}
      ${e.why ? '<div class="dim">' + esc(e.why) + (e.status === 'stale' ? ' - counts as free' : '') + '</div>' : ''}</div></div>`;
  }
  function pcline(p) {
    const col = p.state === 'free' ? '#33CC66' : p.state === 'whole' ? 'var(--warn,#e8c547)' : 'var(--lc-idle,#7a8fb8)';
    const word = p.state === 'free' ? 'free' : p.state === 'whole' ? 'whole PC' : 'partly used';
    return `<div class="small" style="display:grid;grid-template-columns:96px 1fr;gap:8px;align-items:start;padding:2px 0">${pill(word, col)}<span>${esc(p.text)}</span></div>`;
  }
  function draw(S) {
    const c = card(); if (!c || !S) return;
    const B = S.board || [];
    const busy = B.filter(e => e.status !== 'idle'), idle = B.filter(e => e.status === 'idle');
    const inbox = Object.entries(S.inbox || {}).map(([k, n]) => `${esc(k)} (${n})`).join(', ');
    c.innerHTML = `<h3 style="margin-top:0">Who holds what <span class="small dim" style="font-weight:normal">(Callosum board, updated ${esc(S.at || '')})</span></h3>
      <p class="small dim" style="margin:0 0 6px">Every Claude chat and Local-Brain job says here which PC or card it uses, until when. A hold counts until its time + ${S.stale_after_min || 15} min; greyed = left behind, counts as free.
        ${S.respect ? 'Local-Brain gives no picture / shape / paint to a card a chat holds.' : '<b>Local-Brain ignores the chats\' holds (callosum_respect is off).</b>'}</p>
      ${S.problem ? '<p class="small" style="color:var(--bad,#d78)">' + esc(S.problem) + '</p>' : ''}
      ${(S.pcs || []).length ? '<div style="margin:2px 0 8px">' + S.pcs.map(pcline).join('') + '<div class="small dim" style="margin-top:3px">Chats book parts of a PC (a card, a Unity slot, a CPU share), never the whole PC unless they say why. Two chats on one PC are fine.</div></div>' : ''}
      ${S.exists === false ? '<p class="small dim">The board folder ' + esc(S.folder) + ' does not exist yet: nobody has claimed anything.</p>' : ''}
      ${busy.map(row).join('') || '<p class="small dim" style="margin:4px 0">Nobody holds anything right now.</p>'}
      ${idle.length ? '<div class="small dim" style="margin-top:6px">Idle: ' + idle.map(e => esc(e.chat)).join(', ') + '</div>' : ''}
      ${inbox ? '<div class="small" style="margin-top:6px"><b>Messages waiting:</b> ' + inbox + '</div>' : ''}
      ${S.last ? '<div class="small dim" style="margin-top:6px">Last wait: ' + esc(S.last) + '</div>' : ''}`;
  }
  async function load() {
    const sec = $e('neurons'); if (!sec || !(sec.classList.contains('show') || sec.offsetParent !== null)) return;
    try { const r = await fetch('/api/x/callosum'); if (r.ok) draw(await r.json()); } catch (e) {}
  }
  setInterval(load, 5000); setTimeout(load, 900);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('nav [data-page="neurons"]'); if (b) setTimeout(load, 300); });
})();
