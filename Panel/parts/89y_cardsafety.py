# 89y_cardsafety.py - "chat AI on both cards" switch, OFF by default (Nov 20, Claude, asked for by the owner)
# On Nov 20 the Dell blue-screened twice (0x116 VIDEO_TDR_FAILURE) seconds after the automatic "Chat AI card switch" moved the
# 18 GB chat model onto the P40 + M40: that burst of PCIe traffic makes the GTX 1660 Super on its unshielded riser stop
# answering. The 3D/asset pipeline never uses the chat model, and the 30B model fits on the M40 alone, so by default:
#   - the chat AI stays on the M40 ("Runs on" = M40 only); the automatic move onto both cards is refused
#   - the chat page gets a checkbox "Let the chat AI use both cards" with a reboot warning; turning it on asks first
# CFG chat_both_ok (default False). API: GET/POST /api/x/chatboth {"on": true/false}.
CFG.setdefault('chat_both_ok', False)


def chat_both_ok(): return bool(CFG.get('chat_both_ok'))


if not chat_both_ok():                 # at panel start: make sure nothing starts the chat AI on both cards
    if CFG.get('llm_device') != 'M40' or CFG.get('gpu_target') == 'both':
        CFG['llm_device'] = 'M40'; CFG['gpu_target'] = 'M40'; save_json(CFG_FILE, CFG)
    GPU['target'] = 'M40'

_llm_device_before_safety = llm_device
def llm_device():
    return 'M40' if not chat_both_ok() else _llm_device_before_safety()

_gpu_switch_before_safety = gpu_switch
def gpu_switch(target, why):
    if target == 'both' and not chat_both_ok():
        if not GPU.get('both_refused'):
            GPU['both_refused'] = True
            plog('Chat AI card switch to both refused (%s): "Let the chat AI use both cards" is off on the chat page - '
                 'it can make the Dell reboot until the 1660 riser is fixed' % why)
        return
    return _gpu_switch_before_safety(target, why)


def _chatboth(h, args):
    if isinstance(args, dict) and 'on' in args and not isinstance(args.get('on'), list):      # POST body
        on = bool(args.get('on'))
        CFG['chat_both_ok'] = on; GPU.pop('both_refused', None)
        if not on:
            CFG['llm_device'] = 'M40'
            if GPU['target'] == 'both': threading.Thread(target=lambda: _gpu_switch_before_safety('M40', 'both-cards mode switched off'), daemon=True).start()
        save_json(CFG_FILE, CFG)
        plog('Chat AI "use both cards" switched %s on the chat page' % ('ON' if on else 'off'))
    return {'on': chat_both_ok(), 'device': CFG.get('llm_device'), 'target': GPU.get('target')}


CHATBOTH_JS = r'''
(function () {
  function add() {
    var sel = document.getElementById('llmDev');
    if (!sel) return setTimeout(add, 1500);
    if (document.getElementById('chatBothBox')) return;
    var box = document.createElement('div'); box.id = 'chatBothBox'; box.style.cssText = 'margin:6px 0 4px 0';
    box.innerHTML = '<label style="cursor:pointer"><input type="checkbox" id="chatBothOk"> Let the chat AI use both cards (P40 + M40)</label>' +
      '<div style="color:#ff6b6b;font-size:12px;margin-top:3px">&#9888; Warning: may cause a reboot. Moving the chat model across the cards has blue-screened the Dell ' +
      '(the GTX 1660 Super on its riser stops answering). Leave this off until the riser is replaced. The asset pipeline does not need it.</div>';
    sel.parentNode.insertBefore(box, sel.nextSibling);
    var cb = document.getElementById('chatBothOk');
    function paint(on) {
      cb.checked = on;
      for (var i = 0; i < sel.options.length; i++) { var v = sel.options[i].value; if (v !== 'M40') sel.options[i].disabled = !on; }
      if (!on) sel.value = 'M40';
    }
    fetch('/api/x/chatboth').then(function (r) { return r.json(); }).then(function (j) { paint(!!j.on); });
    cb.onchange = function () {
      var on = cb.checked;
      if (on && !confirm('Let the chat AI use both cards?\n\nThis may cause the Dell to reboot (blue screen 0x116) until the 1660 Super riser is replaced.')) { cb.checked = false; return; }
      fetch('/api/x/chatboth', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({on: on})})
        .then(function (r) { return r.json(); }).then(function (j) { paint(!!j.on); });
    };
  }
  add();
})();
'''
ext_route('GET', '/api/x/chatboth', _chatboth)
ext_route('POST', '/api/x/chatboth', _chatboth)
ext_route('GET', '/x/chatboth.js', lambda h, a: ('RAW', CHATBOTH_JS.encode('utf-8'), 'text/javascript; charset=utf-8'))
ext_page_script('/x/chatboth.js')
