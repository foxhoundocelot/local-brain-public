// x_needs_you.js - "Needs You" card on the Neurons page (parts\94n_needs_you.py, Dec 8): what waits on you right now (Claude asking
// for Allow, a Board Room tool ask, a task or change waiting), the on/off switch for the wall panel's tile + pop-up + spoken nudge,
// and the name it says ("Owner, Claude needs your approval"; empty = no name).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const age = s => s < 60 ? 'just now' : s < 3600 ? Math.floor(s / 60) + ' min' : Math.floor(s / 3600) + ' h ' + Math.floor(s % 3600 / 60) + ' min';
  function card() {
    let c = $e('nyCard'); if (c) return c;
    const top = $e('nrTop'); if (!top) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'nyCard';
    top.parentNode.insertBefore(c, top.nextSibling); return c;
  }
  async function call(body) {
    const r = await fetch('/api/x/needs-you', body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  }
  async function draw() {
    const c = card(); if (!c || c.contains(document.activeElement)) return;
    let d; try { d = await call(); } catch (e) { return; }
    const snd = Object.keys(d.sounds || {});
    c.innerHTML = `<h3 style="margin-top:0">Needs You <span class="small dim">(wall panel alerts)</span></h3>
      <div class="acts" style="gap:10px"><label><input type="checkbox" id="nyOn" ${d.on ? 'checked' : ''}> Alert me on the wall panel when something waits for my click</label>
        <label class="small">Name it says <input id="nyName" value="${esc(d.name)}" placeholder="(none)" style="width:110px"></label><span id="nySay" class="small"></span></div>
      <div class="small" style="margin-top:6px">${(d.items || []).length ? d.items.map(i => `<div>• <b>${esc(i.src)}</b>: ${esc(i.title)} <span class="dim">${esc(i.where)} · ${age(i.age_s)}</span></div>`).join('') : '<span class="dim">Nothing waits on you.</span>'}</div>
      <div class="small dim" style="margin-top:6px">Claude windows on this PC report here once Tools\\Needs-You-Hooks.bat has run. Sounds: put needs_you / chime / alert / alarm (.wav or .mp3) in the Kiosk-Sounds folder${snd.length ? ' (now: ' + snd.map(esc).join(', ') + ')' : ' (none yet: built-in soft sounds)'}.</div>`;
    const set = async b => { try { $e('nySay').textContent = (await call(Object.assign({action: 'set'}, b))).message; } catch (e) { $e('nySay').textContent = e.message; } };
    $e('nyOn').onchange = () => set({on: $e('nyOn').checked});
    $e('nyName').onchange = () => set({name: $e('nyName').value.trim()});
  }
  setInterval(() => { if ($e('nrTop') && document.visibilityState === 'visible') draw(); }, 15000);
  setTimeout(draw, 1500);
})();
