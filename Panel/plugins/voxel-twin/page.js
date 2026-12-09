// Voxel twin tab: pick a painted model, press Make, see the before/after picture.
(function () {
  const ID = 'plugin-voxel-twin-voxeltwin', API = '/api/p/voxel-twin/';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const post = async b => (await fetch(API + 'do', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b)})).json();
  const pic = p => `${API}file?p=${encodeURIComponent(p)}`;
  let timer = null, models = null;
  async function draw(msg) {
    const el = document.getElementById(ID); if (!el) return;
    const d = await (await fetch(API + 'state')).json();
    if (!models) models = (await (await fetch(API + 'models')).json()).models || [];
    const j = d.job;
    el.innerHTML = `
      <div class="card"><p style="margin-top:0">Turn any painted 3D model (.glb or .fbx) into a <b>voxel version</b> made of little cubes: a .vox for voxel games and MagicaVoxel, an .obj, and a before/after picture.
        It runs in Blender on this PC, in the background. Free.</p>
        ${d.blender ? '' : '<div style="color:#f5a04a">Blender is not installed here. Install it from blender.org, or type where it is in Settings below.</div>'}
        ${d.pil ? '' : '<div style="color:#f5a04a">The Python running Local-Brain has no Pillow (picture library): set a Python that has it in Settings below.</div>'}
        <div style="margin:6px 0"><label class="small">Model file<br><input id="vtModel" list="vtList" style="width:100%;max-width:620px" placeholder="C:\\...\\model.glb"></label>
          <datalist id="vtList">${models.map(m => `<option value="${esc(m)}">`).join('')}</datalist>
          <div class="small">Start typing, or pick one of the ${models.length} models found in ${esc(d.folders.join(', '))}.</div></div>
        <div style="margin:6px 0"><label class="small">Name<br><input id="vtName" placeholder="(the file name)"></label>
          <label class="small" style="margin-left:12px">Size<br><select id="vtSize"><option value="fine">Fine (64 cubes tall)</option><option value="chunky">Chunky (32 tall)</option><option value="retro">Retro (16 tall)</option></select></label>
          <label class="small" style="margin-left:12px">Colours<br><input id="vtCol" type="number" min="4" max="64" value="24" style="width:5em"></label></div>
        <details><summary class="small">The paint is in a separate picture (some .fbx files)</summary><input id="vtTex" style="width:100%;max-width:620px" placeholder="C:\\...\\texture.png"></details>
        <div class="acts"><button class="btn go" id="vtGo" style="font-size:1.1em;padding:8px 22px" ${j && j.state === 'running' ? 'disabled' : ''}>Make the voxel twin</button>
          <span class="small" id="vtSay">${esc(msg || '')}</span></div></div>
      ${j ? `<div class="card"><h3 style="margin-top:0">${esc(j.name)}: ${j.state === 'running' ? '…' : j.state === 'done' ? '✓ done' : '✗ failed'}</h3>
        <div>${esc(j.step)}</div>${j.note ? `<div class="small">${esc(j.note)}</div>` : ''}
        ${j.state === 'done' ? `<img style="max-width:100%;border-radius:6px;margin-top:6px" src="${pic(j.folder + '\\' + j.name + '_before_after.png')}?t=${Date.now()}">
          <div class="small">Saved in ${esc(j.folder)}: ${esc(j.name)}_twin.vox, .obj, .mtl</div>` : ''}
        ${j.state === 'failed' ? `<div class="small"><a target="_blank" href="${pic(j.folder + '\\twin-log.txt')}">What Blender said</a></div>` : ''}</div>` : ''}
      <div class="card"><h3 style="margin-top:0">Twins made so far (${d.twins.length})</h3><div style="display:flex;flex-wrap:wrap;gap:8px">
        ${d.twins.map(t => `<div style="width:260px"><img loading="lazy" style="width:100%;border-radius:4px" src="${pic(t.folder + '\\' + t.name + '_before_after.png')}"><div class="small">${esc(t.name)} · ${esc(t.when)}</div></div>`).join('') || '<span class="small">None yet.</span>'}</div>
        <div class="small">Folder: ${esc(d.out)}</div></div>
      <details class="card"><summary>Settings</summary>
        ${[['blender', 'Blender (blender.exe)', d.blender], ['python', 'Python with Pillow (python.exe)', ''], ['out', 'Where twins are saved', d.out]].map(([k, l, v]) =>
          `<div style="margin:4px 0"><label class="small">${l}<br><input data-set="${k}" value="${esc(v)}" style="width:100%;max-width:620px"></label></div>`).join('')}
        <div class="acts"><button class="btn sm" id="vtSave">Save</button></div></details>`;
    el.querySelector('#vtGo').onclick = async () => {
      const r = await post({action: 'start', model: el.querySelector('#vtModel').value, name: el.querySelector('#vtName').value, size: el.querySelector('#vtSize').value,
                            colours: el.querySelector('#vtCol').value, texture: el.querySelector('#vtTex').value});
      draw(r.message || r.error);
    };
    el.querySelector('#vtSave').onclick = async () => { const b = {action: 'settings'}; el.querySelectorAll('[data-set]').forEach(i => b[i.dataset.set] = i.value); const r = await post(b); draw(r.message || r.error); };
    clearTimeout(timer); if (j && j.state === 'running') timer = setTimeout(() => draw(), 3000);
  }
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('nav button[data-page="p_voxeltwin"]')) setTimeout(draw, 30); });
})();
