// Recolour plants tab: pick a folder of trees/bushes, pick two colours, press Repaint, see before/after.
(function () {
  const ID = 'plugin-foliage-recolor-recolor', API = '/api/p/foliage-recolor/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const post = async b => (await fetch(API + 'do', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)})).json();
  const pic = p => `${API}file?p=${encodeURIComponent(p)}`;
  const hue2hex = h => { const f = n => { const k = (n + h / 30) % 12, a = 0.65 * Math.min(0.5, 1 - 0.5); return Math.round(255 * (0.5 - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, '0'); }; return '#' + f(0) + f(8) + f(4); };
  const hex2hue = x => { const r = parseInt(x.substr(1, 2), 16) / 255, g = parseInt(x.substr(3, 2), 16) / 255, b = parseInt(x.substr(5, 2), 16) / 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn; if (!d) return 0;
    let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; return Math.round((h * 60 + 360) % 360); };
  let folders = null, timer = null, leaf = 28, wood = 25, setName = 'Autumn orange';
  async function models(el) {
    const f = el.querySelector('#frFolder').value, box = el.querySelector('#frFiles');
    if (!f) { box.innerHTML = ''; return; }
    const d = await (await fetch(API + 'models?folder=' + encodeURIComponent(f))).json();
    box.innerHTML = d.error ? esc(d.error) : `<div class="small">${d.files.length} models - untick any you want to leave out:</div>` +
      d.files.map(x => `<label class="small" style="display:inline-block;margin-right:10px"><input type="checkbox" data-f="${esc(x)}" checked> ${esc(x)}</label>`).join('');
  }
  async function draw(msg) {
    const el = document.getElementById(ID); if (!el) return;
    const d = await (await fetch(API + 'state')).json();
    if (!folders) folders = (await (await fetch(API + 'folders')).json()).folders || [];
    const j = d.job;
    el.innerHTML = `
      <div class="card"><p style="margin-top:0">Repaint the trees, bushes and plants you already have in new colours: leaves one colour, trunks and branches another. The shading stays.
        No credits and no new models: it saves repainted <b>copies</b> and never changes your originals.</p>
        ${d.libs ? '' : '<div style="color:#f5a04a">The Python running Local-Brain has no numpy / Pillow: set a Python that has them in Settings below.</div>'}
        <label class="small">Folder of models<br><select id="frFolder" style="max-width:640px"><option value="">pick a folder…</option>
          ${folders.map(f => `<option value="${esc(f.folder)}">${f.plants ? '🌳 ' : ''}${esc(f.folder)} (${f.count})</option>`).join('')}</select></label>
        <div id="frFiles" style="margin:6px 0"></div>
        <div class="small" style="margin-top:6px">Quick picks:</div>
        <div>${d.presets.map((p, i) => `<button class="btn sm" data-pre="${i}" style="margin:2px"><span style="color:${hue2hex(p.leaf)}">●</span><span style="color:${hue2hex(p.wood)}">●</span> ${esc(p.name)}</button>`).join('')}</div>
        <div style="margin:8px 0"><label class="small">Leaves <input type="color" id="frLeaf" value="${hue2hex(leaf)}"></label>
          <label class="small" style="margin-left:14px">Wood <input type="color" id="frWood" value="${hue2hex(wood)}"></label>
          <label class="small" style="margin-left:14px">Name of this colour set <input id="frName" value="${esc(setName)}"></label></div>
        <div class="acts"><button class="btn go" id="frGo" style="font-size:1.1em;padding:8px 22px" ${j && j.state === 'running' ? 'disabled' : ''}>Repaint</button>
          ${j && j.state === 'running' ? '<button class="btn sm" id="frStop">Stop</button>' : ''}<span class="small" id="frSay">${esc(msg || '')}</span></div></div>
      ${j ? `<div class="card"><h3 style="margin-top:0">${esc(j.set)}: ${j.state === 'running' ? '…' : j.state === 'done' ? '✓' : '✗'} ${esc(j.step)}</h3>
        <div style="display:flex;flex-wrap:wrap;gap:8px">${j.done.map(x => x.pic ? `<div><img loading="lazy" style="width:300px;border-radius:4px" src="${pic(x.pic)}"><div class="small">${esc(x.file)}</div></div>`
          : `<div class="small" style="color:${x.ok ? 'inherit' : '#f07a7a'}">${esc(x.file)} ${x.ok ? '' : 'could not be repainted'}</div>`).join('')}</div>
        <div class="small">Saved in ${esc(j.out)}</div></div>` : ''}
      <div class="card"><h3 style="margin-top:0">Colour sets made (${d.sets.length})</h3>
        ${d.sets.map(s => `<details><summary>${esc(s.name)} <span class="small">${s.models} models · ${esc(s.folder)}</span></summary><div style="display:flex;flex-wrap:wrap;gap:6px">
          ${s.pics.map(p => `<img loading="lazy" style="width:260px;border-radius:4px" src="${pic(s.folder + '\\' + p)}">`).join('')}</div></details>`).join('') || '<span class="small">None yet.</span>'}</div>
      <details class="card"><summary>Settings</summary>
        ${[['python', 'Python with numpy and Pillow (python.exe)'], ['out', 'Where repainted copies go (' + d.out + ')'], ['model_root', 'Where to look for model folders']].map(([k, l]) =>
          `<div style="margin:4px 0"><label class="small">${esc(l)}<br><input data-set="${k}" style="width:100%;max-width:620px"></label></div>`).join('')}
        <div class="acts"><button class="btn sm" id="frSave">Save</button></div></details>`;
    el.querySelector('#frFolder').onchange = () => models(el);
    el.querySelectorAll('[data-pre]').forEach(b => b.onclick = () => { const p = d.presets[+b.dataset.pre]; leaf = p.leaf; wood = p.wood; setName = p.name;
      el.querySelector('#frLeaf').value = hue2hex(leaf); el.querySelector('#frWood').value = hue2hex(wood); el.querySelector('#frName').value = setName; });
    el.querySelector('#frGo').onclick = async () => {
      const files = [...el.querySelectorAll('#frFiles [data-f]')].filter(c => c.checked).map(c => c.dataset.f);
      leaf = hex2hue(el.querySelector('#frLeaf').value); wood = hex2hue(el.querySelector('#frWood').value); setName = el.querySelector('#frName').value;
      const r = await post({action: 'start', folder: el.querySelector('#frFolder').value, files, leaf, wood, set: setName});
      draw(r.message || r.error);
    };
    const st = el.querySelector('#frStop'); if (st) st.onclick = async () => draw((await post({action: 'stop'})).message);
    el.querySelector('#frSave').onclick = async () => { const b = {action: 'settings'}; el.querySelectorAll('[data-set]').forEach(i => { if (i.value) b[i.dataset.set] = i.value; }); draw((await post(b)).message); };
    clearTimeout(timer); if (j && j.state === 'running') timer = setTimeout(() => draw(), 2500);
  }
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="p_recolor"]')) setTimeout(draw, 30); });
})();
