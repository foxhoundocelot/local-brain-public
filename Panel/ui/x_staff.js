// x_staff.js - TALK > Staff (parts\94s_staff.py, Dec 8 2026). Digital employees as a friendly layer over agents, Board Room seats,
// skills and pipelines. Sub-tabs: Team, Inbox, Board Room (meetings), Chat (1:1), Hire. Plain words everywhere; "Show tech names"
// puts the real ids (agent, seat, node, room) beside them. Every badge and report carries an AI tag and the brain.
// Everything drawn from data goes through esc(); buttons carry data-act / data-id and one click handler reads them (no inline
// handlers are ever built from text).
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = n => esc(Number(n) || 0);
  const col = c => /^#[0-9a-fA-F]{6}$/.test(String(c || '')) ? c : '#c9cde0';
  const safeUrl = u => /^\/api\/x\/(staff|room)\/file\?[A-Za-z0-9=&%:._-]*$/.test(String(u || '')) ? u : '';
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); else if (bad) console.warn(m); };
  const put = (el, html) => { if (el && el._h !== html) { el._h = html; el.innerHTML = html; } };      // redraw only on a change
  const isOn = () => { const w = $e('stWrap'); return !!w && w.offsetParent !== null; };
  const today = () => { const d = new Date(), p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };
  const when = s => { s = String(s || ''); return !s ? '' : s.startsWith(today()) ? s.slice(11, 16) : s.slice(5, 16); };
  const dur = s => { s = Number(s) || 0; const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? h + ' h ' + m + ' m' : m ? m + ' m' : s + ' s'; };
  const PILL = {working: 'w', needs: 'n', idle: 'i', waiting: 'd', break: 'b', off: 'b', out: 'b'};
  const STEPS = ['Name', 'Job', 'Brain', 'Skills', 'Desk and hours', 'Reports to', 'Review'];
  const FIELD_STEP = {name: 1, job: 2, brain: 3, skills: 4, desk: 5, hours: 5, dept: 6, reports_to: 6, permissions: 6};
  let tab = 'team', tech = false, T = null, OPT = null, busy = false;
  let W = null;                                              // the hire wizard's answers (nothing is sent until Hire)
  let box = {folder: 'inbox', key: '', items: [], rep: null, mode: ''};
  let chat = {id: '', last: 0, lines: [], data: null};
  let meet = {room: '', last: 0, lines: [], data: null, list: null, to: null};
  let dlg = null;

  async function get(q) {
    const r = await fetch('/api/x/staff?' + new URLSearchParams(q));
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status)); return j;
  }
  async function post(body, quiet) {
    try {
      const r = await fetch('/api/x/staff', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || ('error ' + r.status));
      if (j.message && !quiet) say(j.message); return j;
    } catch (e) { say(e.message, true); return null; }
  }

  const CSS = `
  section#staff{max-width:none}
  #stWrap{--stOr:#f5a04a;--stLi:#b79cf0;--stBl:#6fb1ff;--stRd:#ff6b6b;--stGn:#6fd3a0;--stCard:var(--panel,#171a25);--stCard2:var(--panel2,#1b1f2d);--stLine:var(--line,#262a3a);--stText:var(--text,#e6e8f0);--stDim:var(--dim,#8d93a8);color:var(--stText);font-size:14px;line-height:1.4}
  #stWrap *{box-sizing:border-box}
  #stWrap .stGrid{display:grid;grid-template-columns:200px minmax(0,1fr);gap:14px;min-height:calc(100vh - 150px)}
  #stWrap .stRail{display:flex;flex-direction:column;gap:6px}
  #stWrap .stRail button{display:flex;align-items:center;justify-content:space-between;height:42px;padding:0 16px;border-radius:21px;border:0;background:var(--stCard2);color:var(--stText);font-weight:600;font-size:14px;cursor:pointer;text-align:left}
  #stWrap .stRail button.on{background:var(--stOr);color:#1a1206}
  #stWrap .stRail button.hire{background:transparent;border:2px dashed var(--stBl);color:var(--stBl);margin-top:12px}
  #stWrap .stRail button.hire.on{background:var(--stBl);color:#0d1420;border-style:solid}
  #stWrap .stBadge{min-width:22px;height:22px;border-radius:11px;background:var(--stRd);color:#fff;font-size:12px;font-weight:700;display:inline-flex;align-items:center;justify-content:center;padding:0 6px}
  #stWrap .stFoot{margin-top:auto;font-size:11.5px;color:var(--stDim);line-height:1.45;padding:12px;border-radius:12px;border:1px solid var(--stLine);background:var(--stCard)}
  #stWrap .stFoot b{display:block;color:var(--stText)}
  #stWrap .stTop{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
  #stWrap .stTop h1{font-size:24px;font-weight:600;margin:0}
  #stWrap .stSub{color:var(--stDim);font-size:13px}
  #stWrap .stTog{margin-left:auto;display:flex;align-items:center;gap:8px;color:var(--stDim);font-size:12px;cursor:pointer;user-select:none}
  #stWrap .stSw{width:34px;height:18px;border-radius:9px;background:var(--stCard2);border:1px solid var(--stLine);position:relative;display:inline-block}
  #stWrap .stSw:after{content:"";position:absolute;left:2px;top:1px;width:14px;height:14px;border-radius:7px;background:var(--stDim);transition:left .15s}
  #stWrap.tech .stSw{background:var(--stLi)} #stWrap.tech .stSw:after{left:16px;background:#1b1430}
  #stWrap .stTech{display:none;font:11px/1.4 ui-monospace,Consolas,monospace;color:var(--stDim);overflow-wrap:anywhere}
  #stWrap.tech .stTech{display:block} #stWrap.tech span.stTech{display:inline}
  #stWrap .stChips{display:flex;gap:8px;margin:10px 0 12px;flex-wrap:wrap}
  #stWrap .stChip{padding:5px 14px;border-radius:14px;font-size:12px;font-weight:600;background:var(--stCard2);color:var(--stDim)}
  #stWrap .stChip b{margin-right:4px;color:var(--stText)}
  #stWrap .stChip.w b{color:var(--stOr)} #stWrap .stChip.n b{color:var(--stRd)} #stWrap .stChip.i b{color:var(--stBl)} #stWrap .stChip.d b{color:var(--stLi)}
  #stWrap .stDept{font-size:11.5px;letter-spacing:1.6px;color:var(--stDim);font-weight:700;margin:14px 0 8px;display:flex;align-items:center;gap:10px;text-transform:uppercase}
  #stWrap .stDept:after{content:"";flex:1;height:1px;background:var(--stLine)}
  #stWrap .stCards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
  #stWrap .stCard{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:14px 14px 10px;min-width:0;min-height:226px;display:flex;flex-direction:column}
  #stWrap .stCard.head{border-top:3px solid var(--stLi)}
  #stWrap .stCard.needs{border-color:#7a3a3a}
  #stWrap .stCard.dim{opacity:.66}
  #stWrap .stCard.add{border:2px dashed var(--stLine);background:transparent;align-items:center;justify-content:center;color:var(--stBl);gap:6px;font-weight:600;cursor:pointer;font-size:14px}
  #stWrap .stCard.add .plus{width:46px;height:46px;border-radius:23px;border:2px solid var(--stBl);display:flex;align-items:center;justify-content:center;font-size:26px;line-height:1}
  #stWrap .stCard.add small{color:var(--stDim);font-weight:400}
  #stWrap .stHd{margin-bottom:8px;font-size:10px;font-weight:700;letter-spacing:1px;color:var(--stLi);text-transform:uppercase}
  #stWrap .stRow{display:flex;gap:12px;align-items:center;min-width:0}
  #stWrap .stAv{width:50px;height:50px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:18px;color:#11131b;flex:none}
  #stWrap .stOrg{display:flex;flex-direction:column;align-items:center;gap:14px} #stWrap .stOrgYou{border:2px solid var(--stOr);border-radius:12px;padding:8px 18px;text-align:center}
  #stWrap .stOrgDepts{display:flex;flex-wrap:wrap;gap:12px;justify-content:center} #stWrap .stOrgD{border:1px solid var(--stLine,#333);border-top:4px solid var(--c,#b79cf0);border-radius:10px;padding:10px;min-width:200px;background:var(--stCard)}
  #stWrap .stOrgDn{font-weight:700;margin-bottom:8px} #stWrap .stOrgP{display:flex;gap:8px;align-items:center;margin:6px 0} #stWrap .stOrgP.head{padding-bottom:6px;border-bottom:1px dashed var(--stLine,#333)}
  #stWrap .stTblW{overflow-x:auto} #stWrap .stTbl{border-collapse:collapse;width:100%;font-size:13px} #stWrap .stTbl th,#stWrap .stTbl td{border-bottom:1px solid var(--stLine,#333);padding:6px 8px;text-align:left}
  #stWrap .stAv.pic{overflow:hidden;padding:0} #stWrap .stAv.pic img{width:100%;height:100%;display:block;border-radius:50%}
  #stWrap .stMsg .stAv{width:30px;height:30px;font-size:11px;display:inline-flex;vertical-align:middle;margin-right:6px}
  #stWrap .stAv.sm{width:28px;height:28px;font-size:11px} #stWrap .stAv.lg{width:96px;height:96px;font-size:34px}
  #stWrap .stNm{font-size:16.5px;font-weight:600;display:flex;align-items:center;gap:7px;min-width:0;overflow-wrap:anywhere}
  #stWrap .stAi{font-size:9.5px;font-weight:700;letter-spacing:.8px;padding:1px 6px;border-radius:6px;border:1px solid var(--stDim);color:var(--stDim);flex:none}
  #stWrap .stTi{color:var(--stDim);font-size:13px;overflow-wrap:anywhere}
  #stWrap .stKv{margin-top:12px;font-size:12.5px;color:var(--stDim);display:grid;grid-template-columns:48px 1fr;row-gap:2px}
  #stWrap .stKv b{color:var(--stText);font-weight:500;overflow-wrap:anywhere}
  #stWrap .stSt{margin-top:auto;padding-top:10px;display:flex;flex-direction:column;align-items:flex-start;gap:6px;font-size:12.5px;min-width:0}
  #stWrap .stSt .t{max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #stWrap .stPill{padding:3px 11px;border-radius:11px;font-size:11px;font-weight:700;letter-spacing:.5px;color:#12131a;text-transform:uppercase;flex:none}
  #stWrap .stPill.w{background:var(--stOr)} #stWrap .stPill.i{background:var(--stBl)} #stWrap .stPill.n{background:var(--stRd);color:#fff} #stWrap .stPill.b{background:#3a3f55;color:#c2c6d6} #stWrap .stPill.d{background:var(--stLi)}
  #stWrap .stWarn{font-size:11.5px;color:var(--stOr);margin-top:4px}
  #stWrap .stActs{display:flex;gap:4px;flex-wrap:wrap;margin-top:8px;border-top:1px solid var(--stLine);padding-top:8px}
  #stWrap .stLink{background:none;border:0;color:var(--stBl);font:inherit;font-size:12.5px;font-weight:600;cursor:pointer;padding:2px 6px;border-radius:6px}
  #stWrap .stLink:hover{background:var(--stCard2)}
  #stWrap .stBtn{padding:6px 16px;border-radius:15px;font-size:12.5px;font-weight:700;background:var(--stCard2);color:var(--stText);border:1px solid var(--stLine);cursor:pointer}
  #stWrap .stBtn.go{background:var(--stOr);color:#1a1206;border-color:var(--stOr)} #stWrap .stBtn.ghost{background:transparent}
  #stWrap .stBtn.bad{border-color:var(--stRd);color:var(--stRd);background:transparent}
  #stWrap .stBtn:disabled{opacity:.5;cursor:default}
  #stWrap .stBtns{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap;align-items:center}
  #stWrap .stCons{display:flex;gap:8px;flex-wrap:wrap}
  #stWrap .stCon{padding:7px 14px;border-radius:16px;background:var(--stCard2);font-size:12.5px;display:flex;gap:8px;align-items:center}
  #stWrap .stCon i{color:var(--stDim);font-style:normal}
  #stWrap .stDay{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:14px 20px;display:flex;gap:34px;flex-wrap:wrap;align-items:center}
  #stWrap .stDay b{display:block;font-size:22px;font-weight:600} #stWrap .stDay span{font-size:12.5px;color:var(--stDim)}
  #stWrap .stTwo{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:14px;align-items:start}
  #stWrap .stSide{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:14px;display:flex;flex-direction:column;gap:10px;min-width:0}
  #stWrap .stSide h2{font-size:16px;font-weight:600;margin:0;display:flex;align-items:center;gap:8px}
  #stWrap .stMail{background:var(--stCard);border:1px solid var(--stLine);border-radius:14px;padding:10px 12px;cursor:pointer;min-width:0;display:block;width:100%;text-align:left;color:inherit;font:inherit}
  #stWrap .stMail.sig{border-color:#7a3a3a;box-shadow:inset 3px 0 0 var(--stRd)}
  #stWrap .stMail.cur{outline:2px solid var(--stOr)}
  #stWrap .stMail.unread .stSj{font-weight:700} #stWrap .stMail.read{opacity:.8}
  #stWrap .stMh{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--stDim);min-width:0}
  #stWrap .stMh b{color:var(--stText)} #stWrap .stMh .tm{margin-left:auto;font-size:11.5px;flex:none}
  #stWrap .stSj{font-weight:600;font-size:14px;margin:6px 0 3px;overflow-wrap:anywhere}
  #stWrap .stPv{font-size:12.5px;color:var(--stDim);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
  #stWrap .stTag{font-size:10.5px;font-weight:700;padding:2px 9px;border-radius:9px;background:var(--stRd);color:#fff;letter-spacing:.4px;text-transform:uppercase;display:inline-block}
  #stWrap .stStage{font-size:10.5px;font-weight:700;padding:2px 9px;border-radius:9px;border:1px solid var(--stLine);color:var(--stDim);display:inline-block}
  #stWrap .stStage.ready,#stWrap .stStage.signed{color:var(--stGn);border-color:var(--stGn)} #stWrap .stStage.incomplete,#stWrap .stStage.sent_back,#stWrap .stStage.failed{color:var(--stRd);border-color:var(--stRd)}
  #stWrap .stStage.no_head,#stWrap .stStage.head,#stWrap .stStage.unclear{color:var(--stOr);border-color:var(--stOr)} #stWrap .stStage.dispute{color:var(--stRd);border-color:var(--stRd)}
  #stWrap .stFolders{display:flex;gap:6px;margin:10px 0;flex-wrap:wrap}
  #stWrap .stFolders button{padding:5px 14px;border-radius:14px;border:0;font:inherit;font-size:12.5px;font-weight:600;background:var(--stCard2);color:var(--stDim);cursor:pointer}
  #stWrap .stFolders button.on{background:var(--stLi);color:#1b1430}
  #stWrap .stBox{display:grid;grid-template-columns:minmax(260px,380px) minmax(0,1fr);gap:14px;align-items:start}
  #stWrap .stList{display:flex;flex-direction:column;gap:8px;max-height:calc(100vh - 260px);overflow-y:auto;padding:2px}
  #stWrap .stRead{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:16px 18px;min-width:0}
  #stWrap .stBody{white-space:pre-wrap;overflow-wrap:anywhere;margin:10px 0;line-height:1.5}
  #stWrap .stAtt{margin-top:9px;border-radius:10px;background:rgba(0,0,0,.25);border:1px solid var(--stLine);padding:9px 10px;min-width:0}
  #stWrap .stAtt .cap{font-size:10.5px;color:var(--stDim);letter-spacing:.6px;margin-bottom:5px;display:flex;justify-content:space-between;gap:8px;text-transform:uppercase}
  #stWrap .stAtt pre{font:11.5px/1.5 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:0;max-height:260px;overflow:auto}
  #stWrap .stAtt table{border-collapse:collapse;font-size:12.5px;width:100%} #stWrap .stAtt th,#stWrap .stAtt td{border-bottom:1px solid var(--stLine);padding:3px 8px;text-align:left} #stWrap .stAtt th{color:var(--stDim);font-weight:600}
  #stWrap .stAtt img{max-width:100%;max-height:320px;border-radius:6px;display:block}
  #stWrap .stAtt blockquote{margin:0;padding-left:10px;border-left:3px solid var(--stLine);white-space:pre-wrap;font-size:12.5px}
  #stWrap .stBars{display:flex;align-items:flex-end;gap:8px;height:110px;padding-top:14px}
  #stWrap .stBar{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;font-size:10.5px;color:var(--stDim)}
  #stWrap .stBar i{display:block;width:100%;max-width:38px;background:var(--stBl);border-radius:4px 4px 0 0;min-height:2px}
  #stWrap .stBar span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
  #stWrap .stRungs{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}
  #stWrap .stRung{flex:1;min-width:150px;border:1px solid var(--stLine);border-radius:10px;padding:8px 10px;font-size:12px}
  #stWrap .stRung b{display:block;font-size:10.5px;letter-spacing:.8px;text-transform:uppercase;color:var(--stDim)} #stWrap .stRung.ok{border-color:var(--stGn)} #stWrap .stRung.ok b{color:var(--stGn)}
  #stWrap .stTrail{list-style:none;margin:8px 0 0;padding:0;border-left:2px solid var(--stLine)}
  #stWrap .stTrail li{position:relative;padding:0 0 10px 14px;font-size:12.5px}
  #stWrap .stTrail li:before{content:"";position:absolute;left:-5px;top:5px;width:8px;height:8px;border-radius:4px;background:var(--stLi)}
  #stWrap .stTrail .d{color:var(--stDim);overflow-wrap:anywhere}
  #stWrap .stH3{font-size:11.5px;letter-spacing:1.4px;color:var(--stDim);font-weight:700;text-transform:uppercase;margin:16px 0 6px}
  #stWrap .stRaw{font:11.5px/1.45 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto;background:rgba(0,0,0,.3);border:1px solid var(--stLine);border-radius:8px;padding:8px;margin-top:6px}
  #stWrap input[type=text],#stWrap textarea,#stWrap select{width:100%;background:var(--stCard2);border:1px solid var(--stLine);border-radius:8px;padding:7px 10px;color:var(--stText);font:inherit}
  #stWrap textarea{resize:vertical;min-height:70px}
  #stWrap label.stF{display:block;font-size:12.5px;color:var(--stDim);margin-top:10px} #stWrap label.stF>*{margin-top:4px}
  #stWrap label.stCk{display:flex;gap:8px;align-items:flex-start;font-size:13px;margin-top:6px;cursor:pointer}
  #stWrap .stErr{color:var(--stRd);font-size:12.5px;margin-top:8px}
  #stWrap .stNote{color:var(--stDim);font-size:12.5px}
  #stWrap .stWiz{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:22px;align-items:start}
  #stWrap .stSteps{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 22px}
  #stWrap .stStep{padding:5px 13px;border-radius:14px;font-size:12px;font-weight:600;background:var(--stCard2);color:var(--stDim);border:0;font-family:inherit;cursor:pointer}
  #stWrap .stStep.on{background:var(--stOr);color:#1a1206} #stWrap .stStep.done{color:var(--stGn)}
  #stWrap .stQ{font-size:22px;font-weight:600;margin:0 0 6px} #stWrap .stQs{color:var(--stDim);margin:0 0 14px}
  #stWrap .stPick{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
  #stWrap .stOpt{background:var(--stCard);border:2px solid var(--stLine);border-radius:16px;padding:16px 18px;cursor:pointer;text-align:left;color:inherit;font:inherit;display:block;width:100%}
  #stWrap .stOpt.on{border-color:var(--stOr)} #stWrap .stOpt.off{opacity:.6}
  #stWrap .stOpt h4{margin:0 0 6px;font-size:16px;font-weight:600;display:flex;gap:10px;align-items:center}
  #stWrap .stOpt p{margin:0;color:var(--stDim);font-size:13px}
  #stWrap .stRec{display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.8px;padding:2px 9px;border-radius:9px;background:var(--stLi);color:#1b1430;margin-bottom:8px;text-transform:uppercase}
  #stWrap .stTags{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
  #stWrap .stTg{font-size:11.5px;font-weight:600;padding:3px 10px;border-radius:10px;background:var(--stCard2)} #stWrap .stTg.ok{color:var(--stGn)} #stWrap .stTg.warn{color:var(--stOr)}
  #stWrap .stDot{width:22px;height:22px;border-radius:50%;flex:none;display:inline-block}
  #stWrap .stSwatch{width:34px;height:34px;border-radius:50%;border:3px solid transparent;cursor:pointer;padding:0} #stWrap .stSwatch.on{border-color:var(--stText)}
  #stWrap .stPrev{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:22px;text-align:center}
  #stWrap .stPrev .stAv{margin:0 auto 12px} #stWrap .stPrev .stNm{justify-content:center;font-size:20px}
  #stWrap .stPrev .stKv{grid-template-columns:96px 1fr;text-align:left;border-top:1px solid var(--stLine);padding-top:12px;margin-top:16px;row-gap:6px}
  #stWrap .stPlain{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:14px 16px;margin-top:12px;font-size:13px;color:var(--stDim)} #stWrap .stPlain b{color:var(--stText)}
  #stWrap .stChat{display:grid;grid-template-columns:220px minmax(0,1fr) 300px;gap:14px;align-items:start}
  #stWrap .stPeople{display:flex;flex-direction:column;gap:6px}
  #stWrap .stPerson{display:flex;gap:10px;align-items:center;padding:8px 10px;border-radius:12px;background:var(--stCard);border:1px solid var(--stLine);cursor:pointer;text-align:left;color:inherit;font:inherit;width:100%;min-width:0}
  #stWrap .stPerson.cur{border-color:var(--stOr)} #stWrap .stPerson small{display:block;color:var(--stDim);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #stWrap .stLog{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:14px;height:calc(100vh - 380px);min-height:260px;overflow-y:auto;display:flex;flex-direction:column;gap:10px}
  #stWrap .stMsg{max-width:92%;border-left:3px solid var(--c,#888);padding:2px 0 2px 10px}
  #stWrap .stMsg.me{align-self:flex-end;border-left:0;border-right:3px solid var(--stOr);padding:2px 10px 2px 0}
  #stWrap .stMsg .who{font-size:12px;font-weight:600;color:var(--c,#aaa)} #stWrap .stMsg .who small{font-weight:400;color:var(--stDim)}
  #stWrap .stMsg .txt{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}
  #stWrap .stMsg.note{align-self:center;border:0;font-size:12px;color:var(--stDim);text-align:center;max-width:80%}
  #stWrap .stSend{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:end;margin-top:10px}
  #stWrap .stAsk{border:1px solid var(--stRd);border-radius:12px;padding:10px 12px;margin-top:10px;background:rgba(255,107,107,.06)}
  #stWrap .stAsk code{display:block;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.4 ui-monospace,Consolas,monospace;margin:6px 0;max-height:140px;overflow:auto}
  #stWrap .stTiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
  #stWrap .stTile{background:var(--stCard);border:2px solid var(--stLine);border-radius:14px;padding:14px 10px;text-align:center;min-width:0;position:relative}
  #stWrap .stTile.speaking{border-color:var(--stOr);box-shadow:0 0 0 3px rgba(245,160,74,.25)} #stWrap .stTile.next{border-color:var(--stLi)} #stWrap .stTile.out{opacity:.6}
  #stWrap .stTile .stAv{margin:0 auto 8px;width:64px;height:64px;font-size:22px} #stWrap .stTile .stNm{justify-content:center;font-size:15px}
  #stWrap .stTile .lead{position:absolute;top:8px;left:10px;font-size:9.5px;font-weight:700;letter-spacing:.8px;color:var(--stLi)}
  #stWrap .stTile .turn{font-size:11px;font-weight:700;margin-top:6px;min-height:15px;color:var(--stOr);text-transform:uppercase;letter-spacing:.5px}
  #stWrap .stMeet{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:14px;align-items:start}
  #stWrap .stOver{position:fixed;inset:0;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;z-index:50;padding:20px}
  #stWrap .stDlg{background:var(--stCard);border:1px solid var(--stLine);border-radius:16px;padding:20px 22px;width:min(560px,100%);max-height:90vh;overflow-y:auto}
  #stWrap .stDlg h3{margin:0 0 4px;font-size:18px}
  @media (max-width:1100px){#stWrap .stTwo,#stWrap .stWiz,#stWrap .stMeet,#stWrap .stBox{grid-template-columns:minmax(0,1fr)} #stWrap .stChat{grid-template-columns:minmax(0,1fr)}}
  @media (max-width:760px){#stWrap .stGrid{grid-template-columns:minmax(0,1fr)} #stWrap .stRail{flex-direction:row;flex-wrap:wrap} #stWrap .stFoot{display:none}}`;

  // ---------------------------------------------------------------- small pieces
  const av = (p, size) => p.pic ? `<span class="stAv pic ${size || ''}" style="background:${col(p.colour)}"><img src="${esc(p.pic)}" alt="" loading="lazy"></span>`
    : `<span class="stAv ${size || ''}" style="background:${col(p.colour)}">${esc(p.av || '?')}</span>`;
  // Dec 8: their voice. Kokoro on this PC when it has it, else the browser's own voice with their pitch and speed. Only when asked.
  let voiceAudio = null;
  async function speak(id, text) {
    if (!text) return;
    try { if (voiceAudio) voiceAudio.pause(); if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) {}
    const r = await post({action: 'speak', id, text}, true); if (!r) return;
    if (r.type && r.data) { voiceAudio = new Audio('data:' + r.type + ';base64,' + r.data); voiceAudio.play().catch(() => {}); return; }
    if (!window.speechSynthesis || !r.browser) { say('This browser cannot read aloud.', true); return; }
    const u = new SpeechSynthesisUtterance(String(text).replace(/```[\s\S]*?```/g, ' (code left out) ').slice(0, 600));
    u.pitch = r.browser.pitch || 1; u.rate = r.browser.rate || 1;
    const vs = speechSynthesis.getVoices().filter(v => /^en/i.test(v.lang));
    const want = r.browser.hint === 'feminine' ? /female|woman|zira|aria|jenny|samantha|susan|hazel|libby|sonia/i : r.browser.hint === 'masculine' ? /male|man|david|guy|mark|daniel|george|ryan|eric/i : null;
    u.voice = (want && vs.find(v => want.test(v.name) && !(r.browser.hint === 'masculine' && /female/i.test(v.name)))) || vs[0] || null;
    speechSynthesis.speak(u);
  }
  const ai = '<span class="stAi" title="This is an AI helper, not a person">AI</span>';
  const techLine = t => t ? `<span class="stTech">${esc(t)}</span>` : '';
  const pcls = code => PILL[code] || 'b';                  // a fixed class name, never the data itself
  const pill = s => `<span class="stPill ${pcls(s.code)}">${esc(s.pill)}</span>`;
  const tags = b => `<div class="stTags">${(b.tags || []).map(t => `<span class="stTg ${t[1] === 'ok' ? 'ok' : t[1] === 'warn' ? 'warn' : ''}">${esc(t[0])}</span>`).join('')}${b.on ? '' : `<span class="stTg warn">Not available now: ${esc(b.why || 'off')}</span>`}</div>`;

  function attHtml(a) {
    if (a.type === 'code') return `<div class="stAtt"><div class="cap"><span>${esc(a.title || 'code')}</span><button class="stLink" data-act="copy">Copy</button></div><pre>${esc(a.text)}</pre></div>`;
    if (a.type === 'quote') return `<div class="stAtt"><div class="cap"><span>${esc(a.title || 'quote')}</span></div><blockquote>${esc(a.text)}</blockquote></div>`;
    if (a.type === 'image') { const u = safeUrl(a.url); return u ? `<div class="stAtt"><div class="cap"><span>picture · ${esc(a.title || '')}</span></div><img src="${esc(u)}" alt="${esc(a.title || 'attached picture')}"></div>` : ''; }
    if (a.type === 'table') {
      const head = a.head || [], rows = a.rows || [];
      let h = `<div class="stAtt"><div class="cap"><span>table · ${num(rows.length)} rows</span></div><table><thead><tr>${head.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
      if (a.chart) h += chartHtml(a);
      return h;
    }
    return '';
  }
  function chartHtml(a) {          // drawn here from the table's own numbers, so the chart can never disagree with them
    const lc = a.chart.label, vc = a.chart.value, rows = (a.rows || []).slice(0, 24);
    const vals = rows.map(r => Math.max(0, parseFloat(String(r[vc] ?? '').replace(',', '.')) || 0)), max = Math.max(...vals, 0) || 1;
    return `<div class="stAtt"><div class="cap"><span>chart · ${esc((a.head || [])[vc] || 'value')} per ${esc((a.head || [])[lc] || 'row')} (drawn from the table above)</span></div><div class="stBars">${rows.map((r, i) =>
      `<div class="stBar" title="${esc(r[lc])}: ${esc(r[vc])}"><span>${esc(r[vc])}</span><i style="height:${num(Math.round(vals[i] / max * 78))}%"></i><span>${esc(r[lc])}</span></div>`).join('')}</div></div>`;
  }
  function msgHtml(x) {
    if (x.kind === 'room') return `<div class="stMsg note">${esc(x.text)}</div>`;
    if (x.kind === 'you') return `<div class="stMsg me"><div class="who" style="--c:var(--stOr)">${esc(x.who)} <small>${esc(when(x.ts))}</small></div><div class="txt">${esc(x.text)}</div></div>`;
    const sub = x.kind === 'emp' ? `${esc(x.title || '')} · AI · speaking via ${esc(x.brain || '')}` : `AI seat · ${esc(x.brain || '')}`;
    return `<div class="stMsg" style="--c:${col(x.colour)}"><div class="who">${x.kind === 'emp' ? av({pic: x.pic, colour: x.colour, av: (x.who || '?').slice(0, 2)}) : ''}${esc(x.who)} ${ai}${x.kind === 'emp' ? ` <button class="stLink" data-act="speak_line" data-l="${num(x.id)}" title="Read aloud">&#128266;</button>` : ''} <small>${sub} · ${esc(when(x.ts))}${x.turn === 'minutes' ? ' · minutes' : ''}</small> ${techLine('seat ' + (x.seat || ''))}</div><div class="txt">${esc(x.text)}</div></div>`;
  }
  const mailHtml = (m, cur) => `<button class="stMail ${m.needs_sign ? 'sig' : ''} ${m.read ? 'read' : 'unread'} ${cur ? 'cur' : ''}" data-act="open" data-key="${esc(m.key)}">
      <div class="stMh">${av(m.from, 'sm')}<b>${esc(m.from.name)}</b> ${m.from.ai ? ai : ''}<span class="tm">${m.att ? '&#128206; ' + num(m.att) + ' · ' : ''}${esc(when(m.at))}</span></div>
      <div class="stSj">${esc(m.subject)}</div>
      <div>${m.needs_sign ? '<span class="stTag">Needs your signature</span> ' : ''}${m.stage && m.stage.label && !m.needs_sign ? `<span class="stStage ${esc(m.stage.code)}">${esc(m.stage.label)}${m.stage.redos ? ' · redo ' + num(m.stage.redos) : ''}</span>` : ''}</div>
      <div class="stPv">${esc(m.preview)}</div></button>`;

  // ---------------------------------------------------------------- Team
  function cardHtml(c) {
    const b = c.brain, s = c.status;
    return `<div class="stCard ${c.head_of ? 'head' : ''} ${s.code === 'needs' ? 'needs' : ''} ${['break', 'off', 'out'].includes(s.code) ? 'dim' : ''}">
      ${c.head_of ? `<div class="stHd">Head · ${esc(c.head_name)}</div>` : ''}
      <div class="stRow">${av(c)}<div style="min-width:0"><div class="stNm">${esc(c.name)} ${ai}</div><div class="stTi">${esc(c.title)}</div></div></div>
      <div class="stKv"><span>Brain</span><b>${esc(b.short)}${b.shared > 1 ? ' · shared, they take turns' : ''}${techLine(b.tech)}</b><span>Desk</span><b>${esc(c.desk.name)}${techLine('node ' + c.tech.node + ' · agent ' + c.tech.agent + ' · room ' + c.tech.room)}</b></div>
      ${(c.warnings || []).map(w => `<div class="stWarn">${esc(w.text)} <button class="stLink" data-act="${esc(w.fix)}" data-id="${esc(c.id)}">Fix</button></div>`).join('')}
      <div class="stSt">${pill(s)}<span class="t" title="${esc(s.line)}">${esc(s.line)}</span></div>
      <div class="stActs"><button class="stLink" data-act="chat" data-id="${esc(c.id)}">Chat</button><button class="stLink" data-act="task" data-id="${esc(c.id)}">Give a task</button>
        <button class="stLink" data-act="break" data-id="${esc(c.id)}" data-on="${c.on_break ? '0' : '1'}">${c.on_break ? 'Back to work' : 'Send on break'}</button><button class="stLink" data-act="more" data-id="${esc(c.id)}">More</button></div></div>`;
  }
  function drawTeam() {
    const m = $e('stMain'); if (!T) { put(m, '<p class="stNote">Loading the team...</p>'); return; }
    const c = T.counts || {}, d = T.today || {}, cost = esc((Number(d.cost_usd) || 0).toFixed(2));
    const chips = [['working', 'w', 'Working'], ['needs', 'n', 'Needs you'], ['idle', 'i', 'Idle'], ['waiting', 'd', 'Waiting for desk'], ['break', '', 'On break'], ['off', '', 'Off hours'], ['out', '', 'Out']]
      .filter(x => c[x[0]]).map(x => `<span class="stChip ${x[1]}"><b>${num(c[x[0]])}</b>${x[2]}</span>`).join('');
    const empty = !T.n ? `<div class="stPlain"><b>Nobody is on staff yet.</b> Hire your first employee, or put one of the contractors below on staff with one click. Hiring makes a small record and a private chat. It starts no work.</div>` : '';
    const heads = `<div class="stDept">Department heads</div><div class="stCards">${(T.heads || []).map(cardHtml).join('')}<button class="stCard add" data-act="meet_new"><span class="plus">+</span>Call a meeting<small>with your department heads and staff</small></button></div>`;
    const groups = (T.groups || []).map(g => `<div class="stDept">${esc(g.name)}</div><div class="stCards">${g.staff.map(cardHtml).join('')}</div>`).join('');
    const cons = (T.contractors || []).length ? `<div class="stDept">Contractors (not on staff yet)</div><div class="stCons">${T.contractors.map(k =>
      `<span class="stCon"><b>${esc(k.name)}</b><i>${esc(k.what)}</i>${techLine(k.tech)}<button class="stLink" data-act="${k.kind === 'agent' ? 'put_on' : 'hire_with'}" data-id="${esc(k.id)}">${k.kind === 'agent' ? 'Put on staff' : 'Hire someone with it'}</button></span>`).join('')}</div>` : '';
    const alumni = (T.alumni || []).length ? `<div class="stDept">Retired</div><div class="stCons">${T.alumni.map(k => `<span class="stCon"><b>${esc(k.name)}</b><i>${esc(k.title)}</i><button class="stLink" data-act="rehire" data-id="${esc(k.id)}">Rehire</button></span>`).join('')}</div>` : '';
    const day = `<div class="stDept">Today at the office</div><div class="stDay"><div><b style="color:var(--stOr)">${num(d.tasks)}</b><span>tasks finished</span></div><div><b style="color:var(--stGn)">${num(d.passed)}</b><span>passed second opinion</span></div>
      <div><b style="color:var(--stBl)">${esc(dur(d.secs))}</b><span>brain time on tasks</span></div><div><b>$${cost}</b><span>spent in staff chats and meetings</span></div></div>`;
    const rv = T.review || {}, all = (T.heads || []).concat(...(T.groups || []).map(g => g.staff));
    const review = !T.n ? '' : `<div class="stDept">Chain of review</div><div class="stPlain">${rv.auto ? `<b>Every finished task is checked by the head of that department</b>, on the head's own brain, before it is marked ready for you. A head may send a task back ${num(rv.redo_cap)} times; after that you decide. A head's review is never your sign-off.` : '<b>Automatic head review is switched off.</b> Reports say "No head review yet".'}
      ${(rv.no_head || []).length ? `<br>No head yet: ${esc(rv.no_head.join(', '))}. Their reports say so, unless you pick a reviewer here.` : ''}
      <label class="stF">Reviewer for departments with no head<select id="stReviewer"><option value="">Nobody (reports say "No head for this department")</option>${all.map(c => `<option value="${esc(c.id)}" ${c.id === rv.reviewer ? 'selected' : ''}>${esc(c.name)} (${esc(c.title)})</option>`).join('')}</select></label>
      <div class="stBtns"><button class="stBtn" data-act="reviewer_go">Save reviewer</button></div></div>`;
    const ib = T.inbox || {top: []};
    const side = `<div class="stSide"><h2>Inbox ${ib.sign ? `<span class="stBadge">${num(ib.sign)}</span>` : ''}<button class="stLink" style="margin-left:auto" data-act="tab" data-tab="inbox">Open inbox ›</button></h2>
      ${(ib.top || []).map(x => mailHtml(x)).join('') || '<p class="stNote">No reports yet. Finished tasks, questions that need your signature and meeting outcomes show up here.</p>'}</div>`;
    put(m, `<div class="stTwo"><div><div class="stTop"><h1>Team</h1><span class="stSub">${esc(T.sub)}</span></div><div class="stChips">${chips}</div>${empty}${heads}${groups}${cons}${alumni}${day}${review}</div>${side}</div>`);
  }

  // ---------------------------------------------------------------- dialogs (task, promote, transfer, edit, retire, more)
  async function openDlg(kind, id) {
    const c = T && [...(T.heads || []), ...(T.groups || []).flatMap(g => g.staff)].find(x => x.id === id); if (!c) return;
    if (['promote', 'transfer', 'edit'].includes(kind)) { try { OPT = await get({view: 'hire'}); } catch (e) { say(e.message, true); return; } }
    dlg = {kind, id, c}; drawDlg();
  }
  function drawDlg() {
    const o = $e('stDlgBox'); if (!dlg) { o.hidden = true; o.innerHTML = ''; return; }
    const c = dlg.c; let h = '';
    const skl = (c.skills || []).map(k => esc(k.name) + (k.missing ? ' (missing)' : '')).join(', ') || 'none yet';
    if (dlg.kind === 'more') h = `<h3>${esc(c.name)} ${ai}</h3><p class="stNote">${esc(c.title)} · ${esc(c.dept_name)} · hired ${esc(c.hired)}<br>${esc(c.about)}<br>${esc(c.tasks_on)}</p>
      <p class="stNote">Working hours: ${esc(c.hours_label)}. Tools: ${esc(c.perm_words.tools)}. When stuck: ${esc(c.perm_words.climb_to)}. Money: ${esc(c.perm_words.money)}.</p>
      <p class="stNote">Skills: ${skl}</p>
      <div class="stBtns"><button class="stBtn" data-act="look_new">&#127922; New look</button><button class="stBtn" data-act="look_new" data-v="feminine">Feminine look</button><button class="stBtn" data-act="look_new" data-v="masculine">Masculine look</button>
        <button class="stBtn ${c.voice && c.voice.on ? 'go' : ''}" data-act="voice_set" data-v="${c.voice && c.voice.on ? 'off' : 'on'}">${c.voice && c.voice.on ? 'Voice: on (reads new replies aloud)' : 'Voice: off'}</button></div>
      <p class="stNote">${c.voice && c.voice.kokoro ? 'Their voice is made on this PC (Kokoro).' : 'Their voice is your browser\'s own voice, with their pitch and speed.'}</p>${techLine('agent ' + c.tech.agent + ' · seat ' + c.tech.seat + ' · node ' + c.tech.node + ' · room ' + c.tech.room + ' · ' + c.tech.file)}
      <div class="stBtns"><button class="stBtn" data-act="dlg" data-kind="promote">Promote (change brain)</button><button class="stBtn" data-act="dlg" data-kind="transfer">Transfer (change desk)</button><button class="stBtn" data-act="dlg" data-kind="edit">Edit</button><button class="stBtn bad" data-act="dlg" data-kind="retire">Retire</button><button class="stBtn ghost" data-act="dlg_close">Close</button></div>`;
    else if (dlg.kind === 'task') h = `<h3>Give ${esc(c.name)} a task</h3><p class="stNote">${esc(c.tasks_on)} Anything that changes something still waits for your OK.</p>
      ${(c.workloads || []).some(w => w.can_start) ? `<label class="stF">How should they do it?<select id="stTaskWl">${(c.charge || {}).kind === 'workload' ? '' : '<option value="agent">Think it through with their brain</option>'}${c.workloads.filter(w => w.can_start).map(w => `<option value="${esc(w.id)}" ${w.ok ? '' : 'disabled'} ${(c.charge || {}).id === w.id ? 'selected' : ''}>Run the cluster job: ${esc(w.name)}${w.ok ? '' : ' (not ready)'}</option>`).join('')}${(c.charge || {}).kind === 'workload' ? '<option value="agent">Think it through with their brain</option>' : ''}</select></label>` : ''}
      <label class="stF">What should they do, and what does done look like?<textarea id="stTaskGoal" rows="4" maxlength="4000"></textarea></label>
      <label class="stCk"><input type="checkbox" id="stTaskAllow" checked> Start as soon as they are free (unticked: it waits in your Inbox for your signature)</label>
      <div class="stBtns"><button class="stBtn go" data-act="task_go">Give the task</button><button class="stBtn ghost" data-act="dlg_close">Cancel</button></div>`;
    else if (dlg.kind === 'promote') h = `<h3>Which brain should ${esc(c.name)} think with?</h3><p class="stNote">Their notes, skills and chat history stay. Only brains this PC has are shown.</p>
      <div class="stPick" style="grid-template-columns:1fr">${(OPT.brains || []).map(b => `<button class="stOpt ${b.seat === c.brain.seat ? 'on' : ''}" data-act="promote_go" data-seat="${esc(b.seat)}"><h4>${esc(b.label)}</h4><p>${esc(b.line)}</p>${tags(b)}${techLine(b.tech)}</button>`).join('')}</div>
      <div class="stBtns"><button class="stBtn ghost" data-act="dlg_close">Cancel</button></div>`;
    else if (dlg.kind === 'transfer') h = `<h3>Which desk should ${esc(c.name)} work at?</h3><p class="stNote">Task work runs on their own brain. The desk is the PC whose chat AI steps in when that brain cannot answer.${(OPT.desks || []).length < 2 ? ' You have one PC, so there is nowhere else to move them.' : ''}</p>
      <div class="stPick" style="grid-template-columns:1fr">${(OPT.desks || []).map(d => `<button class="stOpt ${d.id === c.desk.id ? 'on' : ''}" data-act="transfer_go" data-desk="${esc(d.id)}"><h4>${esc(d.name)}</h4><p>${d.here ? 'This PC' : d.online ? 'Helper PC, online' : 'Helper PC, offline right now'}</p>${techLine('node ' + d.id)}</button>`).join('')}</div>
      <div class="stBtns"><button class="stBtn ghost" data-act="dlg_close">Cancel</button></div>`;
    else if (dlg.kind === 'retire') h = `<h3>Retire ${esc(c.name)}?</h3><p class="stNote">Their record, notes and chat history are kept in an archive folder. Nothing is deleted, and you can rehire them later.</p>
      <div class="stBtns"><button class="stBtn bad" data-act="retire_go">Retire</button><button class="stBtn ghost" data-act="dlg_close">Cancel</button></div>`;
    else if (dlg.kind === 'edit') {
      const P = OPT.perms || {}, sel = (id, cur, map) => `<select id="${id}">${Object.keys(map).map(k => `<option value="${esc(k)}" ${k === cur ? 'selected' : ''}>${esc(map[k])}</option>`).join('')}</select>`;
      const custom = !['always', 'day', 'night'].includes(c.hours);
      h = `<h3>Edit ${esc(c.name)}</h3>
      <label class="stF">Job title<input type="text" id="stEdTitle" maxlength="60" value="${esc(c.title)}"></label>
      <label class="stF">Department<select id="stEdDept"><option value="">No department</option>${(OPT.depts || []).map(d => `<option value="${esc(d.id)}" ${d.id === c.dept ? 'selected' : ''}>${esc(d.name)}</option>`).join('')}</select></label>
      <label class="stCk"><input type="checkbox" id="stEdHead" ${c.head_of ? 'checked' : ''}> Head of this department (reviews its work and speaks for it in meetings)</label>
      <label class="stF">Working hours<select id="stEdHours">${(OPT.hours || []).map(x => `<option value="${esc(x.id)}" ${x.id === c.hours ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}<option value="custom" ${custom ? 'selected' : ''}>Custom</option></select></label>
      <label class="stF">Custom hours (like 09:00-17:00)<input type="text" id="stEdCustom" maxlength="11" value="${custom ? esc(c.hours) : ''}"></label>
      <label class="stF">Can they change files or run things?${sel('stEdTools', c.permissions.tools, P.tools || {})}</label>
      <label class="stF">When they are stuck${sel('stEdClimb', c.permissions.climb_to, P.climb_to || {})}</label>
      <label class="stF">Money${sel('stEdMoney', c.permissions.money, P.money || {})}</label>
      <div class="stF">Skills</div>${(OPT.skills || []).map(s => `<label class="stCk"><input type="checkbox" class="stEdSkill" value="${esc(s.id)}" ${(c.skills || []).some(k => k.id === s.id) ? 'checked' : ''}> <span><b>${esc(s.name)}</b> <span class="stNote">${esc(s.when)}</span></span></label>`).join('') || '<p class="stNote">No skills are installed yet (Skills page).</p>'}
      ${(OPT.workloads || []).length ? `<div class="stF">Cluster jobs they may run</div>${OPT.workloads.map(w => { const mine = (c.charge || {}).kind === 'workload' && c.charge.id === w.id; return `<label class="stCk"><input type="checkbox" class="stEdWLoad" value="${esc(w.id)}" ${(c.workloads || []).some(x => x.id === w.id) || mine ? 'checked' : ''} ${mine ? 'disabled' : ''}> <span><b>${esc(w.name)}</b>${mine ? ' <span class="stTg ok">in charge of it</span>' : ''}${w.can_start ? '' : ' <span class="stTg">watch only</span>'}</span></label>`; }).join('')}` : ''}
      <div class="stBtns"><button class="stBtn go" data-act="edit_go">Save</button><button class="stBtn ghost" data-act="dlg_close">Cancel</button></div>`;
    }
    o.hidden = false; o.innerHTML = `<div class="stOver" data-act="dlg_bg"><div class="stDlg">${h}</div></div>`;
    const f = o.querySelector('textarea,input[type=text]'); if (f) f.focus();
  }

  // ---------------------------------------------------------------- Hire wizard
  function newW(seat) { return {step: 1, name: '', colour: '', job: '', charge: '', workloads: [], look_style: 'any', look_seed: '', avatar: '', custom_title: '', custom_what: '', brain: seat || 'auto', skills: [], desk: 'hub', hours: 'always', custom_hours: '09:00-17:00', dept: '', new_dept: '', reports_to: 'you', head: false,
    permissions: {tools: 'no', climb_to: 'local', money: 'no'}, errors: [], summary: '', touched: {}}; }
  const wBody = () => ({name: W.name, colour: W.colour, job: W.job, charge: W.charge, workloads: W.workloads, look_style: W.look_style, look_seed: W.look_seed, custom_title: W.custom_title, custom_what: W.custom_what, brain: W.brain, skills: W.skills, desk: W.desk,
    hours: W.hours === 'custom' ? W.custom_hours : W.hours, dept: W.dept === '+' ? W.new_dept : W.dept, reports_to: W.reports_to, head: W.head, permissions: W.permissions});
  const wWork = () => (OPT.work || []).find(w => w.key === W.charge);
  const wJob = () => (OPT.jobs || []).find(j => j.id === (W.job || (wWork() || {}).job));
  const wBrain = () => W.brain === 'auto' ? {seat: 'auto', short: 'best brain for each job', label: (OPT.auto || {}).label || 'Let the job pick the best brain'} : (OPT.brains || []).find(b => b.seat === W.brain);
  function drawHire() {
    const m = $e('stMain'); if (!OPT || !W) { put(m, '<p class="stNote">Loading...</p>'); return; }
    const s = W.step, job = wJob(), br = wBrain(), nm = W.name.trim() || 'your new hire';
    const steps = STEPS.map((t, i) => `<button class="stStep ${i + 1 === s ? 'on' : i + 1 < s ? 'done' : ''}" data-act="wstep" data-n="${num(i + 1)}">${i + 1 < s ? '&#10003; ' : num(i + 1) + ' '}${esc(t)}</button>`).join('');
    const errs = (W.errors || []).filter(e => (FIELD_STEP[e.field] || 7) <= s || s === 7).map(e => `<div class="stErr">${esc(e.msg)}</div>`).join('');
    let q = '';
    if (s === 1) q = `<h2 class="stQ">What is their name?</h2><p class="stQs">A name and a colour for their badge. They are an AI employee, and every badge says so.</p>
      <label class="stF">Name<input type="text" id="stWName" maxlength="40" value="${esc(W.name)}" placeholder="Bill"></label>
      <div class="stF">Badge colour</div><div class="stBtns">${(OPT.colours || []).map(c => `<button class="stSwatch ${c === W.colour ? 'on' : ''}" data-act="wset" data-k="colour" data-v="${esc(c)}" style="background:${col(c)}" aria-label="colour"></button>`).join('')}</div>
      <div class="stF" style="margin-top:14px">Their look <span class="stNote">(a cartoon face, picked at random; the job and skills you choose next change it a little)</span></div>
      <div class="stBtns">${[['any', 'Surprise me'], ['feminine', 'Feminine'], ['masculine', 'Masculine']].map(([k, t]) => `<button class="stBtn ${W.look_style === k ? 'go' : ''}" data-act="wlook" data-v="${esc(k)}">${esc(t)}</button>`).join('')}
        <button class="stBtn" data-act="wlook" data-v="reroll">&#127922; New look</button></div>
      <p class="stNote" style="margin-top:14px">${ai} AI employee. This tag is fixed and shows on every card and report.</p>`;
    else if (s === 2) { const work = (OPT.work || []).filter(w => w.kind !== 'agent'), ags = (OPT.work || []).filter(w => w.kind === 'agent');
      q = `<h2 class="stQ">What is ${esc(nm)}'s job?</h2>
      <p class="stQs"><b>Put them in charge of work this PC can really do</b>, or pick a job title below (or both: the title is just what their badge says).</p>
      ${work.length ? `<div class="stPick">${work.map(w => `<button class="stOpt ${w.key === W.charge ? 'on' : ''} ${w.ok ? '' : 'off'}" data-act="wcharge" data-v="${esc(w.key)}" ${w.ok ? '' : 'disabled'}>
        <span class="stRec">${esc(w.kind === 'pipeline' ? 'Pipeline' : w.kind === 'workload' ? (w.watch ? 'Cluster job · watch only' : 'Cluster job') : 'Make page')}</span><h4>${esc(w.title)}</h4><p>${esc(w.ok ? w.what : 'Cannot run yet: ' + w.why)}</p>${techLine(w.key)}</button>`).join('')}</div>`
        : '<p class="stNote">No pipelines are set up on this PC yet. Pick a job title below; you can put them in charge of a pipeline later.</p>'}
      ${ags.length ? `<p class="stNote">Agents already here (${ags.map(a => esc(a.title)).join(', ')}) are not hired again: use "Put on staff" on the Team page.</p>` : ''}
      <h3 class="stQs" style="margin-top:18px"><b>Job title</b>${W.charge ? ' (optional: leave it and their badge says what they are in charge of)' : ''}</h3>
      <div class="stPick">${(OPT.jobs || []).map(j => `<button class="stOpt ${j.id === W.job ? 'on' : ''}" data-act="wjob" data-v="${esc(j.id)}"><h4>${esc(j.title)}</h4><p>${esc(j.what)}</p></button>`).join('')}
      <button class="stOpt ${W.job === 'custom' ? 'on' : ''}" data-act="wjob" data-v="custom"><h4>Write my own</h4><p>Give the job a title and say what they should do.</p></button></div>
      ${W.job === 'custom' ? `<label class="stF">Job title<input type="text" id="stWCTitle" maxlength="60" value="${esc(W.custom_title)}"></label><label class="stF">What should they do? Write it as you would tell a new person.<textarea id="stWCWhat" rows="5" maxlength="4000">${esc(W.custom_what)}</textarea></label>` : ''}`; }
    else if (s === 3) q = `<h2 class="stQ">Which brain should ${esc(nm)} think with?</h2><p class="stQs">A brain is the AI that does the thinking. You can change it later (that is a promotion). Only brains you already have are shown.</p>
      ${OPT.one_brain ? '<p class="stPlain"><b>You have one brain.</b> Everyone on staff shares it and takes turns.</p>' : ''}
      <div class="stPick">${(OPT.brains || []).length ? `<button class="stOpt ${W.brain === 'auto' ? 'on' : ''}" data-act="wset" data-k="brain" data-v="auto"><span class="stRec">Recommended</span>
        <h4><span class="stDot" style="background:var(--stOr)"></span>${esc((OPT.auto || {}).label || 'Let the job pick the best brain')}</h4><p>${esc((OPT.auto || {}).line || '')}${job && job.recommend ? ' Right now that would be: ' + esc(((OPT.brains || []).find(b => b.seat === job.recommend) || {}).label || job.recommend) + '.' : ''}</p></button>` : ''}
        ${(OPT.brains || []).map(b => { const rec = false; return `<button class="stOpt ${b.seat === W.brain ? 'on' : ''} ${b.on ? '' : 'off'}" data-act="wset" data-k="brain" data-v="${esc(b.seat)}">
        ${rec ? `<span class="stRec">Recommended${job ? ' for ' + esc(job.title) : ''}</span>` : ''}<h4><span class="stDot" style="background:${b.kind === 'house' ? 'var(--stBl)' : b.kind === 'free' ? 'var(--stGn)' : 'var(--stLi)'}"></span>${esc(b.label)}</h4><p>${esc(b.line)}</p>${tags(b)}${techLine(b.tech)}</button>`; }).join('')
        || '<p class="stErr">No brain is installed on this PC yet. Set up a chat model on the Models page first.</p>'}</div>`;
    else if (s === 4) q = `<h2 class="stQ">Which skills does ${esc(nm)} start with?</h2><p class="stQs">Skills are written how-tos for one kind of job. "Add later" is fine: you can train them any time.</p>
      ${(OPT.skills || []).map(k => `<label class="stCk"><input type="checkbox" class="stWSkill" value="${esc(k.id)}" ${W.skills.includes(k.id) ? 'checked' : ''}> <span><b>${esc(k.name)}</b>${job && (job.skills || []).includes(k.id) ? ' <span class="stTg ok">suggested for this job</span>' : ''}<br><span class="stNote">${esc(k.when)}</span>${techLine('skill ' + k.id)}</span></label>`).join('') || '<p class="stNote">No skills are installed yet. That is fine.</p>'}
      ${(OPT.workloads || []).length ? `<h3 class="stQs" style="margin-top:18px"><b>Cluster jobs they may run</b> (no AI needed: builds, renders, conversions, checks)</h3>
      ${OPT.workloads.map(w => { const mine = W.charge === 'workload:' + w.id; return `<label class="stCk"><input type="checkbox" class="stWLoad" value="${esc(w.id)}" ${W.workloads.includes(w.id) || mine ? 'checked' : ''} ${mine ? 'disabled' : ''} ${w.ok ? '' : 'disabled'}> <span><b>${esc(w.name)}</b>${mine ? ' <span class="stTg ok">they are in charge of it</span>' : ''}${w.can_start ? '' : ' <span class="stTg">watch only</span>'}<br><span class="stNote">${esc(w.ok ? w.what : 'Cannot run yet: ' + w.why)}</span>${techLine('workload ' + w.id)}</span></label>`; }).join('')}` : ''}`;
    else if (s === 5) q = `<h2 class="stQ">Where does ${esc(nm)} sit, and when do they work?</h2>
      ${(OPT.desks || []).length > 1 ? `<p class="stQs">Task work runs on their own brain. The desk is the PC whose chat AI steps in when that brain cannot answer.</p><div class="stPick">${OPT.desks.map(d => `<button class="stOpt ${d.id === W.desk ? 'on' : ''}" data-act="wset" data-k="desk" data-v="${esc(d.id)}"><h4>${esc(d.name)}</h4><p>${d.here ? 'This PC' : d.online ? 'Helper PC, online' : 'Helper PC, offline right now'}</p>${techLine('node ' + d.id)}</button>`).join('')}</div>`
        : `<p class="stQs">You have one PC (${esc((OPT.desks[0] || {}).name)}), so that is their desk.</p>`}
      <div class="stF">Working hours (outside them, no new work is handed to them; nothing starts by itself when they begin)</div>
      <div class="stBtns">${(OPT.hours || []).concat([{id: 'custom', label: 'Custom'}]).map(x => `<button class="stBtn ${x.id === W.hours ? 'go' : ''}" data-act="wset" data-k="hours" data-v="${esc(x.id)}">${esc(x.label)}</button>`).join('')}</div>
      ${W.hours === 'custom' ? `<label class="stF">From-to, 24 hour clock (like 09:00-17:00)<input type="text" id="stWHours" maxlength="11" value="${esc(W.custom_hours)}"></label>` : ''}`;
    else if (s === 6) {
      const P = OPT.perms || {}, rad = (k, lab) => `<div class="stF">${lab}</div><div class="stBtns">${Object.keys(P[k] || {}).map(v => `<button class="stBtn ${W.permissions[k] === v ? 'go' : ''}" data-act="wperm" data-k="${esc(k)}" data-v="${esc(v)}">${esc(P[k][v])}</button>`).join('')}</div>`;
      q = `<h2 class="stQ">Who does ${esc(nm)} report to, and what may they do?</h2><p class="stQs">There is no "never ask me" setting anywhere. That is on purpose.</p>
      <label class="stF">Department<select id="stWDept"><option value="">No department</option>${(OPT.depts || []).map(d => `<option value="${esc(d.id)}" ${d.id === W.dept ? 'selected' : ''}>${esc(d.name)}</option>`).join('')}<option value="+" ${W.dept === '+' ? 'selected' : ''}>New department...</option></select></label>
      ${W.dept === '+' ? `<label class="stF">New department name<input type="text" id="stWNewDept" maxlength="40" value="${esc(W.new_dept)}"></label>` : ''}
      <label class="stCk"><input type="checkbox" id="stWHead" ${W.head ? 'checked' : ''}> Make them the head of this department (they review its work and speak for it in meetings)</label>
      <label class="stF">Reports to<select id="stWRep"><option value="you">You (${esc(OPT.owner)})</option>${(OPT.heads || []).map(x => `<option value="${esc(x.id)}" ${x.id === W.reports_to ? 'selected' : ''}>${esc(x.name)} (head of ${esc(x.dept)})</option>`).join('')}</select></label>
      ${rad('tools', 'Can they change files or run things?')}${rad('climb_to', 'Can they use other brains when stuck?')}${rad('money', 'Can they spend real money?')}`;
    } else q = `<h2 class="stQ">Ready to hire ${esc(nm)}?</h2><p class="stQs">Check the badge on the right. Hiring makes their record, their job description and a private 1:1 chat. It starts no work.</p>
      ${W.summary ? `<div class="stPlain"><b>In plain words:</b> ${esc(W.summary)}</div>` : ''}`;
    const nav = `<div class="stBtns" style="margin-top:22px">${s > 1 ? '<button class="stBtn ghost" data-act="wback">‹ Back</button>' : ''}
      ${s < 7 ? `<button class="stBtn go" data-act="wnext">Next: ${esc(STEPS[s])} ›</button>` : `<button class="stBtn go" data-act="whire" ${(W.errors || []).length ? 'disabled' : ''}>Hire ${esc(W.name.trim())}</button>`}
      <span class="stNote">Nothing is created until you press Hire on the last step.</span></div>`;
    const hrs = W.hours === 'custom' ? W.custom_hours : ((OPT.hours || []).find(x => x.id === W.hours) || {}).label;
    const dep = W.dept === '+' ? W.new_dept : ((OPT.depts || []).find(d => d.id === W.dept) || {}).name;
    const ini = (W.name.trim().split(/[^A-Za-z0-9]+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('') || W.name.trim().slice(0, 2) || '?').toUpperCase();
    const pv = (v, later) => v ? `<b>${esc(v)}</b>` : `<b style="color:var(--stDim)">${later}</b>`;
    const prev = `<div><div class="stDept">Badge preview</div><div class="stPrev">${av({av: ini, colour: W.colour || (OPT.colours || [])[0], pic: W.avatar}, 'lg')}<div class="stNm">${esc(W.name.trim() || 'Name')} ${ai}</div><div class="stTi">${esc(W.job === 'custom' ? W.custom_title || 'Job title' : W.job && job ? job.title : W.charge && wWork() ? 'In charge of ' + wWork().title : job ? job.title : 'Job')}</div>
      <div class="stKv">${W.charge && wWork() ? `<span>In charge of</span><b>${esc(wWork().title)}</b>` : ''}<span>Brain</span>${pv(br && br.short, 'not picked yet')}<span>Skills</span>${pv(W.skills.length ? W.skills.length + ' picked' : (s > 4 ? 'none yet' : ''), 'not picked yet')}<span>Desk</span>${pv(s >= 5 ? ((OPT.desks || []).find(d => d.id === W.desk) || {}).name : '', 'not picked yet')}
      <span>Hours</span>${pv(s >= 5 ? hrs : '', 'not picked yet')}<span>Reports to</span>${pv(s >= 6 ? (W.reports_to === 'you' ? 'You' : ((OPT.heads || []).find(x => x.id === W.reports_to) || {}).name) + (dep ? ' · ' + dep : '') : '', 'not picked yet')}
      <span>Permissions</span><b>${esc(((OPT.perms || {}).tools || {})[W.permissions.tools] || '')}</b></div></div>
      <div class="stPlain"><b>In plain words:</b> ${W.summary && s === 7 ? esc(W.summary) : `${esc(nm)} is an AI helper. ${br ? 'They think with the ' + esc(br.short) + '. ' : ''}They ${W.permissions.tools === 'no' ? 'can only talk: they cannot change any file' : 'must ask you before they change any file'}.`}</div></div>`;
    put(m, `<div class="stWiz"><div><div class="stTop"><h1>Hire a new employee</h1><span class="stSub">Step ${num(s)} of 7</span></div><div class="stSteps">${steps}</div>${q}${errs}${nav}</div>${prev}</div>`);
  }
  function wRead() {            // keep what was typed before a redraw
    const v = id => { const el = $e(id); return el ? el.value : null; };
    let x;
    if ((x = v('stWName')) !== null) W.name = x;
    if ((x = v('stWCTitle')) !== null) W.custom_title = x;
    if ((x = v('stWCWhat')) !== null) W.custom_what = x;
    if ((x = v('stWHours')) !== null) W.custom_hours = x.trim();
    if ((x = v('stWDept')) !== null) W.dept = x;
    if ((x = v('stWNewDept')) !== null) W.new_dept = x;
    if ((x = v('stWRep')) !== null) W.reports_to = x;
    const hd = $e('stWHead'); if (hd) W.head = hd.checked;
    const sk = document.querySelectorAll('#stWrap .stWSkill'); if (sk.length) W.skills = [...sk].filter(c => c.checked).map(c => c.value);
    const wl = document.querySelectorAll('#stWrap .stWLoad'); if (wl.length) W.workloads = [...wl].filter(c => c.checked && !c.disabled).map(c => c.value);
  }
  async function wCheck() {
    const r = await post(Object.assign({action: 'hire_check'}, wBody()), true); if (!r) return false;
    W.errors = r.errors || []; W.summary = r.summary || ''; if (r.avatar) { W.avatar = r.avatar; W.look_seed = String(r.look_seed || W.look_seed || ''); }
    return !W.errors.some(e => (FIELD_STEP[e.field] || 7) <= W.step);
  }

  // ---------------------------------------------------------------- Inbox
  function drawInbox() {
    const m = $e('stMain');
    if (!$e('stBoxList')) { m._h = null; m.innerHTML = `<div class="stTop"><h1>Inbox</h1><span class="stSub" id="stBoxSub"></span></div><div class="stFolders" id="stBoxFolders"></div><div class="stBox"><div class="stList" id="stBoxList"></div><div class="stRead" id="stBoxRead"></div></div>`; }
    const c = box.counts || {};
    put($e('stBoxSub'), `Reports from your staff. Each one shows who did it, who reviewed it, and where it stands.`);
    put($e('stBoxFolders'), [['inbox', 'Inbox', c.inbox], ['sign', 'Needs signature', c.sign], ['sent', 'Sent', c.sent], ['archive', 'Archive', c.archive]].map(f =>
      `<button class="${box.folder === f[0] ? 'on' : ''}" data-act="folder" data-f="${f[0]}">${f[1]}${f[2] ? ' (' + num(f[2]) + ')' : ''}</button>`).join(''));
    const L = (box.items || []).filter(x => box.folder === 'inbox' ? ['inbox', 'sign'].includes(x.folder) : x.folder === box.folder);
    put($e('stBoxList'), L.map(x => mailHtml(x, x.key === box.key)).join('') || `<p class="stNote">Nothing here.</p>`);
    if (!box.rep) put($e('stBoxRead'), '<p class="stNote">Pick a report on the left to read it. Attachments, the chain of review and the raw record open with it.</p>');
  }
  function drawReport() {
    const r = box.rep, el = $e('stBoxRead'); if (!el || !r) return;
    const A = r.actions || [], f = r.from || {};
    const btn = (a, label, cls) => A.includes(a) ? `<button class="stBtn ${cls || ''}" data-act="rep" data-a="${a}">${label}</button>` : '';
    let form = '';
    if (box.mode === 'reply') form = `<label class="stF">Reply to ${esc(f.name)} (goes into your 1:1 chat with them)<textarea id="stRepText" rows="3"></textarea></label><div class="stBtns"><button class="stBtn go" data-act="rep_send" data-a="reply">Send reply</button><button class="stBtn ghost" data-act="rep_mode" data-m="">Cancel</button></div>`;
    else if (box.mode === 'forward') form = `<label class="stF">Forward to<select id="stRepTo">${(r.targets || []).filter(t => t.id !== f.id).map(t => `<option value="${esc(t.id)}">${esc(t.name)} (${esc(t.title)})</option>`).join('')}</select></label>
      <label class="stF">What should they do with it? (optional)<textarea id="stRepText" rows="2"></textarea></label><p class="stNote">It becomes a new task for them and waits for your OK before it starts.</p>
      <div class="stBtns"><button class="stBtn go" data-act="rep_send" data-a="forward">Forward</button><button class="stBtn ghost" data-act="rep_mode" data-m="">Cancel</button></div>`;
    else if (box.mode === 'redo') form = `<label class="stF">Why does it go back? They get this reason with the redo.<textarea id="stRepText" rows="2"></textarea></label>
      <div class="stBtns"><button class="stBtn go" data-act="rep_send" data-a="redo">Send back for redo</button><button class="stBtn ghost" data-act="rep_mode" data-m="">Cancel</button></div>`;
    else if (box.mode === 'signoff') form = `<p class="stErr">${esc(r.signoff_note)}</p><p class="stNote">You are the final checker. If you sign off anyway, the trail will say so.</p>
      <div class="stBtns"><button class="stBtn go" data-act="rep_send" data-a="signoff_force">Sign off anyway</button><button class="stBtn ghost" data-act="rep_mode" data-m="">Cancel</button></div>`;
    const acts = `<div class="stBtns">${btn('sign', 'Sign', 'go')}${A.includes('sign') && r.can_session ? '<button class="stBtn" data-act="rep" data-a="sign_session">Sign for this sitting</button>' : ''}${btn('decline', 'Decline', 'ghost')}
      ${btn('signoff', 'Sign off', 'go')}${btn('head_review', r.review_again ? 'Review again' : 'Ask the department head to review')}${btn('reply', 'Reply')}${btn('forward', 'Forward')}${btn('redo', 'Send back for redo')}
      <button class="stBtn ghost" data-act="rep" data-a="${r.folder === 'archive' ? 'unarchive' : 'archive'}">${r.folder === 'archive' ? 'Move to Inbox' : 'Archive'}</button></div>`;
    const rungs = (r.rungs || []).length ? `<div class="stH3">Chain of review</div><div class="stRungs">${r.rungs.map(g => `<div class="stRung ${g.ok ? 'ok' : ''}"><b>${g.ok ? '&#10003; ' : ''}${esc(g.rung)}</b>${esc(g.who)}<br><span class="stNote">${esc(g.state)}</span></div>`).join('')}</div>` : '';
    const trail = (r.trail || []).length ? `<div class="stH3">Trail</div><ul class="stTrail">${r.trail.map(t => `<li><b>${esc(t.who)}</b> ${t.tag === 'AI' ? ai : `<span class="stAi">${esc(t.tag === 'you' ? 'YOU' : t.tag === 'rule' ? 'RULE' : 'AUTO')}</span>`}${t.brain ? ` <span class="stNote">brain: ${esc(t.brain)}</span>` : ''} · ${esc(t.what)} <span class="stNote">${esc(when(t.at))}</span>
      ${t.detail ? `<div class="d">${esc(t.detail)}</div>` : ''}${t.raw ? `<button class="stLink" data-act="open" data-key="${esc(t.raw)}">Open that record</button>` : ''}</li>`).join('')}</ul>` : '';
    const raw = r.raw ? `<div class="stH3">The raw record</div><button class="stLink" data-act="raw">${box.raw ? 'Hide' : 'Show'} ${esc(r.raw.title)}</button> <span class="stNote">${esc(r.raw.where)}</span>${box.raw ? `<pre class="stRaw">${esc(r.raw.text)}</pre>` : ''}` : '';
    put(el, `<div class="stMh">${av(f)}<div style="min-width:0"><div class="stNm">${esc(f.name)} ${f.ai ? ai : ''}</div><div class="stTi">${esc(f.title || '')}${f.brain ? ' · brain: ' + esc(f.brain) : ''} ${techLine('seat ' + (f.seat || '') + ' · ' + r.key)}</div></div><span class="tm">${esc(when(r.at))}</span></div>
      <div class="stSj" style="font-size:17px">${esc(r.subject)}</div>
      <div>${r.needs_sign ? '<span class="stTag">Needs your signature</span> ' : ''}<span class="stStage ${esc(r.stage.code)}">${esc(r.stage.label)}${r.redos ? ' · redo ' + num(r.redos) : ''}</span></div>
      ${f.id && f.pic ? '<button class="stLink" data-act="speak_rep">&#128266; Read aloud</button>' : ''}<div class="stBody">${esc(r.body)}</div>${(r.atts || []).map(attHtml).join('')}${acts}${form}${rungs}${trail}${raw}`);
  }
  async function openReport(key) {
    box.key = key; box.mode = ''; box.raw = false;
    try { box.rep = await get({view: 'report', key}); } catch (e) { box.rep = null; say(e.message, true); }
    if (tab !== 'inbox') { tab = 'inbox'; shell(); await load(); } else { drawInbox(); }
    if (box.rep) drawReport();
  }

  // ---------------------------------------------------------------- Chat (1:1)
  function drawChat(fresh) {
    const m = $e('stMain');
    if (!$e('stChatLog')) { m._h = null; m.innerHTML = `<div class="stTop"><h1>Chat</h1><span class="stSub">A private 1:1 with one employee. They read their job description, their notes and their skills before they answer.</span></div>
      <div class="stChat" style="margin-top:12px"><div class="stPeople" id="stChatPeople"></div><div><div id="stChatHead"></div><div class="stLog" id="stChatLog" aria-live="polite"></div><div id="stChatAsks"></div>
      <div class="stSend"><textarea id="stChatText" rows="2" placeholder="Write to them. Enter sends, Shift+Enter makes a new line."></textarea><button class="stBtn go" data-act="chat_send">Send</button></div><div class="stNote" id="stChatState" style="margin-top:6px"></div></div>
      <div class="stSide" id="stChatSide"></div></div>`; fresh = true; }
    put($e('stChatPeople'), ((chat.people || {}).people || []).map(p => `<button class="stPerson ${p.id === chat.id ? 'cur' : ''}" data-act="chat" data-id="${esc(p.id)}">${av(p, 'sm')}<span style="min-width:0"><b>${esc(p.name)}</b> ${ai}<small>${esc(p.status.pill)} · ${esc(p.last || p.title)}</small></span></button>`).join('')
      || '<p class="stNote">Nobody is on staff yet.</p>');
    const d = chat.data; if (!d) { put($e('stChatHead'), '<p class="stNote">Pick someone on the left.</p>'); return; }
    const c = d.emp;
    put($e('stChatHead'), `<div class="stRow" style="margin-bottom:10px">${av(c)}<div style="min-width:0"><div class="stNm">${esc(c.name)} ${ai} ${pill(c.status)}</div><div class="stTi">${esc(c.title)} · brain: ${esc(c.brain.short)}${c.brain.shared > 1 ? ' (shared, they take turns)' : ''} ${techLine('room ' + d.room + ' · seat ' + c.tech.seat)}</div></div></div>`);
    const log = $e('stChatLog');
    if (fresh) { log.innerHTML = ''; }
    const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    const have = log.querySelectorAll('[data-l]').length;
    const cv = chat.data && chat.data.emp && chat.data.emp.voice;
    if (cv && cv.on && have > 0) { const nw = chat.lines.slice(have).filter(x => x.kind === 'emp'); if (nw.length) speak(nw[nw.length - 1].emp, nw[nw.length - 1].text); }
    chat.lines.slice(have).forEach(x => { const w = document.createElement('div'); w.dataset.l = x.id; w.style.display = 'contents'; w.innerHTML = msgHtml(x); log.appendChild(w); });
    if (!chat.lines.length && !log.querySelector('.stNote')) log.innerHTML = '<p class="stNote">No messages yet. Say hello.</p>';
    else if (chat.lines.length) { const n = log.querySelector('p.stNote'); if (n) n.remove(); }
    if (stick || fresh) log.scrollTop = log.scrollHeight;
    put($e('stChatState'), d.busy ? `${esc(c.name)} is answering...` : c.on_break ? `${esc(c.name)} is on break. You can still talk; no tasks are handed to them.` : '');
    put($e('stChatAsks'), (d.asks || []).map(a => `<div class="stAsk"><span class="stTag">Needs your signature</span> <b>${esc(c.name)}</b> asks to use <b>${esc(a.tool)}</b><code>${esc(a.what)}</code>
      <div class="stBtns"><button class="stBtn go" data-act="ask" data-key="ask:${esc(a.id)}" data-a="once">Sign</button>${a.can_session ? `<button class="stBtn" data-act="ask" data-key="ask:${esc(a.id)}" data-a="session">Sign for this sitting</button>` : ''}<button class="stBtn ghost" data-act="ask" data-key="ask:${esc(a.id)}" data-a="deny">Decline</button></div></div>`).join(''));
    const sideKey = JSON.stringify([d.notes, d.suggested, d.context, chat.id]);
    if (chat.sideKey !== sideKey) {
      chat.sideKey = sideKey;
      $e('stChatSide').innerHTML = `<h2>Notes about working for you</h2><p class="stNote">${esc(c.name)}'s personnel file. They read it before every answer. Only you can save to it.</p>
        ${(d.suggested || []).map(s => `<div class="stAsk" style="border-color:var(--stLi);background:none"><b>Suggested note</b> from ${esc(c.name)}:<div class="stBody" style="margin:4px 0">${esc(s.text)}</div><div class="stBtns" style="margin-top:4px"><button class="stBtn go" data-act="sug" data-sid="${esc(s.id)}" data-save="1">Save</button><button class="stBtn ghost" data-act="sug" data-sid="${esc(s.id)}" data-save="0">Dismiss</button></div></div>`).join('')}
        <textarea id="stNotes" rows="7" maxlength="8000" placeholder="No notes yet.">${esc(d.notes)}</textarea><div class="stBtns"><button class="stBtn" data-act="notes_set">Save notes</button></div>
        <label class="stF">Add one note<input type="text" id="stNoteAdd" maxlength="300" placeholder="Group compile errors by file"></label><div class="stBtns"><button class="stBtn" data-act="note_add">Add note</button></div>
        <div class="stH3">Make this a skill</div><p class="stNote">When a note turned into a how-to, save it as a skill. It is ticked for ${esc(c.name)} and other staff can be given it too.</p>
        <label class="stF">Skill name<input type="text" id="stSkName" maxlength="60"></label><label class="stF">The how-to<textarea id="stSkText" rows="4"></textarea></label><div class="stBtns"><button class="stBtn" data-act="skill_make">Save as a skill</button></div>
        <div class="stH3">What they read before answering</div><p class="stNote">${(d.context || []).map(esc).join(', ')}</p>`;
    }
  }

  // ---------------------------------------------------------------- Board Room (meetings)
  // ---------------------------------------------------------------- Org chart, timesheets, reviews (phase 5)
  let ORG = null;
  function drawOrg() {
    const m = $e('stMain'); if (!ORG) { put(m, '<p class="stNote">Loading...</p>'); return; }
    const by = {}; (ORG.rows || []).forEach(r => { by[r.id] = r; });
    const person = (p, head) => { const r = by[p.id] || {}; return `<div class="stOrgP ${head ? 'head' : ''}">${av({pic: r.pic, colour: r.colour, av: r.av || '?'}, 'sm')}<span><b>${esc(p.name)}</b> ${ai}<br><small>${esc(p.title)}${head ? ' · head' : ''}</small></span></div>`; };
    put(m, `<div class="stTop"><h1>Org chart</h1><span class="stSub">Who is in which department, who reviews whose work, and how the work has gone.</span></div>
      <div class="stOrg"><div class="stOrgYou"><b>${esc(ORG.owner)}</b><br><small>You: the final checker</small></div>
        <div class="stOrgDepts">${(ORG.org || []).map(d => `<div class="stOrgD" style="--c:${col(d.colour)}"><div class="stOrgDn">${esc(d.name)}</div>${d.head ? person(d.head, true) : '<p class="stNote">No head yet: nobody reviews this department\'s work before you.</p>'}
          ${(d.staff || []).map(p => person(p, false)).join('') || '<p class="stNote">Nobody else yet.</p>'}</div>`).join('')}
          ${(ORG.no_dept || []).length ? `<div class="stOrgD"><div class="stOrgDn">No department</div>${ORG.no_dept.map(p => person(p, false)).join('')}</div>` : ''}</div></div>
      <h2 class="stQ" style="margin-top:22px">Timesheets and reviews</h2><p class="stNote">${esc(ORG.about)}</p>
      <div class="stTblW"><table class="stTbl"><thead><tr><th>Employee</th><th>Done</th><th>This week</th><th>Passed first time</th><th>Redos</th><th>Reviews they did</th><th>Hours worked</th><th>Pass rate</th></tr></thead>
        <tbody>${(ORG.rows || []).map(r => `<tr><td>${esc(r.name)} <small>${esc(r.title)}</small></td><td>${num(r.tasks_done)}</td><td>${num(r.this_week)}</td><td>${num(r.passed_first_time)}</td><td>${num(r.redos)}</td><td>${num(r.reviews_done)}</td><td>${esc(r.hours)}</td><td>${esc(r.rate)}</td></tr>`).join('') || '<tr><td colspan="8">Nobody on staff yet.</td></tr>'}</tbody></table></div>`);
  }
  function drawMeet(fresh) {
    const m = $e('stMain'), L = meet.list;
    if (!meet.room) {
      if (!L) { put(m, '<p class="stNote">Loading...</p>'); return; }
      if ($e('stMeetNew') && !fresh) { put($e('stMeetList'), meetList()); return; }
      const ppl = (L.people || []).slice().sort((a, b) => (b.head_name ? 1 : 0) - (a.head_name ? 1 : 0));
      m._h = null; m.innerHTML = `<div class="stTop"><h1>Board Room</h1><span class="stSub">Call a meeting with your department heads and staff. It is a normal Board Room underneath.</span></div>
        <div class="stMeet" style="margin-top:12px"><div class="stSide" id="stMeetNew"><h2>Call a meeting</h2>
          <label class="stF">Name<input type="text" id="stMtName" maxlength="50" placeholder="Shop screen kickoff"></label>
          <label class="stF">Agenda: what is this meeting about?<textarea id="stMtAgenda" rows="3" maxlength="600"></textarea></label>
          <div class="stF">Who is in the meeting?</div>${ppl.map(p => `<label class="stCk"><input type="checkbox" class="stMtWho" value="${esc(p.id)}" ${p.head_name ? 'checked' : ''}> <span><b>${esc(p.name)}</b> ${ai} ${esc(p.title)}${p.head_name ? ' · head of ' + esc(p.head_name) : ''}<br><span class="stNote">brain: ${esc(p.brain.short)}${p.brain.kind === 'plan' ? ' (plan brain: speaks only when you ask them by name)' : ''}${p.brain.shared > 1 ? ' · shared, they take turns' : ''} · ${esc(p.status.pill)}</span></span></label>`).join('') || '<p class="stNote">Nobody is on staff yet. Hire someone first.</p>'}
          <label class="stCk"><input type="checkbox" id="stMtOpen" checked> Open with the agenda: everyone on a free brain answers once</label>
          <div class="stBtns"><button class="stBtn go" data-act="meet_call">Call meeting</button></div><p class="stNote">One brain may speak for several people. Each turn is labelled with who is speaking and through which brain.</p></div>
          <div><div class="stDept" style="margin-top:0">Meetings</div><div class="stList" id="stMeetList">${meetList()}</div></div></div>`;
      return;
    }
    const d = meet.data; if (!d) { put(m, '<p class="stNote">Loading the meeting...</p>'); return; }
    if (!$e('stMeetLog')) { m._h = null; m.innerHTML = `<div class="stTop"><h1 id="stMeetName"></h1><span class="stSub" id="stMeetSub"></span><button class="stLink" data-act="meet_back" style="margin-left:auto">‹ All meetings</button></div>
      <div class="stMeet" style="margin-top:12px"><div><div class="stTiles" id="stMeetTiles"></div><div class="stPlain" id="stMeetAgenda"></div><div class="stLog" id="stMeetLog" style="margin-top:12px;height:calc(100vh - 620px)" aria-live="polite"></div><div id="stMeetAsks"></div>
      <div id="stMeetTo" class="stBtns"></div><div class="stSend"><textarea id="stMeetText" rows="2" placeholder="Raise your hand: say something to the meeting."></textarea><button class="stBtn go" data-act="meet_say">Speak</button></div>
      <div class="stBtns" id="stMeetBtns"></div></div><div class="stSide" id="stMeetSide"></div></div>`; fresh = true; }
    put($e('stMeetName'), esc(d.name)); put($e('stMeetSub'), `called ${esc(when(d.called))}${d.ended ? ' · ended ' + esc(when(d.ended)) : ''} ${techLine('room ' + d.room)}`);
    put($e('stMeetTiles'), (d.tiles || []).map(t => `<div class="stTile ${t.speaking ? 'speaking' : t.next ? 'next' : ''} ${t.gone || t.skip ? 'out' : ''}">${t.lead ? '<span class="lead">LEAD</span>' : ''}${av(t)}<div class="stNm">${esc(t.name)} ${ai}</div><div class="stTi">${esc(t.title)}</div>
      <div class="stNote">${viaHtml(t)}</div>${t.tech ? techLine('seat ' + t.tech.seat) : ''}<div class="turn">${t.speaking ? 'Speaking now' : t.next ? 'Next' : ''}</div>${t.skip ? `<div class="stNote">${esc(t.skip)}</div>` : ''}</div>`).join(''));
    put($e('stMeetAgenda'), `<b>Agenda:</b> ${esc(d.agenda)}`);
    const log = $e('stMeetLog'); if (fresh) log.innerHTML = '';
    const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60, have = log.querySelectorAll('[data-l]').length;
    meet.lines.slice(have).forEach(x => { const w = document.createElement('div'); w.dataset.l = x.id; w.style.display = 'contents'; w.innerHTML = msgHtml(x); log.appendChild(w); });
    if (stick || fresh) log.scrollTop = log.scrollHeight;
    if (meet.to === null) meet.to = (d.tiles || []).filter(t => t.answers).map(t => t.id);
    put($e('stMeetTo'), d.ended ? '' : `<span class="stNote">Who answers:</span>${(d.tiles || []).filter(t => !t.gone).map(t => `<label class="stCk" style="margin:0"><input type="checkbox" class="stMtTo" value="${esc(t.id)}" ${meet.to.includes(t.id) ? 'checked' : ''}> ${esc(t.name)}</label>`).join('')}`);
    put($e('stMeetAsks'), (d.asks || []).map(a => `<div class="stAsk"><span class="stTag">Needs your signature</span> <b>${esc(a.name)}</b> asks to use <b>${esc(a.tool)}</b><code>${esc(a.what)}</code><div class="stBtns"><button class="stBtn go" data-act="ask" data-key="ask:${esc(a.id)}" data-a="once">Sign</button><button class="stBtn ghost" data-act="ask" data-key="ask:${esc(a.id)}" data-a="deny">Decline</button></div></div>`).join(''));
    put($e('stMeetBtns'), d.ended ? '<span class="stNote">This meeting has ended. Its outcome is in your Inbox.</span>' : `<button class="stBtn" data-act="meet_act" data-a="meet_hold">Hold on</button><button class="stBtn" data-act="meet_act" data-a="meet_minutes">Write the minutes</button>
      <button class="stBtn" data-act="meet_act" data-a="meet_plan">Wrap up: make the plan</button><button class="stBtn bad" data-act="meet_act" data-a="meet_end">End meeting</button><span class="stNote">${d.busy ? 'Someone is speaking...' : ''}</span>`);
    const mn = d.minutes || {}, dr = d.draft;
    const sideKey = JSON.stringify([mn, dr && [dr.state, dr.by, dr.error, dr.yaml, dr.holds], d.handoff, d.ended]);
    if (meet.sideKey !== sideKey) {
      meet.sideKey = sideKey;
      $e('stMeetSide').innerHTML = `<h2>Minutes and plan</h2><div class="stH3" style="margin-top:4px">So far</div>
        ${(mn.attendees || []).map(a => `<div style="font-size:12.5px;margin-bottom:6px"><b>${esc(a.name)}</b> <span class="stNote">${esc(a.title)} · spoke ${num(a.turns)} time${a.turns === 1 ? '' : 's'}</span>${a.last ? `<div class="stNote">${esc(a.last)}</div>` : ''}</div>`).join('')}
        <p class="stNote">You spoke ${num(mn.you)} time${mn.you === 1 ? '' : 's'}. This list is read straight from the transcript.</p>
        ${mn.text ? `<div class="stH3">Minutes, written by ${esc(mn.by)} ${ai}</div><div class="stBody" style="font-size:13px">${esc(mn.text)}</div>` : ''}
        <div class="stH3">Plan</div>${d.handoff ? `<p class="stNote">Saved as <b>Handoff\\${esc(d.handoff)}</b>. Nothing was started from here.</p>` : ''}
        ${!dr ? (d.handoff ? '' : '<p class="stNote">No plan yet. "Wrap up: make the plan" asks the lead to write the work order the meeting agreed on. You read it before it is saved.</p>')
          : dr.state === 'working' ? `<p class="stNote">${esc(dr.by)} is writing the plan...</p>`
          : dr.state === 'failed' ? `<p class="stErr">${esc(dr.error)}</p><div class="stBtns"><button class="stBtn ghost" data-act="meet_act" data-a="meet_plan_drop">Drop</button></div>`
          : `<p class="stNote">Written by ${esc(dr.by)} ${ai}. Read it, change it if needed, then save. Saving checks it and puts it in the Handoff folder; it starts nothing.</p><textarea id="stMeetYaml" rows="12" style="font:11.5px/1.45 ui-monospace,Consolas,monospace">${esc(dr.yaml)}</textarea>
             ${(dr.holds || []).length ? `<p class="stNote">In use right now: ${dr.holds.map(esc).join('; ')}</p>` : ''}<div class="stBtns"><button class="stBtn go" data-act="meet_plan_save">Save the plan</button><button class="stBtn ghost" data-act="meet_act" data-a="meet_plan_drop">Drop</button></div>`}`;
    }
  }
  const viaHtml = t => t.brain ? 'via ' + esc(t.brain.short) + (t.brain.shared > 1 ? ' (shared, they take turns)' : '') : '';
  const meetList = () => ((meet.list || {}).meetings || []).map(x => `<button class="stMail" data-act="meet_open" data-room="${esc(x.room)}"><div class="stMh"><b>${esc(x.name)}</b><span class="tm">${esc(when(x.called))}</span></div>
    <div class="stPv">${esc(x.agenda)}</div><div style="margin-top:4px"><span class="stStage ${x.ended ? '' : 'ready'}">${x.ended ? 'Ended' : x.busy ? 'Someone is speaking' : 'Open'}</span> <span class="stNote">${num(x.n)} people${x.handoff ? ' · plan saved' : ''}</span></div></button>`).join('')
    || '<p class="stNote">No meetings yet.</p>';

  // ---------------------------------------------------------------- shell, loading, clicks
  function shell() {
    const w = $e('stWrap'); if (!w) return;
    w.classList.toggle('tech', tech);
    const ib = (T && T.inbox) || {};
    put($e('stRail'), `<button class="${tab === 'team' ? 'on' : ''}" data-act="tab" data-tab="team">Team <span>${T ? num(T.n) : ''}</span></button>
      <button class="${tab === 'inbox' ? 'on' : ''}" data-act="tab" data-tab="inbox">Inbox ${ib.sign ? `<span class="stBadge" title="need your signature">${num(ib.sign)}</span>` : ib.unread ? `<span>${num(ib.unread)}</span>` : ''}</button>
      <button class="${tab === 'meeting' ? 'on' : ''}" data-act="tab" data-tab="meeting">Board Room</button><button class="${tab === 'chat' ? 'on' : ''}" data-act="tab" data-tab="chat">Chat</button><button class="${tab === 'org' ? 'on' : ''}" data-act="tab" data-tab="org">Org chart</button>
      <button class="hire ${tab === 'hire' ? 'on' : ''}" data-act="tab" data-tab="hire">+ Hire</button>
      <label class="stTog" style="margin:10px 4px 0"><span class="stSw"></span>Show tech names<input type="checkbox" id="stTechCk" ${tech ? 'checked' : ''} hidden></label>
      <div class="stFoot"><b>Your staff are AI helpers</b> running on your own equipment. They ask before they change anything.</div>`);
  }
  async function load(fresh) {
    if (!isOn() && !fresh) return;
    try {
      load.n = (load.n || 0) + 1;
      if (tab === 'team' || !T || load.n % 5 === 0) { T = await get({view: 'team'}); if (T.on === false) { const b = document.querySelector('nav button[data-page="staff"]'); if (b && b.getAttribute('aria-current') !== 'page') b.hidden = true; } if (!load.once) { load.once = true; tech = !!T.tech; } }
      if (tab === 'team') drawTeam();
      else if (tab === 'hire') { if (!OPT) OPT = await get({view: 'hire'}); if (!W) W = newW(''); if (fresh) drawHire(); }
      else if (tab === 'inbox') { const j = await get({view: 'inbox'}); box.items = j.items; box.counts = j.counts; drawInbox(); if (box.rep && !$e('stBoxRead')._h) drawReport(); }
      else if (tab === 'chat') {
        chat.people = await get({view: 'chats'});
        if (!chat.id && chat.people.people.length) chat.id = chat.people.people[0].id;
        if (chat.id) { const j = await get({view: 'chat', id: chat.id, after: fresh ? 0 : chat.last}); if (fresh) chat.lines = []; chat.lines = chat.lines.concat(j.lines || []); chat.last = j.last; chat.data = j; }
        drawChat(fresh);
      } else if (tab === 'org') { ORG = await get({view: 'org'}); drawOrg();
      } else if (tab === 'meeting') {
        if (meet.room) { const j = await get({view: 'meeting', room: meet.room, after: fresh ? 0 : meet.last}); if (fresh) meet.lines = []; meet.lines = meet.lines.concat(j.lines || []); meet.last = j.last; meet.data = j; }
        else meet.list = await get({view: 'meetings'});
        drawMeet(fresh);
      }
      shell();
    } catch (e) { if (fresh) put($e('stMain'), `<p class="stErr">${esc(e.message)}</p>`); }
  }
  async function go(t) { tab = t; const m = $e('stMain'); m._h = null; m.innerHTML = ''; chat.sideKey = meet.sideKey = null; if (t === 'hire' && !W) { OPT = null; } shell(); await load(true); if (t === 'hire') drawHire(); }
  async function openChat(id) { chat.id = id; chat.last = 0; chat.lines = []; chat.data = null; chat.sideKey = null; if (tab !== 'chat') await go('chat'); else await load(true); const x = $e('stChatText'); if (x) x.focus(); }
  async function chatSend() { const x = $e('stChatText'), t = x.value.trim(); if (!t || busy || !chat.id) return; busy = true; const r = await post({action: 'say', id: chat.id, text: t}, true); busy = false; if (r) { x.value = ''; if (!r.asked.length) say(r.message, true); await load(); } }
  async function meetSay() { const x = $e('stMeetText'), t = x.value.trim(); if (!t || busy) return; busy = true; const r = await post({action: 'meet_say', room: meet.room, text: t, to: meet.to}, true); busy = false; if (r) { x.value = ''; await load(); } }

  async function click(e) {
    const tg = e.target.closest('.stTog'); if (tg) { e.preventDefault(); tech = !tech; shell(); post({action: 'tech', on: tech}, true); return; }
    const b = e.target.closest('[data-act]'); if (!b || busy) return;
    const a = b.dataset.act, id = b.dataset.id;
    if (a === 'dlg_bg') { if (e.target === b) { dlg = null; drawDlg(); } return; }
    if (a === 'tab') return go(b.dataset.tab);
    if (a === 'copy') { const p = b.closest('.stAtt').querySelector('pre'); try { await navigator.clipboard.writeText(p.textContent); say('Copied.'); } catch (x) { say('Could not copy.', true); } return; }
    // team
    if (a === 'chat') { dlg = null; drawDlg(); return openChat(id); }
    if (a === 'task' || a === 'more') return openDlg(a, id);
    if (a === 'promote' || a === 'transfer' || a === 'edit') return openDlg(a, id);
    if (a === 'dlg') return openDlg(b.dataset.kind, dlg.id);
    if (a === 'dlg_close') { dlg = null; return drawDlg(); }
    if (a === 'break') { if (await post({action: 'break', id, on: b.dataset.on === '1'})) load(); return; }
    if (a === 'put_on') { if (await post({action: 'put_on_staff', agent: id})) load(); return; }
    if (a === 'hire_with') { OPT = null; W = newW(id); return go('hire'); }
    if (a === 'rehire') { if (await post({action: 'rehire', id})) load(); return; }
    if (a === 'rewrite_job') { if (await post({action: 'rewrite_job', id})) load(); return; }
    if (a === 'meet_new') { meet.room = ''; return go('meeting'); }
    if (a === 'reviewer_go') { if (await post({action: 'reviewer_set', id: $e('stReviewer').value})) load(); return; }
    if (a === 'task_go') { const r = await post({action: 'task', id: dlg.id, goal: $e('stTaskGoal').value, allow: $e('stTaskAllow').checked, workload: $e('stTaskWl') ? $e('stTaskWl').value : ''}); if (r) { dlg = null; drawDlg(); load(); } return; }
    if (a === 'promote_go') { if (await post({action: 'promote', id: dlg.id, brain: b.dataset.seat})) { dlg = null; drawDlg(); load(); } return; }
    if (a === 'transfer_go') { if (await post({action: 'transfer', id: dlg.id, desk: b.dataset.desk})) { dlg = null; drawDlg(); load(); } return; }
    if (a === 'retire_go') { if (await post({action: 'retire', id: dlg.id})) { dlg = null; drawDlg(); load(); } return; }
    if (a === 'edit_go') {
      const hv = $e('stEdHours').value;
      const r = await post({action: 'edit', id: dlg.id, title: $e('stEdTitle').value, dept: $e('stEdDept').value, head: $e('stEdHead').checked, hours: hv === 'custom' ? $e('stEdCustom').value.trim() : hv,
        permissions: {tools: $e('stEdTools').value, climb_to: $e('stEdClimb').value, money: $e('stEdMoney').value}, skills: [...document.querySelectorAll('#stWrap .stEdSkill')].filter(c => c.checked).map(c => c.value),
        ...(document.querySelector('#stWrap .stEdWLoad') ? {workloads: [...document.querySelectorAll('#stWrap .stEdWLoad')].filter(c => c.checked).map(c => c.value)} : {})});
      if (r) { dlg = null; drawDlg(); load(); } return;
    }
    // hire
    if (a === 'wset') { wRead(); W[b.dataset.k] = b.dataset.v; W.touched[b.dataset.k] = true; return drawHire(); }
    if (a === 'wperm') { wRead(); W.permissions[b.dataset.k] = b.dataset.v; return drawHire(); }
    if (a === 'wjob') { wRead(); W.job = W.job === b.dataset.v && W.charge ? '' : b.dataset.v; const j = wJob(); if (j) { W.skills = (j.skills || []).slice(); if (!W.touched.dept) W.dept = j.dept || ''; if (!W.brain || !W.touched.brain) W.brain = 'auto'; } return drawHire(); }
    if (a === 'wcharge') { wRead(); W.charge = W.charge === b.dataset.v ? '' : b.dataset.v; const j = wJob(); if (j) { if (!W.skills.length) W.skills = (j.skills || []).slice(); if (!W.touched.dept) W.dept = j.dept || ''; } return drawHire(); }
    if (a === 'wlook') { wRead(); if (b.dataset.v === 'reroll') W.look_seed = String(Math.floor(Math.random() * 1e9) + 1); else { W.look_style = b.dataset.v; } busy = true; await wCheck(); busy = false; W.errors = (W.errors || []).filter(e => (FIELD_STEP[e.field] || 7) < W.step); return drawHire(); }
    if (a === 'speak_line') { const x = chat.lines.find(l => String(l.id) === b.dataset.l); if (x) speak(x.emp, x.text); return; }
    if (a === 'speak_rep') { const f = (box.rep || {}).from || {}; if (f.id) speak(f.id, box.rep.body); return; }
    if (a === 'look_new') { const r = await post({action: 'look', id: dlg.id, reroll: true, style: b.dataset.v || undefined}); if (r) { await load(); drawDlg(); } return; }
    if (a === 'voice_set') { const r = await post({action: 'voice', id: dlg.id, on: b.dataset.v === 'on'}); if (r) { await load(); drawDlg(); } return; }
    if (a === 'wback') { wRead(); W.step = Math.max(1, W.step - 1); return drawHire(); }
    if (a === 'wstep') { wRead(); const n = +b.dataset.n; if (n < W.step) { W.step = n; drawHire(); } return; }
    if (a === 'wnext') {
      wRead(); if (W.step === 2 && !W.brain) W.brain = 'auto';
      busy = true; const ok = await wCheck(); busy = false;
      if (ok) { W.step = Math.min(7, W.step + 1); if (W.step === 7) { busy = true; await wCheck(); busy = false; } }
      return drawHire();
    }
    if (a === 'whire') { wRead(); busy = true; const r = await post(Object.assign({action: 'hire'}, wBody())); busy = false; if (r) { W = null; OPT = null; T = null; return openChat(r.id); } return; }
    // inbox
    if (a === 'folder') { box.folder = b.dataset.f; return drawInbox(); }
    if (a === 'open') return openReport(b.dataset.key);
    if (a === 'raw') { box.raw = !box.raw; return drawReport(); }
    if (a === 'rep_mode') { box.mode = b.dataset.m; return drawReport(); }
    if (a === 'rep') {
      const x = b.dataset.a, key = box.key;
      if (['reply', 'forward', 'redo'].includes(x)) { box.mode = x; drawReport(); const t = $e('stRepText'); if (t) t.focus(); return; }
      if (x === 'signoff' && box.rep.signoff_note) { box.mode = 'signoff'; return drawReport(); }
      const body = x === 'sign_session' ? {action: 'sign', key, answer: 'session'} : {action: x, key};
      if (await post(body)) { if (['sign', 'sign_session', 'decline'].includes(x) && key.startsWith('ask:')) { box.rep = null; box.key = ''; $e('stBoxRead')._h = null; await load(); } else { await load(); await openReport(key); } }
      return;
    }
    if (a === 'rep_send') {
      const x = b.dataset.a, key = box.key, t = ($e('stRepText') || {}).value || '';
      const body = x === 'reply' ? {action: 'reply', key, text: t} : x === 'forward' ? {action: 'forward', key, to: ($e('stRepTo') || {}).value, note: t} : x === 'redo' ? {action: 'redo', key, reason: t} : {action: 'signoff', key, force: true};
      if (x === 'reply' && !t.trim()) return say('Write the reply first.', true);
      if (await post(body)) { box.mode = ''; await load(); await openReport(key); } return;
    }
    if (a === 'ask') { if (await post({action: b.dataset.a === 'deny' ? 'decline' : 'sign', key: b.dataset.key, answer: b.dataset.a})) load(); return; }
    // chat
    if (a === 'chat_send') return chatSend();
    if (a === 'sug') { if (await post({action: b.dataset.save === '1' ? 'suggest_save' : 'suggest_drop', id: chat.id, sid: b.dataset.sid})) load(); return; }
    if (a === 'notes_set') { if (await post({action: 'notes_set', id: chat.id, text: $e('stNotes').value})) load(); return; }
    if (a === 'note_add') { if (await post({action: 'note_save', id: chat.id, text: $e('stNoteAdd').value})) load(); return; }
    if (a === 'skill_make') { if (await post({action: 'make_skill', id: chat.id, name: $e('stSkName').value, text: $e('stSkText').value})) { chat.sideKey = null; load(); } return; }
    // meetings
    if (a === 'meet_call') {
      const r = await post({action: 'meet_call', name: $e('stMtName').value, agenda: $e('stMtAgenda').value, attendees: [...document.querySelectorAll('#stWrap .stMtWho')].filter(c => c.checked).map(c => c.value), open: $e('stMtOpen').checked});
      if (r) { meet = {room: r.room, last: 0, lines: [], data: null, list: null, to: null}; go('meeting'); } return;
    }
    if (a === 'meet_open') { meet = {room: b.dataset.room, last: 0, lines: [], data: null, list: meet.list, to: null}; return go('meeting'); }
    if (a === 'meet_back') { meet.room = ''; meet.data = null; return go('meeting'); }
    if (a === 'meet_say') return meetSay();
    if (a === 'meet_act') { if (await post({action: b.dataset.a, room: meet.room})) load(); return; }
    if (a === 'meet_plan_save') { if (await post({action: 'meet_plan_save', room: meet.room, yaml: $e('stMeetYaml').value})) load(); return; }
  }

  function add() {
    if ($e('staff')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'staff'; b.textContent = 'Staff';
    const after = nav.querySelector('button[data-page="room"]') || nav.querySelector('button[data-page="chat"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'staff';
    s.innerHTML = `<style>${CSS}</style><div id="stWrap"><div class="stGrid"><div class="stRail" id="stRail"></div><div id="stMain"></div></div><div id="stDlgBox" hidden></div></div>`;
    (document.querySelector('main') || document.body).appendChild(s);
    const w = $e('stWrap');
    w.addEventListener('click', e => { click(e).catch(x => say(x.message, true)); });
    w.addEventListener('change', e => {
      const t = e.target;
      if (t.classList.contains('stMtTo')) meet.to = [...document.querySelectorAll('#stWrap .stMtTo')].filter(c => c.checked).map(c => c.value);
      else if (W && tab === 'hire') { if (t.id === 'stWDept') W.touched.dept = true; wRead(); if (t.id === 'stWDept') drawHire(); }
    });
    w.addEventListener('input', e => { if (W && tab === 'hire' && e.target.id === 'stWName') { W.name = e.target.value; } });
    w.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'stChatText') { e.preventDefault(); chatSend(); }
      else if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'stMeetText') { e.preventDefault(); meetSay(); }
      else if (e.key === 'Escape' && dlg) { dlg = null; drawDlg(); }
    });
    nav.addEventListener('click', e => { if (e.target.dataset && e.target.dataset.page === 'staff') setTimeout(() => load(true), 0); });
    shell(); load(true);
  }
  function start() { add(); setInterval(() => { if (!dlg && tab !== 'hire') load(); }, 3000); }
  window.lbStaff = {go, open: openChat};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
