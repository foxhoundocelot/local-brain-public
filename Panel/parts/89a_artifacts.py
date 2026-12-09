# ----------------------------------------------------------------------------- Block F2: artifacts (BUILD-TASKS-F.md)
# Something the chat AI makes that is worth keeping: a page (.html), a sheet (.csv), a chart (.json spec) or a doc (.md).
# The model writes a fenced block   ```artifact kind=page title="Night shift board" id=optional-id   ...   ```
# and the chat page saves it here and shows a card instead. Same id again = a new version; old versions stay.
#   <project>\artifacts\<id>\meta.json + v1.html, v2.html ...      (outside a project: <projects root>\_loose\<id>\)
# Viewing: a sandboxed iframe with no same-origin rights and a Content-Security-Policy that blocks every network request,
# so an artifact can not call Local-Brain's API or the internet.
ART_KINDS = {'page': '.html', 'sheet': '.csv', 'chart': '.json', 'doc': '.md'}
ART_CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:"
ART_LOCK = threading.Lock()
ART_PROMPT = ('You can make an artifact: a page, table, chart or document the user keeps and opens beside the chat. Make one ONLY when the user\'s '
              'message asks for a page, a board, a table, a chart, a document or a small tool. For every other question answer in plain '
              'words: no artifact and no HTML. Write it as:\n'
              '```artifact kind=page title="Short title"\n...the whole content...\n```\n'
              'kind=page: one self-contained HTML file (inline CSS and JS, no links to the internet, no external fonts or scripts), under about 300 lines. '
              'kind=sheet: CSV with a header row. kind=chart: JSON {"type":"bar"|"line","title":"...","labels":[...],"series":[{"name":"...","values":[...]}]}. '
              'kind=doc: Markdown.\n'
              'To change an artifact that already exists, write the whole new version with the same id=..., e.g. ```artifact kind=page id=night-board title="..."'
              '. Outside the block, say in one short line what it is (no description of its design). Never put an artifact block inside another code block.')


def art_root(slug=None):
    if slug:
        d = J(proj_path(slug), 'artifacts')
    else:
        d = J(proj_root(), '_loose', cur_user() if cur_user() != OWNER_ID else '')
    os.makedirs(d, exist_ok=True)
    return d


def art_id(x):
    return re.sub(r'[^a-z0-9-]', '', str(x or '').lower())[:40].strip('-')


def _art_dir(slug, aid):
    aid = art_id(aid)
    if not aid: raise RuntimeError('No such artifact.')
    if slug and not proj_mine(slug): raise RuntimeError('No such project.')
    return J(art_root(slug), aid)


def art_list(slug=None):
    if cur_user() == GUEST_ID: return []
    if slug and not proj_mine(slug): return []          # audit A88: someone else's (or no) project: nothing, and no folder made
    r = art_root(slug); out = []
    for d in os.listdir(r):
        m = load_json(J(r, d, 'meta.json'), None)
        if not isinstance(m, dict): continue
        vs = m.get('versions') or []
        out.append({'id': d, 'title': m.get('title', d), 'kind': m.get('kind', 'doc'), 'versions': len(vs), 'updated': vs[-1]['at'] if vs else ''})
    return sorted(out, key=lambda x: x['updated'], reverse=True)


