// x_resize.js - drag-to-resize panel edges (Dec 4 2026, the owner: "resize margin boxes like your app and anti grav have", "anywhere
// with a panel dividing line"), plus a thinner page list whose top boxes fit it. Nothing else is edited: this script adds thin
// handles on the dividing lines and sets CSS variables; widths are remembered per window (localStorage lbSplit.*).
//   - page list (new look and Classic): its right edge. Default = the width of its longest page name (not the old 252 px).
//   - Chat page: conversations list | chat | side panel (who answers, Details / Library / Computer), both edges.
//   - Board Rooms: rooms list | chat | status, both edges; and the top of the message box (taller / shorter).
//   - Chat page message box: its top edge.
// Double-click a handle = back to the default. Narrow windows (phone layout) get no handles.
(function () {
  const q = s => document.querySelector(s);
  const KEY = 'lbSplit.';
  const css = `
  @media (min-width:900px){
    html.lb-shell body #main{grid-template-columns:76px var(--lbNavW,252px) minmax(0,1fr)}
    html:not(.lb-shell):not(.lb-embed) body #main{grid-template-columns:var(--lbNavW,176px) minmax(0,1fr)}
    html.lb-shell body #lbChat{grid-template-columns:var(--lbChatListW,240px) minmax(0,1fr) var(--lbChatSideW,320px)}
    html.lb-shell nav{container-type:inline-size;overflow-x:hidden}
    html.lb-shell nav button[data-page]{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex-shrink:0}
    #lbBrand{min-width:0} #lbBrand > :last-child{min-width:0}
    #lbBrand b{font-size:clamp(12px,8.6cqi,20px);white-space:nowrap}
    #lbBrand small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #lbCount{gap:4px} #lbCount button{padding:4px 1px;min-width:0}
    #lbCount button b{font-size:clamp(14px,10cqi,19px)}
    #lbCount button span{font-size:clamp(7px,6.4cqi,10px);letter-spacing:.02em;white-space:nowrap}
    #lbMode{gap:3px} #lbMode button{font-size:clamp(9.5px,7.6cqi,13px);letter-spacing:.03em;min-width:0;white-space:nowrap}
  }
  .lbSplit{position:fixed;z-index:60;touch-action:none;display:none}
  .lbSplit.c{width:10px;cursor:col-resize} .lbSplit.r{height:10px;cursor:row-resize}
  .lbSplit::after{content:"";position:absolute;border-radius:2px;background:transparent;transition:background .15s}
  .lbSplit.c::after{left:4px;top:0;bottom:0;width:3px} .lbSplit.r::after{top:4px;left:0;right:0;height:3px}
  .lbSplit:hover::after,.lbSplit.drag::after,.lbSplit:focus-visible::after{background:var(--heat,#FF9900)}
  .lbSplit:focus-visible{outline:none}
  html.lbDragC, html.lbDragC *{cursor:col-resize!important;user-select:none!important}
  html.lbDragR, html.lbDragR *{cursor:row-resize!important;user-select:none!important}`;

  // the longest page name in the page list, so the list is only as wide as it needs to be
  function navFit() {
    const nav = q('nav'); if (!nav) return 0;
    const cv = navFit.cv || (navFit.cv = document.createElement('canvas')), ctx = cv.getContext('2d');
    let w = 0;
    nav.querySelectorAll('button[data-page], .lbGrp').forEach(b => {
      if (!b.offsetParent) return;
      const st = getComputedStyle(b); ctx.font = `${st.fontWeight} ${st.fontSize} ${st.fontFamily}`;
      const t = (b.textContent || '').trim(); if (!t) return;
      const ls = parseFloat(st.letterSpacing) || 0;
      w = Math.max(w, ctx.measureText(t).width + ls * t.length + (b.matches('.lbGrp') ? 60 : 46));      // dot + gap + padding
    });
    const ns = getComputedStyle(nav);
    return Math.ceil(w + parseFloat(ns.paddingLeft) + parseFloat(ns.paddingRight) + 6);
  }

  // edges: el = the panel whose edge is dragged; side 'right' = its right edge (grows to the right), 'left' = its left edge
  const COLS = [
    {id: 'nav', el: () => q('nav'), side: 'right', v: '--lbNavW', min: 140, max: 360, def: () => Math.max(176, Math.min(252, navFit() || 200)), off: 0},
    {id: 'chatList', el: () => q('#lbChat #lbList'), side: 'right', v: '--lbChatListW', min: 170, max: 460, def: () => 240, off: 0},
    {id: 'chatSide', el: () => q('#lbChat #lbSide'), side: 'left', v: '--lbChatSideW', min: 250, max: 640, def: () => 320, off: 0},
    {id: 'roomL', el: () => q('#rmWrap:not(.in) .rmL'), side: 'right', v: '--rmLW', min: 170, max: 460, def: () => 240, off: 6},
    {id: 'roomR', el: () => q('#rmWrap:not(.in) .rmR'), side: 'left', v: '--rmRW', min: 250, max: 560, def: () => 280, off: -6},
  ];
  // message boxes: drag their top edge
  const ROWS = [
    {id: 'roomText', ta: () => q('#rmText'), bar: () => { const t = q('#rmText'); return t && t.closest('.card'); }, min: 44, def: 84},
    {id: 'chatText', ta: () => q('#lbConv #chatBox textarea'), bar: () => q('#lbConv #chatBox'), min: 40, def: 0},
  ];
  const saved = id => { const n = parseFloat(localStorage.getItem(KEY + id)); return isFinite(n) && n > 0 ? n : 0; };
  const root = document.documentElement;

  function apply() {
    COLS.forEach(c => {
      const w = saved(c.id) || (c.id === 'nav' ? c.def() : 0);
      if (w) root.style.setProperty(c.v, Math.round(Math.min(c.max, Math.max(c.min, w))) + 'px'); else root.style.removeProperty(c.v);
    });
    ROWS.forEach(r => { const t = r.ta(), h = saved(r.id); if (t && h && t.dataset.lbH !== String(h)) { t.style.height = h + 'px'; t.dataset.lbH = String(h); } });
  }

  const handles = {};
  function handle(id, kind) {
    if (handles[id]) return handles[id];
    const h = document.createElement('div'); h.className = 'lbSplit ' + kind; h.tabIndex = 0;
    h.setAttribute('role', 'separator'); h.setAttribute('aria-orientation', kind === 'c' ? 'vertical' : 'horizontal');
    h.title = 'Drag to resize. Double-click: back to the default size.';
    document.body.appendChild(h); handles[id] = h; return h;
  }

  function place() {
    const wide = window.innerWidth >= 900;
    COLS.forEach(c => {
      const h = handle(c.id, 'c'), el = c.el();
      const r = el && el.offsetParent ? el.getBoundingClientRect() : null;
      const ok = wide && r && r.height > 120 && r.width > 0 && r.width < window.innerWidth * 0.8;
      h.style.display = ok ? 'block' : 'none'; if (!ok) return;
      const x = (c.side === 'right' ? r.right : r.left) + c.off - 5;
      const top = Math.max(0, r.top), bot = Math.min(window.innerHeight, r.bottom);
      h.style.left = x + 'px'; h.style.top = top + 'px'; h.style.height = Math.max(0, bot - top) + 'px';
      h.setAttribute('aria-label', 'Resize ' + ({nav: 'the page list', chatList: 'the conversations list', chatSide: 'the chat side panel', roomL: 'the rooms list', roomR: 'the room status column'}[c.id]));
    });
    ROWS.forEach(rw => {
      const h = handle(rw.id, 'r'), bar = rw.bar(), t = rw.ta();
      const r = bar && t && bar.offsetParent ? bar.getBoundingClientRect() : null;
      const ok = r && r.width > 200 && r.top > 0 && r.top < window.innerHeight;
      h.style.display = ok ? 'block' : 'none'; if (!ok) return;
      h.style.left = r.left + 'px'; h.style.width = r.width + 'px'; h.style.top = (r.top - 6) + 'px';
      h.setAttribute('aria-label', 'Resize the message box');
    });
  }

  function dragCol(c, e) {
    const el = c.el(); if (!el) return;
    e.preventDefault(); const h = handles[c.id]; h.setPointerCapture(e.pointerId); h.classList.add('drag'); root.classList.add('lbDragC');
    const r0 = el.getBoundingClientRect();
    let w = r0.width;
    const move = ev => {
      w = c.side === 'right' ? ev.clientX - r0.left - c.off : r0.right - ev.clientX + c.off;
      w = Math.round(Math.min(c.max, Math.max(c.min, w)));
      root.style.setProperty(c.v, w + 'px'); place(); window.dispatchEvent(new Event('resize'));
    };
    const up = () => { h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up); h.removeEventListener('pointercancel', up);
                       h.classList.remove('drag'); root.classList.remove('lbDragC'); localStorage.setItem(KEY + c.id, String(w)); place(); };
    h.addEventListener('pointermove', move); h.addEventListener('pointerup', up); h.addEventListener('pointercancel', up);
  }
  function dragRow(rw, e) {
    const t = rw.ta(); if (!t) return;
    e.preventDefault(); const h = handles[rw.id]; h.setPointerCapture(e.pointerId); h.classList.add('drag'); root.classList.add('lbDragR');
    const y0 = e.clientY, h0 = t.getBoundingClientRect().height;
    let nh = h0;
    const move = ev => { nh = Math.round(Math.min(window.innerHeight * 0.6, Math.max(rw.min, h0 + (y0 - ev.clientY)))); t.style.height = nh + 'px'; t.dataset.lbH = String(nh); place(); };
    const up = () => { h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up); h.removeEventListener('pointercancel', up);
                       h.classList.remove('drag'); root.classList.remove('lbDragR'); localStorage.setItem(KEY + rw.id, String(nh)); place(); };
    h.addEventListener('pointermove', move); h.addEventListener('pointerup', up); h.addEventListener('pointercancel', up);
  }
  function keyCol(c, e) {                       // arrow keys move a focused handle 10 px
    const d = e.key === 'ArrowLeft' ? -10 : e.key === 'ArrowRight' ? 10 : 0; if (!d) return;
    e.preventDefault(); const el = c.el(); if (!el) return;
    const w = Math.round(Math.min(c.max, Math.max(c.min, el.getBoundingClientRect().width + (c.side === 'right' ? d : -d))));
    root.style.setProperty(c.v, w + 'px'); localStorage.setItem(KEY + c.id, String(w)); place();
  }

  function start() {
    const st = document.createElement('style'); st.id = 'lbSplitCss'; st.textContent = css; document.head.appendChild(st);
    COLS.forEach(c => {
      const h = handle(c.id, 'c');
      h.addEventListener('pointerdown', e => dragCol(c, e));
      h.addEventListener('dblclick', () => { localStorage.removeItem(KEY + c.id); apply(); place(); });
      h.addEventListener('keydown', e => keyCol(c, e));
    });
    ROWS.forEach(rw => {
      const h = handle(rw.id, 'r');
      h.addEventListener('pointerdown', e => dragRow(rw, e));
      h.addEventListener('dblclick', () => { localStorage.removeItem(KEY + rw.id); const t = rw.ta(); if (t) { t.style.height = rw.def ? rw.def + 'px' : ''; delete t.dataset.lbH; } place(); });
    });
    apply(); place();
    window.addEventListener('resize', place);
    document.addEventListener('scroll', place, true);
    document.addEventListener('click', () => setTimeout(() => { apply(); place(); }, 60), true);       // page switches, panels opening
    setInterval(() => { apply(); place(); }, 700);                                                       // late-drawn pages, fonts
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
