// Gemini re-export v2 (Nov 24). Paste into the browser console (F12 > Console) on https://gemini.google.com/app while signed in.
// v1 opened chats in a frame; Gemini refuses that ("frame blocked"). v2 opens each chat in this tab the way the sidebar does
// (no page reload, so the script keeps running), waits until every answer has text, and saves gemini_redo_<date>_partN.jsonl
// to Downloads every 25 chats and at the end. Then: python C:\LocalAI\Tools\gemini_takeout_to_library.py <the files>.
// IDS = the 139 chats whose answers came out empty on Nov 24. Stop it any time with: window.gemStop = true
(async () => {
  const IDS = ["0012efccf1349f37", "009cb5ca62eeec2a", "00c48fa64efd0985", "02234f316d628834", "03eee65033901ea3", "05cba4ce65f75c88", "06624e18f2557aa4", "0a176fc0968a8f1e", "0a956ef502738c78", "0aed02d76b53101e", "0b0a3682f5c864a0", "0d6057a3f32a1898", "0f3e721c54c387cf", "0f8bf6d5f753c7bc", "13515e735f157cd6", "17d142a2d181bb4e", "191db71eb555da9e", "1aeade80ce5c0b8c", "1bf7ed5dd426c5d8", "1dc38bc4ac2c1a86", "1f06e8631e000288", "1f54e2d1bb642e59", "21a0bf391a2a0c0e", "221bddea04b65c1e", "25d447b5932dfebb", "27d21a924a97ebf0", "28216b6f9ed5f5e9", "2871ef120b6d6234", "28d6307716421063", "2ada3bef3be42271", "2bcaa59d81b4a200", "2fb81c008d48bcc7", "302d83dc6f366ed9", "3ac45da719734ddb", "3d810121019b88f3", "3e486594aa38e631", "3edc6206fb48fb39", "40bd95edb8bf1f57", "413416b755137133", "42beee98080de37a", "43fb9aff4befd1f8", "460b219521b5068d", "46958b7cd42cc2af", "478bfebb3e74af73", "4acc9986b56040e5", "4ec551a32e390d80", "577394a98d226761", "57b42972c5844313", "586cc3e56d5dabce", "58e42f36d1cdf974", "5a0d5ce78fac5924", "5b4d39cdb559e5e8", "5bccacd654cebebe", "5d16fdfb23ddce86", "5d685c1dd6b26817", "5e459a6e3e916837", "5e622f3ca1b7a877", "5f38d48d1a2e4dcd", "5f5316c8acb44f80", "612d3c89756f2928", "61d131602fe63e51", "62fa5037be0564ee", "643284c4dd216a02", "66c09f947c0dacf5", "6917d2ebed1bbdb9", "6a0ddeb1f3a826fa", "6bbd5d026771fcca", "6ca6a3164c700a8a", "6d59e13aca6687e8", "704fcc768646ad93", "71ce7190e226e74a", "745d73506350bbab", "79717323c42617dc", "7bb537e00296c016", "7f52bae19ca8a261", "88d6445aa9c0ab78", "8ae6c2e3e0b65516", "8e85227f9109c692", "8ede1e3ef7362e94", "90c8986fe6b55df0", "90dc4f8836468cc4", "9105f98a3908a95d", "9283b019badc858f", "92aabc9573bd1744", "95bef527faf1ce15", "97ea41db92703e99", "988e76695d1b2c4d", "989fa15d76d8866a", "9a2484d65016a680", "9a9e390b46fa4f3e", "a0d0fab367e991bf", "a122dda38951ae60", "a16ea284a1475af7", "a27db8d2ef4dfbda", "a2b76082edb3ad6d", "a5cd47e0324a63f9", "a9860ca525b64ead", "abc8304152de637d", "abcc5f9422f36b07", "ad37a022484e494f", "b080debd9cd9bf2b", "b1c670689e92e7f5", "b42b680a46231cf5", "b52b9eeafe671666", "b906606506a77dba", "b941df8a0aa823c6", "b9a91516ed78260a", "bc36ab3c8d305d3f", "bd54b74ebeb7dc5e", "bd8b66db302b5b01", "bd90f3c95a7fac14", "c06bfccb90176fd3", "c3d8022e203effe3", "c595000e4372c91c", "c7a5c5a62defc67c", "caf0074f3483ba6a", "d442435d2fb169d2", "d7b6992e00eb4922", "db5375f52dd2c28b", "dce1374debd8a63d", "de4b7df18ca402b1", "e179e22b5d0618ee", "e2e86ec898aaa941", "e40e39fae127450c", "e4e9cf215e6d5ff9", "e56a1ca1faf23248", "e5baf025bb4c534d", "e6d2536f3b40f2fe", "e96886a9518e621d", "ec2a87fa836e3313", "ed8d1df94a493eea", "ee40c7fec989e0d5", "efe34c604459d600", "f462ba7160118fa0", "f5e2af7adacf5fb4", "f668050e4ac02247", "f7df98b0260f5406", "f9323c3b4b0c7aaa", "fc5315b22eade8a4"];
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  let out = [], part = 0, empties = 0, skipped = [];
  const save = () => {
    if (!out.length) return; part++;
    const blob = new Blob([out.map(o => JSON.stringify(o)).join('\n') + '\n'], { type: 'application/json' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = 'gemini_redo_' + new Date().toISOString().slice(0, 10) + '_part' + part + '.jsonl'; a.click();
    console.log('saved part ' + part + ' (' + out.length + ' chats)'); out = [];
  };
  window.gemSave = save; window.gemStop = false;
  const turns = () => [...document.querySelectorAll('user-query, model-response')];
  const textOf = el => ((el.tagName === 'USER-QUERY' ? el.querySelector('.query-text') : el.querySelector('message-content')) || el).innerText.trim();
  const scroller = el => { for (let p = el; p; p = p.parentElement) { const s = getComputedStyle(p).overflowY; if ((s === 'auto' || s === 'scroll') && p.scrollHeight > p.clientHeight) return p; } return null; };
  const open = async id => {                        // like a sidebar click: the page's own router, no reload
    turns().forEach(e => e.setAttribute('data-gx-old', '1'));
    const link = document.querySelector('a[href*="/app/' + id + '"]');
    if (link) link.click();
    else { history.pushState({}, '', '/app/' + id); window.dispatchEvent(new PopStateEvent('popstate', { state: {} })); }
    const t0 = Date.now();
    while (Date.now() - t0 < 30000) {               // wait for this chat's own turns to replace the old ones
      await sleep(700);
      const ts = turns();
      if (location.pathname.includes(id) && ts.length && ts.every(e => !e.hasAttribute('data-gx-old'))) return true;
    }
    return false;
  };
  console.log('Gemini re-export v2: ' + IDS.length + ' chats');
  for (let i = 0; i < IDS.length && !window.gemStop; i++) {
    const id = IDS[i];
    if (!(await open(id))) { skipped.push(id); console.warn((i + 1) + '/' + IDS.length + '  ' + id + '  did not open - skipped'); continue; }
    let last = -1, stable = 0; const t0 = Date.now();
    while (Date.now() - t0 < 120000) {               // up to 2 min a chat: load older turns, wait for every answer
      await sleep(1500);
      const ts = turns();
      if (ts.length) { const sc = scroller(ts[0]); if (sc) sc.scrollTop = 0; }
      const ok = ts.filter(e => e.tagName === 'MODEL-RESPONSE').every(e => textOf(e).length > 0);
      if (ts.length && ts.length === last && ok) { if (++stable >= 3) break; } else stable = 0;
      last = ts.length;
    }
    const msgs = turns().map(e => ({ role: e.tagName === 'USER-QUERY' ? 'user' : 'assistant', content: textOf(e) }));
    const tEl = document.querySelector('.conversation.selected .conversation-title, [data-test-id="conversation-title"]');
    const bad = msgs.filter(m => m.role === 'assistant' && !m.content).length; empties += bad;
    out.push({ id, title: tEl ? tEl.innerText.trim() : '', messages: msgs });
    console.log((i + 1) + '/' + IDS.length + '  ' + id + '  ' + msgs.length + ' turns' + (bad ? '  (' + bad + ' answers still empty)' : ''));
    if (out.length >= 25) save();
  }
  save();
  console.log('done. empty answers: ' + empties + (skipped.length ? '. Did not open: ' + skipped.join(', ') : ''));
})();
