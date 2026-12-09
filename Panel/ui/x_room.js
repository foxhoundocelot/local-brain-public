// x_room.js - TALK > Board Rooms (parts\90s_room.py + 90u_board.py + 90x_room_tools.py; AI Room Dec 1 2026, Board Rooms Dec 3).
// Saved rooms where the owner and a team of AI seats talk together: presets and custom rooms, Debate, pictures, Dispatch, and
// (Dec 4) Tools: seats that work on the PC and ask first (Allow once / Allow for this session / Deny).
// Dec 4 layout: rooms list with their headers on the left, a big chat in the middle, status on the right (seats, what each one is
// doing, Stop, Tools, room options). Inside the Chat window (ROOM / THOTH heads) only the middle column shows.
(function () {
  const $e = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const say = (m, bad) => { if (typeof toast === 'function') toast(m, bad); };
  const isOn = () => { const w = $e('rmWrap'); return !!w && w.offsetParent !== null; };
  const COL = {[window.LB_OWNER_ID || 'owner']: '#FF9900',      // the owner's colour (id from the install, Dec 4 modular-core)
                minerva: '#99CCFF', thoth: '#CC99CC', eyes: '#7FD8B0', claude: '#FFCC99', nemotron: '#99CC66', openrouter: '#66CCCC', groq: '#FF9966', cerebras: '#CC6699', gemini: '#6699FF', 'agy-opus': '#E0A070', 'agy-sonnet': '#C9B26B', fable: '#F2B8D0', opus: '#FFB37A', sonnet: '#E8D29A', gempro: '#4FC3F7', carbon: '#8FA3FF', hydrogen: '#5CE1E6', gpt: '#3CC59A', room: '#6E6A80'};
  let room = localStorage.getItem('lbRoom') || 'main', last = 0, D = null, busy = false, askSeen = '';
  const put = (el, html) => { if (el._h !== html) { el._h = html; el.innerHTML = html; } };      // redraw only on a change: a redraw under the mouse eats the click
  const open = {};                                                                                 // seats whose step list is open

  function add() {
    if ($e('room')) return;
    const nav = document.querySelector('nav'); if (!nav) return;
    const b = document.createElement('button'); b.dataset.page = 'room'; b.textContent = 'Board Rooms';
    const after = nav.querySelector('button[data-page="chat"]'); nav.insertBefore(b, after ? after.nextSibling : null);
    const s = document.createElement('section'); s.id = 'room';
    s.innerHTML = `<style>
      section#room{max-width:none}
      #rmWrap .rmGrid{display:grid;grid-template-columns:var(--rmLW,240px) minmax(0,1fr) var(--rmRW,280px);gap:12px;height:calc(100vh - 150px);min-height:560px}
      #rmWrap .rmCol{min-height:0;display:flex;flex-direction:column;gap:10px}
      #rmWrap .rmCol > .card{margin:0}
      #rmWrap .rmL,#rmWrap .rmR{overflow-y:auto;padding-right:2px}
      #rmWrap .rmHead{display:flex;align-items:center;gap:8px}
      #rmWrap .rmHead h3{margin:0;font-size:15px;flex:1}
      #rmWrap .rmRooms{display:flex;flex-direction:column;gap:6px}
      #rmWrap .rmRoom{display:block;width:100%;text-align:left;background:var(--panel);border:1px solid var(--line,#444);border-left:3px solid transparent;border-radius:6px;padding:8px 10px;cursor:pointer;color:inherit;font:inherit}
      #rmWrap .rmRoom:hover{background:var(--panel2)}
      #rmWrap .rmRoom.cur{border-left-color:#FF9900;background:var(--panel2)}
      #rmWrap .rmRoom b{display:block;font-size:14px}
      #rmWrap .rmRoom .rmBr{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:12px;color:var(--dim);margin-top:2px;line-height:1.35}
      #rmWrap .rmRoom .rmMeta{display:flex;gap:6px;flex-wrap:wrap;margin-top:5px;font-size:11px;color:var(--dim);align-items:center}
      #rmWrap .rmBadge{font-size:11px;border-radius:8px;padding:0 6px;border:1px solid currentColor}
      #rmWrap .rmBadge.ask{color:#FFCC66;font-weight:600}
      #rmWrap .rmBadge.tools{color:#7FD8B0}
      #rmWrap .rmBadge.run{color:#99CCFF}
      #rmWrap .rmTitle{display:flex;gap:10px;align-items:flex-start}
      #rmWrap .rmTitle h2{margin:0;font-size:18px}
      #rmWrap .rmTitle .rmTB{flex:1;min-width:0}
      #rmWrap #rmBrief{margin:3px 0 0;color:var(--dim);font-size:13px}
      #rmWrap .rmLogCard{flex:1;min-height:0;display:flex;padding:0}
      #rmWrap #rmLog{flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:10px;padding:14px 16px}
      #rmWrap .rmMsg{max-width:min(90ch,92%);border-left:3px solid var(--c);padding:2px 0 2px 10px}
      #rmWrap .rmMsg.me{align-self:flex-end;border-left:0;border-right:3px solid var(--c);padding:2px 10px 2px 0;text-align:right}
      #rmWrap .rmMsg .who{font-size:12px;font-weight:600;color:var(--c)}
      #rmWrap .rmMsg .txt{white-space:pre-wrap;line-height:1.5;overflow-wrap:anywhere;text-align:left}
      #rmWrap .rmNote{align-self:center;font-size:12px;opacity:.7;text-align:center;max-width:80ch}
      #rmWrap .rmNote.rmPull{opacity:.95;text-align:left;max-width:95%;white-space:pre-wrap;border-left:3px solid #6E6A80;padding-left:8px}
      #rmWrap .rmNote.rmPull summary{cursor:pointer;white-space:normal}
      #rmWrap .rmNote.rmPull .rmDoc{white-space:pre-wrap;max-height:50vh;overflow:auto;margin:6px 0 0;font-size:12px}
      #rmWrap .rmAt{color:#FFCC99;font-weight:600}
      #rmWrap .rmAsks{display:flex;flex-direction:column;gap:8px} #rmWrap .rmAsks:empty{display:none}
      #rmWrap .rmAsk{border:1px solid #FFCC66;border-left:4px solid #FFCC66;border-radius:6px;padding:10px 12px;background:rgba(255,204,102,.07)}
      #rmWrap .rmAsk .q{font-weight:600}
      #rmWrap .rmAsk code{display:block;white-space:pre-wrap;overflow-wrap:anywhere;font-family:ui-monospace,Consolas,monospace;font-size:12.5px;background:#0f161e;border:1px solid var(--line);border-radius:5px;padding:6px 8px;margin:6px 0;max-height:160px;overflow:auto}
      #rmWrap .rmAsk .rmRow{margin-top:4px}
      #rmWrap .rmSend{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:end}
      #rmWrap .rmSend textarea{width:100%;box-sizing:border-box;resize:vertical;min-height:84px;font-size:14px;line-height:1.45}
      #rmWrap .rmSend .btn{height:44px}
      #rmWrap .rmBar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-variant-numeric:tabular-nums}
      #rmWrap .rmPaused{color:#FFCC66;font-weight:600}
      #rmWrap .rmSeats{display:flex;flex-direction:column;gap:6px}
      #rmWrap .rmSeat{border:1px solid var(--line,#444);border-radius:6px;padding:6px 8px}
      #rmWrap .rmSeat.off{opacity:.55}
      #rmWrap .rmSeat.work{border-color:#99CCFF}
      #rmWrap .rmSeat.asks{border-color:#FFCC66}
      #rmWrap .rmSeatTop{display:flex;gap:7px;align-items:center}
      #rmWrap .rmSeatTop label{display:flex;gap:7px;align-items:center;cursor:pointer;flex:1;min-width:0}
      #rmWrap .rmSeatTop label b{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      #rmWrap .rmSeatTop .btn{padding:2px 7px}
      #rmWrap .rmDot{width:9px;height:9px;border-radius:50%;display:inline-block;flex:none}
      #rmWrap .rmDot.pulse{box-shadow:0 0 0 3px rgba(153,204,255,.25)}
      #rmWrap .rmTag{font-size:11px;border:1px solid currentColor;border-radius:8px;padding:0 6px;opacity:.8}
      #rmWrap .rmSeatSt{font-size:12px;color:var(--dim);margin:4px 0 0 16px}
      #rmWrap .rmSteps{font-size:11.5px;color:var(--dim);margin:4px 0 0 16px;font-family:ui-monospace,Consolas,monospace;display:grid;gap:2px}
      #rmWrap .rmSteps div{overflow-wrap:anywhere}
      #rmWrap .rmSec{font-size:12px;text-transform:none;color:var(--dim);margin:0 0 6px}
      #rmWrap .rmOpt{display:grid;gap:8px}
      #rmWrap .rmOpt label{display:flex;gap:7px;align-items:center;cursor:pointer;font-size:13px}
      #rmWrap .rmOpt select{width:auto}
      #rmWrap .rmTools input[type=text]{font-size:12px;padding:5px 8px}
      #rmWrap .rmToolsOn{color:#7FD8B0;font-weight:600}
      #rmWrap .rmBox{border-top:1px solid var(--line,#444);margin-top:10px;padding-top:10px;display:grid;gap:8px}
      #rmWrap .rmBox[hidden]{display:none}
      #rmWrap .rmBox label{display:grid;gap:3px;font-size:12px}
      #rmWrap .rmBox input[type=text], #rmWrap .rmBox textarea, #rmWrap .rmBox select{width:100%;box-sizing:border-box}
      #rmWrap .rmRow{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
      #rmWrap .rmLibs{display:flex;gap:4px 14px;flex-wrap:wrap} #rmWrap .rmLibs label{display:flex;gap:6px;align-items:center;font-size:13px}
      #rmWrap .rmRoles{display:grid;grid-template-columns:auto 1fr;gap:6px 10px;align-items:center}
      #rmWrap #rmYaml{font-family:ui-monospace,Consolas,monospace;font-size:12px;line-height:1.4;min-height:200px;resize:vertical}
      #rmWrap .rmPend{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px} #rmWrap .rmPend:empty{display:none}
      #rmWrap .rmChip{display:flex;gap:6px;align-items:center;border:1px solid var(--line,#444);border-radius:8px;padding:3px 6px;font-size:12px}
      #rmWrap .rmChip img{width:34px;height:34px;object-fit:cover;border-radius:4px}
      #rmWrap .rmPic{display:block;max-width:220px;max-height:160px;border-radius:6px;margin-top:6px;border:1px solid var(--line,#444)}
      #rmWrap .rmMsg.me .rmPic{margin-left:auto}
      #rmWrap #rmPick{width:auto;min-width:140px;display:none}
      @media (max-width:1250px){#rmWrap .rmGrid{grid-template-columns:var(--rmLW,220px) minmax(0,1fr);height:auto} #rmWrap .rmC{height:calc(100vh - 150px);min-height:560px} #rmWrap .rmR{grid-column:1/-1;overflow:visible}}
      @media (max-width:860px){#rmWrap .rmGrid{grid-template-columns:1fr} #rmWrap .rmL{max-height:240px}}
      /* inside the Chat window: the middle column only */
      #lbConv.rmIn > :not(#lbConvTop):not(#rmWrap), #lbConv.rmIn #lbWhoChip, #lbConv.rmIn #lbMeter{display:none!important}
      #rmWrap.in{flex:1;min-height:0;display:flex;flex-direction:column;padding:10px 14px 14px;overflow:hidden}
      #rmWrap.in .rmGrid{display:flex;flex:1;min-height:0;height:auto}
      #rmWrap.in .rmL, #rmWrap.in .rmR{display:none}
      #rmWrap.in .rmC{flex:1;height:auto;min-height:0}
      #rmWrap.in > .card{margin:0} #rmWrap.in .rmC > .card{padding:8px 12px}
      #rmWrap.in #rmPick{display:inline-block}
      #rmWrap.in .rmSend textarea{min-height:44px}
      #rmWrap.solo #rmPick, #rmWrap.solo .rmBox, #rmWrap.solo #rmBrief, #rmWrap.solo #rmSetBtn{display:none}</style>
      <div id="rmWrap"><div class="rmGrid">
      <aside class="rmCol rmL" aria-label="Board Rooms">
        <div class="rmHead"><h3>Board Rooms</h3><button class="btn sm go" id="rmNew" title="A new room for one kind of work: its own seats, roles, libraries and project folder">+ New</button></div>
        <div class="card rmBox" id="rmNewBox" hidden style="margin:0;border-top:1px solid var(--line)">
          <label>Kind of room<select id="rmNewPreset"></select></label>
          <label>Name<input type="text" id="rmNewName" maxlength="60" placeholder="Empty = the preset's name"></label>
          <label>What this room is for (its header; the seats are told this)<textarea id="rmNewBrief" rows="3" maxlength="600" placeholder="Empty = the preset's text"></textarea></label>
          <div class="rmRow"><button class="btn sm go" id="rmNewGo">Create room</button><button class="btn sm quiet" id="rmNewNo">Cancel</button></div>
          <span class="small dim">Seats, roles, libraries and Tools can be changed afterwards. Debate and Tools start off.</span>
        </div>
        <div class="rmRooms" id="rmRooms"></div>
      </aside>
      <div class="rmCol rmC">
        <div class="card" style="padding:10px 14px">
          <div class="rmTitle"><div class="rmTB"><h2 id="rmName">Board Rooms</h2><p id="rmBrief"></p></div><b id="rmSolo" hidden></b>
            <select id="rmPick" aria-label="Room"></select>
            <button class="btn sm quiet" id="rmSetBtn">Room settings</button><button class="btn sm" id="rmPause">Pause</button></div>
          <div class="rmBox" id="rmSetBox" hidden></div>
        </div>
        <div class="card rmLogCard"><div id="rmLog" aria-live="polite"></div></div>
        <div class="rmAsks" id="rmAsks" aria-live="assertive"></div>
        <div class="card" style="padding:10px 14px">
          <div class="rmBox" id="rmDraft" hidden style="border-top:0;margin:0 0 10px;padding-top:0"></div>
          <div class="rmPend" id="rmPend"></div>
          <div class="rmSend"><textarea id="rmText" rows="3" placeholder="Message the room. Enter sends, Shift+Enter makes a new line. @name asks one seat, @all every ticked seat." aria-label="Message the room"></textarea>
            <button class="btn go" id="rmGo">Send</button></div>
          <div class="rmBar small" style="margin-top:8px"><button class="btn sm quiet" id="rmAttach" title="Attach up to 4 pictures to your next message. You can also paste a screenshot into the message box.">Attach picture</button><input type="file" id="rmFile" accept="image/png,image/jpeg,image/webp,image/bmp" multiple hidden>
            <button class="btn sm quiet" id="rmPath" title="Attach a picture that is already on this PC, by its path inside C:\\LocalAI">From a path</button>
            <span class="rmRow"><button class="btn sm" id="rmDisp" title="One seat writes the work order the room agreed on. You read it, then save it as a checked hand-off file. Nothing is started.">Dispatch plan</button><select id="rmDispBy" aria-label="Who writes the work order" style="width:auto"></select></span>
            <span id="rmState" class="dim"></span><span id="rmCapBtns" class="rmRow"></span></div>
          <p class="small dim" style="margin:6px 0 0"><span id="rmHint">A plain message goes to Minerva only.</span> <b>PULL SHOTS newest</b>, <b>PULL NOTES kc</b> (alone on a line) fetch playtest files for every seat.</p>
        </div>
      </div>
      <aside class="rmCol rmR" aria-label="Room status">
        <div class="card rmTools" style="padding:10px 12px">
          <div class="rmSec">Tools</div>
          <label class="rmOpt" style="display:flex;gap:7px;align-items:center;cursor:pointer;font-size:13px" title="The Claude, Antigravity and GPT seats work on this PC like coding agents (files, commands, builds, the Local-Brain tools). They ask you before anything that needs permission."><input type="checkbox" id="rmTools"> <span id="rmToolsTxt">Seats may use tools (they ask first)</span></label>
          <div id="rmToolsMore" class="small dim" style="margin-top:6px"></div>
          <div class="rmRow" style="margin-top:6px"><input type="text" id="rmDir" placeholder="Project folder (empty = Workspace\\rooms\\<room>)" aria-label="Project folder" style="flex:1;min-width:0"><button class="btn sm quiet" id="rmDirGo">Set</button></div>
        </div>
        <div class="card" style="padding:10px 12px">
          <div class="rmHead" style="margin-bottom:6px"><div class="rmSec" style="margin:0;flex:1">Seats</div><span class="small dim" id="rmSeatHint">tick = in this room</span></div>
          <div class="rmSeats" id="rmSeats"></div>
        </div>
        <div class="card rmOpt" style="padding:10px 12px">
          <div class="rmSec" style="margin:0">Room options</div>
          <label title="Before Minerva or Thoth answers, the room looks up your message in your project pages, old chats, hand-offs and notes. Online and paid seats never get these."><input type="checkbox" id="rmLook"> Library look-up</label>
          <label title="Debate: ticked paid / plan seats may answer each other, up to the turn cap, then the room waits for you. Off unless you tick it. The Claude-plan seats still answer only when you name them."><input type="checkbox" id="rmDebate"> Debate</label>
          <label>AI-to-AI turns <select id="rmCap"></select></label>
          <div class="small dim" id="rmUse"></div>
        </div>
        <div class="card rmOpt" style="padding:10px 12px">
          <div class="rmSec" style="margin:0" title="Every Antigravity model on your Google AI plan. Pick the level each seat uses in this room; a new pick starts that seat's conversation fresh.">Antigravity models (this room)</div>
          <div class="rmOpt" id="rmAgy"></div>
        </div>
      </aside>
      </div></div>`;
    document.querySelector('main').appendChild(s);
    b.addEventListener('click', () => { leave(); setTimeout(() => load(true), 30); });
    $e('rmGo').onclick = send;
    $e('rmText').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
    $e('rmPause').onclick = () => post({action: D && D.paused ? 'continue' : 'pause'});
    $e('rmCap').onchange = e => post({action: 'cap', cap: +e.target.value});
    $e('rmLook').onchange = e => post({action: 'lookup', on: e.target.checked});
    $e('rmPick').onchange = e => pickRoom(e.target.value);
    $e('rmRooms').addEventListener('click', e => { const r = e.target.closest('button[data-room]'); if (r && r.dataset.room !== room) pickRoom(r.dataset.room); });
    $e('rmNew').onclick = () => {
      const b = $e('rmNewBox'); b.hidden = !b.hidden; $e('rmSetBox').hidden = true; if (b.hidden) return;
      $e('rmNewPreset').innerHTML = ((D && D.presets) || []).map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('') + '<option value="">Custom room (start empty)</option>';
      $e('rmNewName').focus();
    };
    $e('rmNewNo').onclick = () => { $e('rmNewBox').hidden = true; };
    $e('rmNewGo').onclick = async () => {
      const pid = $e('rmNewPreset').value, pr = ((D && D.presets) || []).find(p => p.id === pid);
      const n = $e('rmNewName').value.trim() || (pr ? pr.name : '');
      if (!n) { say('Give the room a name.', true); return; }
      if (await post({action: 'new', new: n, preset: pid, brief: $e('rmNewBrief').value.trim()}, true)) { $e('rmNewBox').hidden = true; $e('rmNewName').value = ''; $e('rmNewBrief').value = ''; }
    };
    $e('rmSetBtn').onclick = () => { const b = $e('rmSetBox'); b.hidden = !b.hidden; $e('rmNewBox').hidden = true; if (!b.hidden) settings(); };
    $e('rmSetBox').addEventListener('click', async e => {
      if (e.target.id === 'rmSetNo') { $e('rmSetBox').hidden = true; return; }
      if (e.target.id !== 'rmSetGo') return;
      const roles = {}; $e('rmSetBox').querySelectorAll('input[data-role]').forEach(i => { roles[i.dataset.role] = i.value.trim(); });
      const body = {action: 'room_set', name: $e('rmSetName').value.trim(), brief: $e('rmSetBrief').value.trim(), roles: Object.assign({}, D.roles, roles),
                    libs: [...$e('rmSetBox').querySelectorAll('input[data-lib]:checked')].map(i => i.dataset.lib)};
      if (await post(body)) { $e('rmSetBox').hidden = true; say('Room settings saved.'); }
    });
    $e('rmDebate').onchange = e => post({action: 'debate', on: e.target.checked});
    $e('rmAgy').addEventListener('change', e => { const s = e.target.closest('select[data-agy]'); if (s) post({action: 'agy_model', seat: s.dataset.agy, model: s.value}); });
    $e('rmTools').onchange = async e => {
      if (e.target.checked && !confirm('Turn Tools on for this room?\n\nThe Claude, Antigravity and GPT seats can then work on this PC (files, commands, builds, the Local-Brain tools). They ask you first for anything that needs permission, here in the room. Anyone signed in to the panel with your PIN can answer those questions.')) { e.target.checked = false; return; }
      post({action: 'tools', on: e.target.checked});
    };
    $e('rmDirGo').onclick = () => post({action: 'tools', workdir: $e('rmDir').value.trim()});
    $e('rmDir').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $e('rmDirGo').click(); } });
    $e('rmAsks').addEventListener('click', e => { const b = e.target.closest('button[data-ans]'); if (b) { b.disabled = true; post({action: 'ask_answer', ask: b.dataset.ask, answer: b.dataset.ans}); } });
    $e('rmCapBtns').addEventListener('click', e => { const b = e.target.closest('button[data-act]'); if (b) post({action: b.dataset.act}); });
    $e('rmAttach').onclick = () => $e('rmFile').click();
    $e('rmFile').onchange = async e => { for (const f of [...e.target.files]) await attach(f); e.target.value = ''; };
    $e('rmPath').onclick = () => { const p = prompt('Path of a picture inside C:\\LocalAI (png, jpg, webp, bmp):'); if (p && p.trim()) post({action: 'attach', path: p.trim()}); };
    $e('rmText').addEventListener('paste', e => {
      const pics = [...((e.clipboardData || {}).items || [])].filter(i => i.kind === 'file' && /^image\//.test(i.type)).map(i => i.getAsFile()).filter(Boolean);
      if (!pics.length) return; e.preventDefault(); pics.forEach(f => attach(f, 'pasted.' + (f.type.split('/')[1] || 'png').replace('jpeg', 'jpg')));
    });
    $e('rmPend').addEventListener('click', e => { const b = e.target.closest('button[data-un]'); if (b) post({action: 'unattach', f: b.dataset.un}); });
    $e('rmDisp').onclick = () => post({action: 'draft', by: $e('rmDispBy').value});
    $e('rmDraft').addEventListener('click', e => {
      const b = e.target.closest('button[data-d]'); if (!b) return;
      post(b.dataset.d === 'dispatch' ? {action: 'dispatch', yaml: $e('rmYaml').value} : {action: b.dataset.d});
    });
    $e('rmSeats').addEventListener('change', e => {
      if (e.target.type !== 'checkbox') return;
      post({action: 'seats', checked: [...$e('rmSeats').querySelectorAll('input[type=checkbox]:checked')].map(i => i.value)});
    });
    $e('rmSeats').addEventListener('click', e => {
      const st = e.target.closest('button[data-stop]'); if (st) { e.preventDefault(); post({action: 'stop_seat', seat: st.dataset.stop}); return; }
      const rs = e.target.closest('button[data-reset]'); if (rs) { e.preventDefault(); post({action: 'tool_reset', seat: rs.dataset.reset}); return; }
      const sp = e.target.closest('button[data-steps]'); if (sp) { e.preventDefault(); open[sp.dataset.steps] = !open[sp.dataset.steps]; if (D) draw(D); return; }
      const t = e.target.closest('[data-at]'); if (!t) return; e.preventDefault();
      const x = $e('rmText'); x.value = (x.value && !/\s$/.test(x.value) ? x.value + ' ' : x.value) + '@' + t.dataset.at + ' '; x.focus();
    });
  }

  const furl = f => '/api/x/room/file?room=' + encodeURIComponent(room) + '&f=' + encodeURIComponent(f);
  function attach(file, name) {
    return new Promise(done => {
      if (file.size > 8 * 1024 * 1024) { say('That picture is larger than 8 MB.', true); return done(false); }
      const rd = new FileReader();
      rd.onload = () => post({action: 'attach', name: name || file.name, data: rd.result}).then(done);
      rd.onerror = () => { say('The picture could not be read.', true); done(false); };
      rd.readAsDataURL(file);
    });
  }
  function settings() {
    if (!D) return;
    const on = D.seats.filter(s => s.checked);
    $e('rmSetBox').innerHTML = `<label>Room name<input type="text" id="rmSetName" maxlength="60" value="${esc(D.name)}"></label>
      <label>What this room is for (its header; the seats are told this)<textarea id="rmSetBrief" rows="2" maxlength="600">${esc(D.brief)}</textarea></label>
      <div><div class="small dim" style="margin-bottom:4px">Libraries Minerva and Thoth look things up in, for this room</div>
        <div class="rmLibs">${(D.libs_all || []).map(n => `<label><input type="checkbox" data-lib="${esc(n)}"${D.libs.includes(n) ? ' checked' : ''}> ${esc(n)}</label>`).join('') || '<span class="small dim">No libraries found.</span>'}</div></div>
      <div><div class="small dim" style="margin-bottom:4px">Role of each ticked seat in this room (optional, one line)</div>
        <div class="rmRoles">${on.map(s => `<label for="rmRole-${s.id}" style="display:block"><b>${esc(s.name)}</b></label><input type="text" id="rmRole-${s.id}" data-role="${s.id}" maxlength="200" value="${esc(D.roles[s.id] || '')}">`).join('') || '<span class="small dim">Tick a seat first.</span>'}</div></div>
      <div class="rmRow"><button class="btn sm go" id="rmSetGo">Save settings</button><button class="btn sm quiet" id="rmSetNo">Close</button></div>`;
  }

  function pickRoom(r) { localStorage.setItem('lbRoom', r); return switchTo(r); }
  function switchTo(r) { room = r; last = 0; $e('rmLog').innerHTML = ''; $e('rmSetBox').hidden = true; return load(true); }

  // ---------------------------------------------------------------- chat heads: the room inside the Chat window.
  // Two extra heads in the who-answers strip: ROOM (the AI Room as it is) and THOTH (a room of its own where only Thoth is
  // ticked, so a plain message goes straight to Thoth). The room's box moves into the conversation column and back.
  const HEADS = [['thoth', 'THOTH', '#CC99CC', 'lore', 'Thoth (big brain): a direct line, chat only', 'Thoth'],
                 ['room', 'ROOM', '#FF2BD6', 'helper', 'AI Room: you and several AIs in one chat', 'AI Room']];
  let inChat = '';
  function heads() {
    const w = $e('lbWho'); if (!w) return;
    HEADS.forEach(([id, label, col, kind, tip, name]) => {
      let h = w.querySelector(`button[data-rm="${id}"]`);
      if (!h) {
        h = document.createElement('button'); h.type = 'button'; h.dataset.rm = id; h.style.setProperty('--tc', col); h.title = tip; h.setAttribute('aria-label', tip);
        h.innerHTML = (window.LBBots ? LBBots.svg(kind, 34, {color: col, label: ''}) : '') + `<span>${label}</span><em>${name}</em>`;
        const rms = w.querySelectorAll('button[data-rm]'), at = rms.length ? rms[rms.length - 1] : w.querySelector('button[data-v]');      // right after Minerva: Thoth, then the room
        w.insertBefore(h, at ? at.nextSibling : null);
      }
      h.classList.toggle('cur', inChat === id); h.setAttribute('aria-pressed', inChat === id);
    });
    if (inChat) w.querySelectorAll('button[data-v].cur').forEach(x => { x.classList.remove('cur'); x.setAttribute('aria-pressed', 'false'); });
  }
  async function enter(id) {
    const conv = $e('lbConv'), wrap = $e('rmWrap'); if (!conv || !wrap) return;
    inChat = id; conv.appendChild(wrap); conv.classList.add('rmIn'); wrap.classList.add('in'); wrap.classList.toggle('solo', id === 'thoth');
    $e('rmSolo').hidden = id !== 'thoth'; $e('rmSolo').textContent = 'Thoth, direct line (chat only)';
    $e('rmText').placeholder = id === 'thoth' ? 'Message Thoth. Enter sends, Shift+Enter makes a new line.' : 'Message the room: plain = who you last talked to, @all = every ticked seat, @name = one seat.';
    heads();
    await switchTo(id === 'thoth' ? 'thoth' : (localStorage.getItem('lbRoom') || 'main'));
    if (id === 'thoth' && D && D.room === 'thoth' && !D.last && !localStorage.getItem('lbRoomThoth')) {      // first time: only Thoth is ticked in its own room
      if (await post({action: 'seats', checked: ['thoth']})) localStorage.setItem('lbRoomThoth', '1');
    }
    $e('rmText').focus();
  }
  function leave() {
    if (!inChat) return; inChat = '';
    const wrap = $e('rmWrap'), conv = $e('lbConv'), w = $e('lbWho');
    $e('room').appendChild(wrap); wrap.classList.remove('in', 'solo'); $e('rmSolo').hidden = true; if (conv) conv.classList.remove('rmIn');
    $e('rmText').placeholder = 'Message the room. Enter sends, Shift+Enter makes a new line. @name asks one seat, @all every ticked seat.';
    if (w) { w.dataset.sig = ''; const m = $e('chatModel'); if (m) m.dispatchEvent(new Event('change', {bubbles: true})); }      // the strip redraws its own heads
    heads();
    const mine = localStorage.getItem('lbRoom') || 'main'; if (room !== mine) switchTo(mine);
  }
  function wireHeads() {
    const w = $e('lbWho'); if (!w || w.dataset.rm) return !!w; w.dataset.rm = '1';
    w.addEventListener('click', e => {
      const h = e.target.closest('button[data-rm]');
      if (h) { e.stopPropagation(); if (inChat !== h.dataset.rm) enter(h.dataset.rm); return; }
      if (e.target.closest('button[data-v]')) leave();
    }, true);
    new MutationObserver(heads).observe(w, {childList: true});
    heads(); return true;
  }
  const who = f => f === (window.LB_OWNER_ID || 'owner') ? 'You' : f === 'room' ? '' : (D && (D.seats.find(s => s.id === f) || {}).name) || f;
  const txt = t => esc(t).replace(/(^|[^\w@])@([A-Za-z]\w*(?:-\w+)*)/g, '$1<span class="rmAt">@$2</span>');
  const secs = n => n < 60 ? n + 's' : n < 3600 ? Math.floor(n / 60) + 'm ' + (n % 60) + 's' : Math.floor(n / 3600) + 'h ' + Math.floor(n % 3600 / 60) + 'm';
  const KIND = {cmd: 'run a command', file: 'use a file', other: 'use a tool'};

  function fit() {                     // the three columns fill the window below the top strip (its height changes with the PCs shown)
    const g = document.querySelector('#rmWrap .rmGrid'), w = $e('rmWrap'), m = document.querySelector('main'); if (!g || !w) return;
    if (w.classList.contains('in') || window.innerWidth <= 1250) { g.style.height = ''; return; }
    const top = g.getBoundingClientRect().top + (m ? m.scrollTop : 0);
    const h = Math.max(560, Math.round(window.innerHeight - top - 22)) + 'px';
    if (g.style.height !== h) g.style.height = h;
  }
  window.addEventListener('resize', fit);

  function drawRooms(j) {
    const rl = j.room_list || j.rooms.map(r => ({id: r, name: r, last: ''}));
    put($e('rmRooms'), rl.map(r => `<button type="button" class="rmRoom${r.id === j.room ? ' cur' : ''}" data-room="${esc(r.id)}" aria-current="${r.id === j.room}">
        <b>${esc(r.name)}</b>${r.brief ? `<span class="rmBr">${esc(r.brief)}</span>` : ''}
        <span class="rmMeta">${r.last ? `<span>${esc(r.last)}</span>` : ''}${r.asks ? `<span class="rmBadge ask">${r.asks} waiting for you</span>` : ''}${r.running ? `<span class="rmBadge run">${r.running} working</span>` : ''}${r.tools ? '<span class="rmBadge tools">tools</span>' : ''}</span></button>`).join(''));
    if (document.activeElement !== $e('rmPick')) put($e('rmPick'), rl.map(r => `<option value="${esc(r.id)}"${r.id === j.room ? ' selected' : ''}>${esc(r.name)}${r.last ? ' · ' + esc(r.last) : ''}</option>`).join(''));
  }

  function drawAsks(j) {
    const A = j.asks || [];
    put($e('rmAsks'), A.map(a => `<div class="rmAsk" role="alertdialog" aria-label="${esc(a.name)} asks for permission">
        <div class="q" style="color:${COL[a.seat] || '#FFCC66'}">${esc(a.name)} wants to ${KIND[a.kind] || 'use a tool'}: ${esc(a.tool)}</div>
        <code>${esc(a.what)}</code>
        ${a.where ? `<div class="small dim">Working folder: ${esc(a.where)}</div>` : ''}
        <div class="rmRow"><button type="button" class="btn sm go" data-ask="${esc(a.id)}" data-ans="once">Allow once</button>
          <button type="button" class="btn sm" data-ask="${esc(a.id)}" data-ans="session" title="${a.kind === 'cmd' ? 'Every ' + esc((a.what.trim().split(/\s+/)[0] || '').replace(/^.*[\\/]/, '')) + ' command' : a.kind === 'file' ? 'Every file in this folder' : 'This tool'} for ${esc(a.name)} in this room, until Stop, Pause or a panel restart">Allow for this session</button>
          <button type="button" class="btn sm" data-ask="${esc(a.id)}" data-ans="deny">Deny</button><span class="small dim">asked ${esc(a.ts)}</span></div></div>`).join(''));
    const sig = A.map(a => a.id).join(',');
    if (sig && sig !== askSeen && A.some(a => !askSeen.split(',').includes(a.id))) say(A[A.length - 1].name + ' is asking for permission in "' + (j.name || j.room) + '".');
    askSeen = sig;
  }

  function drawSeats(j) {
    const run = j.running || [], procs = j.procs || {}, steps = j.steps || {}, sids = j.tool_sids || [], asks = j.asks || [];
    const toolSeat = id => (j.tool_seats || []).includes(id);
    put($e('rmSeats'), j.seats.map(s => {
      const working = run.includes(s.id) || procs[s.id] !== undefined || j.busy === s.id, asking = asks.some(a => a.seat === s.id);
      const st = asking ? '<span class="rmPaused">waiting for your answer</span>' : working ? `working${procs[s.id] !== undefined ? ' · ' + secs(procs[s.id]) : '...'}` : (s.on ? '' : esc(s.why));
      const L = steps[s.id] || [];
      return `<div class="rmSeat${s.on ? '' : ' off'}${working ? ' work' : ''}${asking ? ' asks' : ''}" title="${esc(s.on ? s.what : s.why)}">
        <div class="rmSeatTop"><label><input type="checkbox" value="${s.id}"${s.checked ? ' checked' : ''}><span class="rmDot${working ? ' pulse' : ''}" style="background:${s.on ? COL[s.id] || '#999' : '#6E6A80'}"></span><b>${esc(s.name)}</b>
          ${s.paid ? `<span class="rmTag">${s.plan ? 'plan' : 'paid'}</span>` : (s.hosted ? '<span class="rmTag rmNet">online</span>' : '')}${toolSeat(s.id) && j.tools ? '<span class="rmTag" style="color:#7FD8B0">tools</span>' : ''}</label>
          <button type="button" class="btn sm quiet" data-at="${s.id}" title="Put @${s.id} in your message">@</button></div>
        ${st || working || L.length ? `<div class="rmSeatSt rmRow" style="gap:6px"><span style="flex:1;min-width:0">${st}</span>
          ${working ? `<button type="button" class="btn sm" data-stop="${s.id}" title="Stop ${esc(s.name)} now">Stop</button>` : ''}
          ${L.length ? `<button type="button" class="btn sm quiet" data-steps="${s.id}" aria-expanded="${!!open[s.id]}" title="What ${esc(s.name)} did last">${open[s.id] ? 'Hide steps' : 'Steps'}</button>` : ''}</div>` : ''}
        ${open[s.id] && L.length ? `<div class="rmSteps">${L.map(x => `<div>${esc(x.t)} ${esc(x.text)}</div>`).join('')}${sids.includes(s.id) ? `<div><button type="button" class="btn sm quiet" data-reset="${s.id}" title="${esc(s.name)} forgets this room's work conversation and starts fresh next time">New conversation</button></div>` : ''}</div>` : ''}
      </div>`;
    }).join(''));
  }

  function draw(j, fresh) {
    D = j;
    const log = $e('rmLog'), near = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    if (fresh) log.innerHTML = '';
    j.lines.forEach(x => {
      if (x.id <= last && !fresh) return;
      const d = document.createElement('div');
      if (x.from === 'room' && (x.doc || (x.files || []).length)) {       // Dec 4: a playtest doorway line (pulled shots, frames, a file)
        d.className = 'rmNote rmPull';
        const nl = x.text.indexOf(String.fromCharCode(10));
        d.innerHTML = (nl > 0 && x.text.length > 400 ? `<details><summary>${esc(x.text.slice(0, Math.min(nl, 240)))}</summary><div class="rmDoc">${esc(x.text.slice(nl + 1))}</div></details>` : esc(x.text))
          + (x.files || []).map(f => `<a href="${furl(f)}" target="_blank" rel="noopener"><img class="rmPic" src="${furl(f)}" alt="Pulled picture ${esc(f)}" loading="lazy"></a>`).join('');
      }
      else if (x.from === 'room') { d.className = 'rmNote'; d.textContent = x.text; }
      else {
        d.className = 'rmMsg' + (x.from === (window.LB_OWNER_ID || 'owner') ? ' me' : ''); d.style.setProperty('--c', COL[x.from] || '#999');
        const meta = [String(x.ts || '').slice(11, 16), x.tokens ? x.tokens + ' tok' : '', x.cost_usd ? '$' + x.cost_usd.toFixed(4) : ''].filter(Boolean).join(' · ');
        d.innerHTML = `<div class="who">${esc(who(x.from))} <span class="small dim" style="font-weight:normal">${esc(meta)}</span></div><div class="txt">${txt(x.text)}</div>`
          + (x.files || []).map(f => `<a href="${furl(f)}" target="_blank" rel="noopener"><img class="rmPic" src="${furl(f)}" alt="Attached picture ${esc(f)}" loading="lazy"></a>`).join('');
      }
      log.appendChild(d);
    });
    if (j.lines.length && (near || fresh)) log.scrollTop = log.scrollHeight;
    if (!log.children.length) log.innerHTML = '<p class="rmNote" id="rmEmpty">Nothing said yet. Write a message below.</p>';
    else if ($e('rmEmpty') && log.children.length > 1) $e('rmEmpty').remove();
    last = j.last;
    drawRooms(j); drawAsks(j); drawSeats(j); fit();
    $e('rmName').textContent = j.name || j.room;
    $e('rmBrief').textContent = j.brief || 'No header yet: Room settings, "What this room is for".';
    if (document.activeElement !== $e('rmDebate')) $e('rmDebate').checked = !!j.debate;
    if (document.activeElement !== $e('rmTools')) $e('rmTools').checked = !!j.tools;
    if (!$e('rmAgy').contains(document.activeElement)) put($e('rmAgy'), (j.agy_pick || []).map(p => `<label title="@${esc(p.seat)}"><span class="rmDot" style="background:${COL[p.seat] || '#999'}"></span><span style="min-width:86px">${esc(p.name)}</span>
        <select data-agy="${esc(p.seat)}" aria-label="${esc(p.name)} model">${p.models.map(m => `<option value="${esc(m.id)}"${m.id === p.cur ? ' selected' : ''}>${esc(m.label)}</option>`).join('')}</select></label>`).join('') || '<span class="small dim">agy is not installed.</span>');
    $e('rmToolsTxt').innerHTML = j.tools ? '<span class="rmToolsOn">Tools ON</span>: seats work here and ask first' : 'Seats may use tools (they ask first)';
    const ng = Object.values(j.grants || {}).reduce((n, g) => n + g.length, 0);
    $e('rmToolsMore').textContent = j.tools ? `Folder: ${j.workdir_used || ''}${ng ? ' · ' + ng + ' allowed for this session (Pause forgets them)' : ''}` : 'Off: every seat only talks (chat only).';
    if (document.activeElement !== $e('rmDir')) $e('rmDir').value = j.workdir || '';
    put($e('rmPend'), (j.pending || []).map(f => `<span class="rmChip"><img src="${furl(f)}" alt=""> ${esc(f.replace(/^\d+-\d+-/, ''))} <button type="button" class="btn sm quiet" data-un="${esc(f)}" aria-label="Remove ${esc(f)}">Remove</button></span>`).join(''));
    put($e('rmCapBtns'), j.paused && j.why === 'hop cap' ? `<button type="button" class="btn sm go" data-act="continue" title="Let the AIs go on for up to ${j.cap} more turns">Continue (+${j.cap})</button><button type="button" class="btn sm" data-act="hold" title="Drops what is waiting and adds your line: ${esc(j.hold_text || '')}">Do not continue</button>` : '');
    if (document.activeElement !== $e('rmDispBy')) put($e('rmDispBy'), '<option value="">written by a free seat</option>' + j.seats.filter(s => s.checked && s.on).map(s => `<option value="${s.id}">written by ${esc(s.name)}${s.paid ? (s.plan ? ' (plan)' : ' (paid)') : ''}</option>`).join(''));
    const dr = j.draft, box = $e('rmDraft'), sig = dr ? [dr.state, (dr.yaml || '').length, dr.error || ''].join('|') : '';
    box.hidden = !dr;
    if (box._sig !== sig) {
      box._sig = sig;
      const holds = dr && (dr.holds || []).length ? 'Busy right now (Callosum board): ' + dr.holds.map(esc).join('; ') : 'Callosum board: nothing is held right now.';
      box.innerHTML = !dr ? '' : dr.state === 'working' ? `<div class="rmRow"><span>${esc(dr.by)} is writing the work order...</span><button type="button" class="btn sm quiet" data-d="draft_drop">Cancel</button></div>`
        : dr.state === 'failed' ? `<div class="rmRow"><span class="rmPaused">No work order: ${esc(dr.error)}</span><button type="button" class="btn sm quiet" data-d="draft_drop">Close</button></div>`
        : `<div><b>Work order</b> <span class="small dim">written by ${esc(dr.by)}. Read it and change what is wrong, then save it. Saving starts nothing.</span></div>
           <textarea id="rmYaml" spellcheck="false" aria-label="Work order (hand-off file)">${esc(dr.yaml)}</textarea>
           <div class="small dim">${holds}</div>
           <div class="rmRow"><button type="button" class="btn sm go" data-d="dispatch">Save hand-off</button><button type="button" class="btn sm quiet" data-d="draft_drop">Discard</button></div>`;
    }
    put($e('rmCap'), j.caps.map(c => `<option value="${c}"${c === j.cap ? ' selected' : ''}>${c === 0 ? 'off' : 'up to ' + c}</option>`).join(''));
    if (document.activeElement !== $e('rmLook')) $e('rmLook').checked = j.lookup !== false;
    const pb = $e('rmPause'); pb.textContent = j.paused ? 'Continue' : 'Pause'; pb.classList.toggle('go', !!j.paused);
    const nm = id => (j.seats.find(s => s.id === id) || {}).name || id;
    const run = [...new Set([...(j.running || []), ...(j.busy ? [j.busy] : [])])];
    $e('rmState').innerHTML = j.paused ? `<span class="rmPaused">Paused${j.why === 'hop cap' ? ' at the AI-to-AI cap' : ''}</span>`
      : (j.asks || []).length ? `<span class="rmPaused">${(j.asks || []).length} question${j.asks.length > 1 ? 's' : ''} waiting for you</span>`
      : run.length ? `${esc(run.map(nm).join(', '))} ${run.length > 1 ? 'are' : 'is'} answering${j.waiting ? ', ' + j.waiting + ' waiting' : ''}...` : (j.demo ? 'Demo: the seats are stand-ins.' : 'Ready.');
    const pt = j.plain_to || [];
    $e('rmHint').textContent = pt.length ? `A plain message goes to ${pt.join(' and ')} (who you last talked to).` : 'No free seat is ticked: name a seat with @.';
    const nk = j.nokey || [];
    $e('rmHint').title = nk.length ? `No key saved yet, so not listed: ${nk.join(', ')}. Add a key on the Chat page (pick the service, paste the key).` : '';
    $e('rmUse').textContent = `${j.tokens.toLocaleString()} tokens (rough) · paid seats about $${j.cost_usd.toFixed(4)}`;
  }

  async function post(body, switchRoom) {
    try {
      const r = await fetch('/api/x/room', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({room, after: switchRoom ? 0 : last}, body))});
      const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || r.status);
      if (switchRoom) { room = j.room; localStorage.setItem('lbRoom', room); last = 0; draw(j, true); } else draw(j);
      return true;
    } catch (e) { say(e.message, true); return false; }
  }

  async function send() {
    const x = $e('rmText'), t = x.value.trim(); if (!t || busy) return;
    busy = true; $e('rmGo').disabled = true;
    if (await post({action: 'say', text: t})) x.value = '';
    busy = false; $e('rmGo').disabled = false; x.focus();
  }

  async function load(fresh) {
    if (!isOn()) return;
    try {
      const r = await fetch('/api/x/room?room=' + encodeURIComponent(room) + '&after=' + (fresh ? 0 : last));
      if (r.ok) draw(await r.json(), fresh === true);
    } catch (e) {}
  }
  function start() { add(); setInterval(load, 1500); const t = setInterval(() => { if (wireHeads()) clearInterval(t); }, 700); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
