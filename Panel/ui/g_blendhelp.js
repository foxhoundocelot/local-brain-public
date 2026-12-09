// g_blendhelp.js - "Blender on other PCs" card on the Asset queue page (parts\89n_blendhelp.py): which PCs have Blender,
// Install / Check buttons, the builds they are doing now and the last results.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const askPin = () => { const v = prompt('This workspace has a PIN. Enter it to change this:'); if (v === null) return false;
    try { if (typeof WS !== 'undefined') WS.pin = v; sessionStorage.setItem('lb-ws-pin', v); } catch (x) {} return true; };
  const send = async (b, again) => { const r = await fetch('/api/g/blendhelp', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({user: ws().user, pin: ws().pin}, b))});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && /PIN/i.test(j.error || '') && !again && askPin()) return send(b, true);
    if (!r.ok || j.error) throw new Error(j.error || ('answered ' + r.status)); return j; };
  const ST = {ready: ['ready', 'good'], missing: ['no Blender yet', 'dim'], old: ['older Blender', 'warnc'], installing: ['installing…', 'warnc'],
              offline: ['offline', 'dim'], error: ['problem', 'err'], unknown: ['not checked yet', 'dim']};
  function card() {
    let c = $e('bhCard'); if (c) return c;
    const pc = $e('pcCard'); if (!pc) return null;
    c = document.createElement('div'); c.className = 'card'; c.id = 'bhCard'; c.style.padding = '10px 14px';
    pc.parentNode.insertBefore(c, pc.nextSibling); return c;
  }
  let S = null;
  function draw() {
    const c = card(); if (!c || !S) return;
    const busy = {}; (S.jobs || []).forEach(j => busy[j.pc] = j);
    const rows = (S.pcs || []).map(p => {
      const st = ST[p.state] || [p.state, 'dim'], j = busy[p.name];
      const what = j ? `<b class="good">building ${esc(j.name)}</b> (${j.mins} min)` : p.hot ? `<span class="warnc">cooling down (no builds until ${p.limits.resume} °C)</span>`
        : p.resting_s ? `<span class="dim">resting ${p.resting_s} s after its last build</span>` : `<span class="${st[1]}">${st[0]}</span>`;
      const L = p.limits || {}, info = [p.cores ? p.cores + ' threads' + (L.threads ? ' (builds use ' + L.threads + ')' : '') : '', p.version ? 'Blender ' + esc(p.version) : '', p.arch === 'ARM64' ? 'ARM' : '',
        L.max_temp && L.max_temp < 90 ? 'pauses at ' + L.max_temp + ' °C' : '', L.rest_s ? 'rests ' + L.rest_s + ' s between builds' : ''].filter(Boolean).join(', ');
      const btn = ['missing', 'old', 'error'].includes(p.state) ? ` <button class="small" data-bhi="${esc(p.name)}">Install Blender ${esc(S.hub_version)}</button>` : '';
      return `<li><b>${esc(p.name)}</b>: ${what}${info ? ' <span class="small dim">(' + info + ')</span>' : ''}${btn}${p.note && p.state !== 'ready' ? '<div class="small dim">' + esc(p.note) + '</div>' : ''}</li>`;
    }).join('');
    const rec = (S.recent || []).slice(0, 6).map(r => `${esc(r.at)} ${esc(r.name)} on ${esc(r.pc)}: ${r.ok ? '<span class="good">done</span> in ' + Math.round(r.secs / 60) + ' min' : '<span class="warnc">back to this PC</span> (' + esc(r.note) + ')'}`).join('<br>');
    c.innerHTML = `<b>Blender on other PCs</b> <span class="small dim">(the build step - cleanup, game mesh, voxels, textures, rigs - runs on free PCs too, one asset each, so several build at once; this PC builds from the front of the queue, the others from the back)</span>
      <div class="acts" style="margin:6px 0 0"><label class="chk" style="margin:0"><input type="checkbox" id="bhOn" ${S.on ? 'checked' : ''}> Hand builds to other PCs</label>
      <button class="small" id="bhCheck">Check the PCs again</button><span class="small dim">${S.open ? S.open + ' build(s) waiting for a PC' : ''}</span></div>
      <ul class="small" style="margin:6px 0 0;padding-left:18px">${rows || '<li class="dim">No accepted Neurons.</li>'}</ul>
      ${rec ? '<div class="small dim" style="margin-top:4px">' + rec + '</div>' : ''}${S.error ? '<div class="small err">' + esc(S.error) + '</div>' : ''}`;
    $e('bhOn').onchange = () => send({action: 'on', on: $e('bhOn').checked}).then(j => { S = j; draw(); say('Builds on other PCs ' + (j.on ? 'on' : 'off') + '.'); }).catch(e => say(e.message, true));
    $e('bhCheck').onclick = () => send({action: 'check'}).then(() => say('Asking each PC whether it has Blender…')).catch(e => say(e.message, true));
    c.querySelectorAll('[data-bhi]').forEach(b => b.onclick = () => { if (!confirm('Download Blender ' + S.hub_version + ' (about 400 MB) from blender.org onto ' + b.dataset.bhi + '?')) return;
      b.disabled = true; send({action: 'install', pc: b.dataset.bhi}).then(() => say('Installing Blender on ' + b.dataset.bhi + ' - a few minutes.')).catch(e => { b.disabled = false; say(e.message, true); }); });
  }
  const onQueue = () => { const s = $e('queue'); return !!(s && s.classList.contains('show')); };
  async function poll() {
    if (document.hidden || !$e('pcCard') || (S && !onQueue())) return;          // only while the Asset queue page is open (the first poll fills it)
    try { const r = await fetch('/api/g/blendhelp'); if (r.ok) { S = await r.json(); draw(); } } catch (e) {}
  }
  poll(); setInterval(poll, 10000);
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="queue"]')) setTimeout(poll, 100); });
})();