def art_save(slug, kind, title, text, aid=None, by='chat', note=''):
    if cur_user() == GUEST_ID: raise RuntimeError('Guest keeps nothing: make an account to keep artifacts.')
    kind = kind if kind in ART_KINDS else 'doc'
    text = str(text or '')
    if not text.strip(): raise RuntimeError('The artifact is empty.')
    if len(text) > 2 * 2**20: raise RuntimeError('That artifact is over 2 MB.')
    title = ' '.join(str(title or '').split())[:100] or 'Untitled'
    with ART_LOCK:
        aid = art_id(aid) or art_id(title) or time.strftime('art-%H%M%S')
        d = _art_dir(slug, aid)
        m = load_json(J(d, 'meta.json'), None)
        if not isinstance(m, dict):
            if os.path.isdir(d):                     # a folder of that name that is not an artifact: pick another id
                aid = (aid[:34] + time.strftime('-%H%M%S')); d = _art_dir(slug, aid)
            m = {'title': title, 'kind': kind, 'versions': [], 'made': time.strftime('%Y-%m-%d %H:%M')}
        os.makedirs(d, exist_ok=True)
        if m.get('versions'):
            last = J(d, 'v%d%s' % (m['versions'][-1]['n'], ART_KINDS.get(m['versions'][-1].get('kind', m['kind']), '.md')))
            try:
                with open(last, encoding='utf-8') as f:
                    if f.read() == text: return {'id': aid, 'v': m['versions'][-1]['n'], 'title': m['title'], 'kind': m['kind'], 'same': True}
            except OSError: pass
        n = (m['versions'][-1]['n'] + 1) if m['versions'] else 1
        with open(J(d, 'v%d%s' % (n, ART_KINDS[kind])), 'w', encoding='utf-8', newline='') as f: f.write(text)
        m['versions'].append({'n': n, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': str(by)[:60], 'note': str(note)[:200], 'kind': kind})
        m['title'] = title; m['kind'] = kind
        save_json(J(d, 'meta.json'), m)
    return {'id': aid, 'v': n, 'title': title, 'kind': kind}


def art_get(slug, aid, v=None):
    d = _art_dir(slug, aid)
    m = load_json(J(d, 'meta.json'), None)
    if not isinstance(m, dict): raise RuntimeError('No such artifact.')
    vs = m.get('versions') or []
    if not vs: raise RuntimeError('That artifact has no versions.')
    ver = next((x for x in vs if str(x['n']) == str(v)), vs[-1]) if v else vs[-1]
    kind = ver.get('kind', m.get('kind', 'doc'))
    with open(J(d, 'v%d%s' % (ver['n'], ART_KINDS.get(kind, '.md'))), encoding='utf-8') as f: text = f.read()
    return {'id': art_id(aid), 'title': m.get('title'), 'kind': kind, 'v': ver['n'], 'versions': vs, 'text': text}


def _art_page(a):
    """the artifact as one HTML page, with the no-network policy in it (pages as written; the other kinds drawn by a small viewer)"""
    csp = '<meta http-equiv="Content-Security-Policy" content="%s">' % ART_CSP
    t = a['text']
    if a['kind'] == 'page':
        # audit A82: only a real <head> tag (the old pattern also matched <header>, putting the policy in the body where browsers
        # ignore it). No <head>: the page is wrapped, so the policy is the first thing in the document.
        if re.search(r'<head(\s[^>]*)?>', t, re.I): return re.sub(r'(<head(\s[^>]*)?>)', lambda m: m.group(1) + csp, t, count=1, flags=re.I)
        return '<!doctype html><html><head>%s<meta charset="utf-8"></head><body>%s</body></html>' % (csp, t)
    data = json.dumps(t).replace('</', '<\\/')
    return ('<!doctype html><html><head>%s<meta charset="utf-8"><style>%s</style></head><body><div id="v"></div><script>const KIND=%s, SRC=%s;%s</script></body></html>'
            % (csp, ART_VIEW_CSS, json.dumps(a['kind']), data, ART_VIEW_JS))


ART_VIEW_CSS = ('body{font:14px system-ui,Segoe UI,sans-serif;margin:12px;color:#ddd;background:#111}table{border-collapse:collapse;width:100%}'
                'th,td{border:1px solid #444;padding:4px 8px;text-align:left}th{background:#2a2a2a;cursor:pointer;user-select:none}tr:nth-child(even) td{background:#1a1a1a}'
                'h1,h2,h3{color:#f90}code,pre{background:#222;padding:2px 4px}pre{padding:8px;overflow:auto}a{color:#9cf}canvas{background:#181818;max-width:100%}')
ART_VIEW_JS = r'''
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));const v=document.getElementById('v');
function csv(t){const rows=[];let r=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'&&t[i+1]=='"'){f+='"';i++}else if(c=='"')q=false;else f+=c}
 else if(c=='"')q=true;else if(c==','){r.push(f);f=''}else if(c=='\n'||c=='\r'){if(c=='\r'&&t[i+1]=='\n')i++;r.push(f);rows.push(r);r=[];f=''}else f+=c}
 if(f||r.length){r.push(f);rows.push(r)}return rows.filter(x=>x.length>1||x[0]!=='')}
function sheet(){const rows=csv(SRC);if(!rows.length){v.textContent='(empty)';return}const head=rows[0];let body=rows.slice(1),col=-1,dir=1;
 const draw=()=>{v.innerHTML='<table><tr>'+head.map((h,i)=>'<th data-i="'+i+'">'+esc(h)+(i==col?(dir>0?' ▲':' ▼'):'')+'</th>').join('')+'</tr>'+body.map(r=>'<tr>'+head.map((_,i)=>'<td>'+esc(r[i]??'')+'</td>').join('')+'</tr>').join('')+'</table>';
  v.querySelectorAll('th').forEach(th=>th.onclick=()=>{const i=+th.dataset.i;dir=i==col?-dir:1;col=i;const num=body.every(r=>r[i]===''||!isNaN(parseFloat(r[i])));
   body.sort((a,b)=>num?dir*((parseFloat(a[i])||0)-(parseFloat(b[i])||0)):dir*String(a[i]??'').localeCompare(String(b[i]??'')));draw()})};draw()}
function chart(){let s;try{s=JSON.parse(SRC)}catch(e){v.textContent='The chart data is not readable JSON: '+e.message;return}
 const W=760,H=380,P=48,cv=document.createElement('canvas');cv.width=W;cv.height=H;v.innerHTML='<h3>'+esc(s.title||'')+'</h3>';v.appendChild(cv);const g=cv.getContext('2d');
 const L=s.labels||[],S=s.series||[],all=S.flatMap(x=>x.values||[]).map(Number).filter(x=>!isNaN(x)),mx=Math.max(1,...all),mn=Math.min(0,...all);
 const cols=['#f90','#9cf','#c9f','#9c6','#f66','#fc6'];const y=val=>H-P-(val-mn)/(mx-mn||1)*(H-2*P);g.strokeStyle='#555';g.fillStyle='#aaa';g.font='12px sans-serif';
 g.beginPath();g.moveTo(P,P/2);g.lineTo(P,H-P);g.lineTo(W-10,H-P);g.stroke();for(let k=0;k<=4;k++){const val=mn+(mx-mn)*k/4;g.fillText(+val.toFixed(2),4,y(val)+4)}
 const n=Math.max(1,L.length),bw=(W-P-20)/n;L.forEach((l,i)=>g.fillText(String(l).slice(0,10),P+i*bw+4,H-P+16));
 S.forEach((sr,j)=>{g.fillStyle=g.strokeStyle=cols[j%cols.length];const vals=(sr.values||[]).map(Number);
  if(s.type==='line'){g.beginPath();vals.forEach((val,i)=>{const X=P+i*bw+bw/2;i?g.lineTo(X,y(val)):g.moveTo(X,y(val))});g.lineWidth=2;g.stroke()}
  else{const w=bw*0.8/Math.max(1,S.length);vals.forEach((val,i)=>g.fillRect(P+i*bw+bw*0.1+j*w,y(Math.max(val,0)),w-2,Math.abs(y(val)-y(0))))}
  g.fillText(sr.name||('series '+(j+1)),W-150,20+16*j)})}
function md(t){const lines=t.split('\n');let h='',inC=false,list=false;for(const raw of lines){if(raw.startsWith('```')){h+=inC?'</pre>':'<pre>';inC=!inC;continue}
 if(inC){h+=esc(raw)+'\n';continue}let l=esc(raw).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<code>$1</code>');
 const m=l.match(/^(#{1,4})\s+(.*)/);if(/^\s*[-*]\s+/.test(raw)){if(!list){h+='<ul>';list=true}h+='<li>'+l.replace(/^\s*[-*]\s+/,'')+'</li>';continue}
 if(list){h+='</ul>';list=false}if(m)h+='<h'+m[1].length+'>'+m[2]+'</h'+m[1].length+'>';else if(l.trim())h+='<p>'+l+'</p>'}if(list)h+='</ul>';if(inC)h+='</pre>';return h}
if(KIND==='sheet')sheet();else if(KIND==='chart')chart();else v.innerHTML=md(SRC);
'''


def _r_art_get(h, q):
    _f_bind(h, q, False)
    g = lambda k: (q.get(k) or [''])[0]
    slug = g('p') or None
    if g('list'): return {'artifacts': art_list(slug)}
    a = art_get(slug, g('id'), g('v') or None)
    a['html'] = _art_page(a)
    return a


def _r_art_raw(h, q):
    """the artifact on its own (phone / another PC on the LAN), with the no-network policy as a real header too"""
    _f_bind(h, q, False)
    g = lambda k: (q.get(k) or [''])[0]
    a = art_get(g('p') or None, g('id'), g('v') or None)
    body = _art_page(a).encode('utf-8')
    h.send_response(200)
    h.send_header('Content-Type', 'text/html; charset=utf-8'); h.send_header('Content-Security-Policy', ART_CSP + '; sandbox allow-scripts')
    h.send_header('X-Content-Type-Options', 'nosniff'); h.send_header('Cache-Control', 'no-store'); h.send_header('Content-Length', str(len(body)))
    h.end_headers(); h.wfile.write(body)
    return ('DONE',)


def _r_art_post(h, b):
    _f_bind(h, b, True)
    a = b.get('action'); slug = b.get('project') or None
    if a == 'save': return art_save(slug, b.get('kind'), b.get('title'), b.get('text'), b.get('id'), b.get('by') or 'chat', b.get('note') or '')
    raise RuntimeError('Unknown action.')


ext_route('GET', '/api/f/artifact', _r_art_get)
ext_route('GET', '/api/f/artifact/raw', _r_art_raw)
ext_route('POST', '/api/f/artifact', _r_art_post)
ext_route('GET', '/f/artifacts.js', lambda h, q: ('FILE', J(HERE, 'ui', 'f_artifacts.js')))
ext_page_script('/f/artifacts.js')


def _fx_artifacts(b, q, last, parts, st):
    if b.get('artifacts') and cur_user() != GUEST_ID: parts.append(ART_PROMPT)
FX_PARTS.append(('artifacts', _fx_artifacts))
