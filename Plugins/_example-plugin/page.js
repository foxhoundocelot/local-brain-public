// fills the plugin's tab (the panel made <div id="plugin-example-plugin-example"> for it)
document.addEventListener('click', async e => {
  if (!(e.target.closest && e.target.closest('nav button[data-page="p_example"]'))) return;
  const el = document.getElementById('plugin-example-plugin-example'); if (!el) return;
  const d = await (await fetch('/api/p/example-plugin/hello')).json();
  el.innerHTML = `<div class="card">Hello from a plugin on <b>${d.hub}</b>. You opened this page ${d.opened} time(s).</div>`;
});
