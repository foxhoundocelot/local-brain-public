// x_thoth.js - Thoth on / off button in the Local-Brain chat (parts\89zr_bigbrain.py, Dec 1). Thoth = gpt-oss-120b on the P40.
// Off frees the Dell: the 120B unloads (after an answer in progress), the asset queue resumes, its Callosum hold goes.
(function () {
  const $ = id => document.getElementById(id);
  const LOOK = {on: ['Thoth: on', '#33CC66', 'Turn off (frees the P40 and the queue)'], loading: ['Thoth: loading...', '#FFCC66', ''],
    stopping: ['Thoth: stopping...', '#FFCC66', ''], away: ['Thoth: lent the P40 out', '#99CCFF', ''], off: ['Thoth: off', '#888', 'Turn on (takes the P40, 1-3 min)']};
  let state = '', busy = false;
  function place() {
    let w = $('thothBox'); if (w) return w;
    const top = $('lbConvTop'), box = $('chatBox'); if (!top && !box) return null;
    w = document.createElement('span'); w.id = 'thothBox';
    w.style.cssText = 'display:inline-flex;align-items:center;gap:6px;margin-left:auto;font-size:12px';
    w.innerHTML = '<span id="thothDot" style="width:9px;height:9px;border-radius:50%;background:#888;display:inline-block"></span>' +
      '<span id="thothTxt">Thoth</span><button type="button" class="btn sm" id="thothBtn" hidden></button>';
    if (top) top.appendChild(w); else { const d = document.createElement('div'); d.className = 'acts'; d.style.margin = '0 0 6px'; d.appendChild(w); box.parentNode.insertBefore(d, box); }
    $('thothBtn').onclick = toggle; return w;
  }
  function draw(st) {
    if (!place()) return; state = st; const L = LOOK[st] || LOOK.off;
    $('thothDot').style.background = L[1]; $('thothTxt').textContent = L[0];
    const b = $('thothBtn'); b.hidden = !L[2] || busy; b.textContent = st === 'on' ? 'Turn off' : 'Turn on'; b.title = L[2];
  }
  async function poll() {
    const sec = $('chat'); if (document.hidden || (state && sec && !sec.classList.contains('show'))) return;          // only while the Chat page is open (the first poll fills it)
    try { const r = await fetch('/api/thoth/state'); if (r.ok) draw((await r.json()).state); } catch (e) {}
  }
  async function toggle() {
    const on = state !== 'on';
    if (!on && !confirm('Turn Thoth off? The 120B unloads (after an answer in progress), the P40 and the asset queue are free again.')) return;
    busy = true; draw(state);
    try {
      const r = await fetch('/api/thoth/switch', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({on})});
      const j = await r.json().catch(() => ({})); $('thothTxt').textContent = j.message || j.error || 'Done';
    } catch (e) { $('thothTxt').textContent = 'Could not reach Local-Brain'; }
    busy = false; setTimeout(poll, 3000);
  }
  function go() { poll(); setInterval(poll, 10000);
    document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="chat"]')) setTimeout(poll, 100); }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(go, 500)); else setTimeout(go, 500);
})();
