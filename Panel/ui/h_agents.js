/* Local-Brain little agents (h_agents.js): original "soft voxel" bot mascots, drawn as SVG in code.
   window.LBBots.svg(kind, size, opts) -> svg markup.  window.LBBots.forChoice(value, text) -> kind for a chat choice.
   Kinds: local gemini auto escalate switchyard nvidia openrouter groq cerebras google claude deepseek node helper coder lore checker
   Every bot: rounded voxel head in its colour, dark visor, cyan eyes that blink, its own topper. Busy bots get a pulsing topper. */
(function () {
  const C = {   // body colour, eye style, topper
    local: ['#FF9900', 'round', 'brain'], gemini: ['#99CCFF', 'wide', 'gem'], auto: ['#CC99CC', 'round', 'gear'],
    escalate: ['#FFCC99', 'happy', 'arrow'], switchyard: ['#9999FF', 'line', 'switch'], nvidia: ['#33CC66', 'wide', 'bolt'],
    openrouter: ['#99CCFF', 'round', 'orbit'], groq: ['#FF9966', 'line', 'speed'], cerebras: ['#CC99CC', 'wide', 'chip'],
    google: ['#88AAEE', 'happy', 'spark'], claude: ['#FFCC99', 'round', 'cloud'], deepseek: ['#9999FF', 'wide', 'lens'],
    node: ['#CC99CC', 'round', 'monitor'], helper: ['#FF2BD6', 'wide', 'hand'], coder: ['#99CCFF', 'line', 'brackets'],
    lore: ['#FFCC99', 'happy', 'book'], checker: ['#33CC66', 'round', 'tick']
  };
  const shade = (hex, f) => { const n = parseInt(hex.slice(1), 16); let r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    r = Math.round(r * f); g = Math.round(g * f); b = Math.round(b * f); return '#' + ((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1); };

  function topper(t, col, dark) {
    const o = `class="tp"`;
    switch (t) {
      case 'brain': return `<g ${o}><path d="M24 9c0-4 4-6 8-5 4-1 8 1 8 5 3 1 4 4 2 6H22c-2-2-1-5 2-6z" fill="#FF7FC8" stroke="${dark}" stroke-width="1.5"/><path d="M32 4v10M27 7c1 2 1 4 0 6M37 7c-1 2-1 4 0 6" stroke="${dark}" stroke-width="1.2" fill="none"/></g>`;
      case 'gem': return `<g ${o}><path d="M26 6h12l4 4-10 9-10-9z" fill="#00E5FF" stroke="${dark}" stroke-width="1.5"/><path d="M22 10h20M29 6l3 13 3-13" stroke="${dark}" stroke-width="1" fill="none"/></g>`;
      case 'gear': return `<g ${o}><circle cx="32" cy="9" r="5.5" fill="${col}" stroke="${dark}" stroke-width="1.5"/><circle cx="32" cy="9" r="2" fill="${dark}"/>${[0, 60, 120, 180, 240, 300].map(a => `<rect x="31" y="1.5" width="2" height="3" fill="${dark}" transform="rotate(${a} 32 9)"/>`).join('')}</g>`;
      case 'arrow': return `<g ${o}><path d="M32 2l7 8h-4v6h-6v-6h-4z" fill="#FFCC99" stroke="${dark}" stroke-width="1.5" stroke-linejoin="round"/></g>`;
      case 'switch': return `<g ${o}><path d="M24 7h12l-3-3M40 12H28l3 3" stroke="${col}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>`;
      case 'bolt': return `<g ${o}><path d="M34 1l-9 11h6l-3 8 10-12h-6z" fill="#FFE14D" stroke="${dark}" stroke-width="1.4" stroke-linejoin="round"/></g>`;
      case 'orbit': return `<g ${o}><ellipse cx="32" cy="9" rx="9" ry="3.5" fill="none" stroke="${col}" stroke-width="2"/><circle cx="32" cy="9" r="3.2" fill="#00E5FF" stroke="${dark}" stroke-width="1.2"/></g>`;
      case 'speed': return `<g ${o}><path d="M22 5h10M19 9h14M24 13h8" stroke="${col}" stroke-width="2.2" stroke-linecap="round"/><circle cx="38" cy="9" r="3.5" fill="#FF9966" stroke="${dark}" stroke-width="1.4"/></g>`;
      case 'chip': return `<g ${o}><rect x="26" y="4" width="12" height="10" rx="2" fill="${col}" stroke="${dark}" stroke-width="1"/><rect x="29" y="7" width="6" height="4" rx="1" fill="${dark}"/>${[28, 32, 36].map(x => `<rect x="${x - .7}" y="1.5" width="1.4" height="2.5" fill="${col}"/>`).join('')}</g>`;
      case 'spark': return `<g ${o}><path d="M32 1l2.2 5.8L40 9l-5.8 2.2L32 17l-2.2-5.8L24 9l5.8-2.2z" fill="#FFF3B0" stroke="${dark}" stroke-width="1.3" stroke-linejoin="round"/></g>`;
      case 'cloud': return `<g ${o}><path d="M25 14a4 4 0 0 1 1-8 5 5 0 0 1 9-1 4 4 0 0 1 4 6 3 3 0 0 1-1 3z" fill="#FFFFFF" stroke="${dark}" stroke-width="1.5" stroke-linejoin="round"/></g>`;
      case 'lens': return `<g ${o}><circle cx="30" cy="8" r="5" fill="#B9F3FF" stroke="${dark}" stroke-width="2"/><path d="M34 12l5 4" stroke="${col}" stroke-width="2.6" stroke-linecap="round"/></g>`;
      case 'monitor': return `<g ${o}><rect x="24" y="2" width="16" height="11" rx="2" fill="${col}" stroke="${dark}" stroke-width="1"/><rect x="26" y="4" width="12" height="7" rx="1" fill="#33CC66"/><path d="M30 15h4" stroke="${col}" stroke-width="2"/></g>`;
      case 'hand': return `<g ${o}><path d="M27 15V7a1.6 1.6 0 0 1 3.2 0v4V4.5a1.6 1.6 0 0 1 3.2 0V11V6a1.6 1.6 0 0 1 3.2 0v6.5a5 5 0 0 1-5 4.5h-1.5a4 4 0 0 1-3.1-1.5z" fill="#FFCC99" stroke="${dark}" stroke-width="1.3" stroke-linejoin="round"/></g>`;
      case 'brackets': return `<g ${o}><path d="M27 3l-4 6 4 6M37 3l4 6-4 6M34 3l-4 12" stroke="${col}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>`;
      case 'book': return `<g ${o}><path d="M23 5c3-1 6-1 9 1 3-2 6-2 9-1v10c-3-1-6-1-9 1-3-2-6-2-9-1z" fill="#FFFFFF" stroke="${dark}" stroke-width="1.4" stroke-linejoin="round"/><path d="M32 6v10" stroke="${dark}" stroke-width="1.2"/></g>`;
      case 'tick': return `<g ${o}><circle cx="32" cy="9" r="6.5" fill="#33CC66" stroke="${dark}" stroke-width="1.5"/><path d="M28.5 9l2.5 2.5 4.5-5" stroke="${dark}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>`;
    }
    return '';
  }
  function eyes(t) {
    const g = '#00E5FF';
    switch (t) {
      case 'wide': return `<rect x="20" y="31" width="9" height="8" rx="2.5" fill="${g}"/><rect x="35" y="31" width="9" height="8" rx="2.5" fill="${g}"/>`;
      case 'happy': return `<path d="M20 37q4.5-6 9 0M35 37q4.5-6 9 0" stroke="${g}" stroke-width="3" fill="none" stroke-linecap="round"/>`;
      case 'line': return `<rect x="19" y="33" width="26" height="4" rx="2" fill="${g}"/>`;
      default: return `<circle cx="25" cy="35" r="4.2" fill="${g}"/><circle cx="39" cy="35" r="4.2" fill="${g}"/><circle cx="26.4" cy="33.6" r="1.2" fill="#fff"/><circle cx="40.4" cy="33.6" r="1.2" fill="#fff"/>`;
    }
  }
  let uid = 0;
  function svg(kind, size, opts) {
    opts = opts || {}; const k = C[kind] ? kind : 'local'; const [col0, eye, top] = C[k]; const col = opts.color || col0;
    const dark = '#0B0A10', lo = shade(col, .72), hi = shade(col, 1.12 > 1 ? 1 : 1); const id = 'lbb' + (++uid);
    return `<svg class="lbBot${opts.busy ? ' busy' : ''}" width="${size || 40}" height="${size || 40}" viewBox="0 0 64 64" role="img" aria-label="${opts.label || k + ' agent'}">
      <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}"/><stop offset="1" stop-color="${lo}"/></linearGradient></defs>
      <line x1="32" y1="16" x2="32" y2="12" stroke="${lo}" stroke-width="2.2"/>
      ${topper(top, col, dark)}
      <rect x="3" y="27" width="7" height="14" rx="3" fill="${lo}" stroke="${dark}" stroke-width="1.6"/><rect x="54" y="27" width="7" height="14" rx="3" fill="${lo}" stroke="${dark}" stroke-width="1.6"/>
      <rect x="8" y="15" width="48" height="42" rx="12" fill="url(#${id})" stroke="${dark}" stroke-width="2"/>
      <rect x="13" y="18" width="20" height="4" rx="2" fill="#fff" opacity=".35"/>
      <rect x="14" y="26" width="36" height="20" rx="8" fill="${dark}"/>
      <g class="ey">${eyes(eye)}</g>
      <rect x="27" y="50" width="10" height="3" rx="1.5" fill="${dark}" opacity=".55"/>
    </svg>`;
  }
  const NODEC = ['#CC99CC', '#99CCFF', '#9999FF', '#FFCC99', '#33CC66', '#FF9966'];
  function forChoice(v) { if (C[v]) return {kind: v}; if (/^node:/.test(v)) { let h = 0; for (const ch of v) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return {kind: 'node', color: NODEC[h % NODEC.length]}; } return {kind: 'local'}; }
  window.LBBots = {svg, forChoice, kinds: Object.keys(C)};
  if (!document.getElementById('lbBotCss')) {
    const st = document.createElement('style'); st.id = 'lbBotCss';
    st.textContent = `.lbBot .ey{transform-box:fill-box;transform-origin:center;animation:lbBlink 5.5s infinite}
      .lbBot:hover .ey{animation-duration:.9s}
      .lbBot.busy .tp{transform-box:fill-box;transform-origin:center bottom;animation:lbBob .9s ease-in-out infinite}
      @keyframes lbBlink{0%,93%,100%{transform:scaleY(1)}95%{transform:scaleY(.1)}}
      @keyframes lbBob{0%,100%{transform:translateY(0)}50%{transform:translateY(-2px)}}
      @media (prefers-reduced-motion: reduce){.lbBot .ey,.lbBot.busy .tp{animation:none}}`;
    document.head.appendChild(st);
  }
})();
