// g_picreq.js - picture requests from chat (parts\89m_picreq.py): pictures show inline in the Chat page, and a picture that
// finishes later (it was queued while the picture PCs were busy) appears in the open chat by itself.
(function () {
  const ws = () => (typeof WS !== 'undefined' ? WS : {user: window.LB_OWNER_ID || 'owner', pin: ''});
  const wsq = () => 'user=' + encodeURIComponent(ws().user) + '&pin=' + encodeURIComponent(ws().pin);
  // 1. a picture link in an answer shows the picture (the Studio players handle video and sound as before)
  try {
    const before = madePlayers;
    madePlayers = function (text, box) {
      const rest = [];
      for (const m of String(text || '').matchAll(/\/api\/made\?f=([^\s`'")\]]+)/g)) {
        if (/\.(png|jpe?g|webp)$/i.test(decodeURIComponent(m[1]))) {
          if (box.querySelector('img[data-made="' + m[1] + '"]')) continue;
          const a = document.createElement('a'); a.href = '/api/g/picreq/img?f=' + m[1]; a.target = '_blank';
          const im = document.createElement('img'); im.src = a.href; im.alt = 'picture'; im.dataset.made = m[1];
          im.style.cssText = 'display:block;max-width:520px;width:100%;margin-top:8px;border-radius:8px;border:1px solid var(--line)';
          a.appendChild(im); box.appendChild(a);
        } else rest.push(m[0]);
      }
      if (rest.length) before(rest.join(' '), box);
    };
  } catch (e) { /* the Chat page is not on this build */ }
  // 2. pictures that finish later: added to the chat that is open, if it is the one they were asked in
  let since = null;
  async function poll() {
    if (document.hidden) return;
    try {
      const r = await fetch('/api/g/picreq/notes?since=' + (since == null ? 1e12 : since) + '&' + wsq()); const j = await r.json(); if (!r.ok || j.error) return;
      if (since == null) { since = j.n; return; }                                  // only what arrives from now on
      since = j.n; let touched = false;
      for (const n of j.notes || []) {
        touched = true;
        if (typeof chatId !== 'undefined' && chatId && n.chat === chatId && typeof chat !== 'undefined') {
          const id = (n.text.match(/\(picture request ([^)]+)\)/) || [])[1];
          if (!chat.some(m => String(m.content || '').includes(id))) { chat.push({role: 'assistant', content: n.text}); if (typeof addMsg === 'function') addMsg('ai', n.text); }
        }
      }
      if (touched && typeof loadChats === 'function') loadChats();
    } catch (e) {}
  }
  function start() { poll(); setInterval(poll, 10000); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
