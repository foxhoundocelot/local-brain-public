# fakeapi.py - a stand-in for Local-Brain's plugin api (Panel\parts\85_portable.py PluginAPI), for plug-in tests.
# Loads one plug-in folder's plugin.py with it, keeps every route / tool / page it registers, and calls routes like the panel does.
# Shared by Tools\tests\plugins\t_*.py (each plug-in branch carries the same copy).
import os, json


class FakeAPI:
    version = 2

    def __init__(self, pid, folder, cfg=None, site=None):
        self.id, self.dir = pid, folder
        self.routes, self.runner, self.chat, self.agent, self.mcp = {}, {}, {}, {}, {}
        self.busy, self.bg, self.scripts, self.pages, self.logs = [], [], [], [], []
        self.room_cmds, self.room_presets, self.steps = {}, {}, {}
        self._cfg = dict(cfg or {}); self._site = dict(site or {}); self.saved = 0

    def _p(self, path):
        if not (path.startswith('/api/p/%s/' % self.id) or path.startswith('/p/%s/' % self.id)):
            raise ValueError('plugin routes must start with /api/p/%s/ or /p/%s/' % (self.id, self.id))
        return path

    def route(self, method, path, fn, prefix=False): self.routes[(method.upper(), self._p(path))] = fn
    def runner_tool(self, name, fn): self.runner['p_%s_%s' % (self.id, name)] = fn
    def chat_tool(self, name, spec): self.chat['p_%s_%s' % (self.id, name)] = spec
    def agent_tool(self, name, spec): self.agent['p_%s_%s' % (self.id, name)] = spec
    def capability(self, kind, entry): pass
    def busy_check(self, fn): self.busy.append(fn)
    def background(self, fn): self.bg.append(fn)
    def page_script(self, url): self.scripts.append(self._p(url))
    def nav_page(self, page_id, title): self.pages.append({'id': page_id, 'title': title})
    def mcp_tool(self, name, spec): self.mcp[name] = spec
    def room_command(self, verb, fn, help='', parse=None): self.room_cmds[verb] = {'fn': fn, 'help': help, 'parse': parse}
    def room_preset(self, pid, spec): self.room_presets[pid] = dict(spec); return pid
    def pipeline_step(self, kind, fn, spec=None): self.steps[kind] = fn

    def site(self, path, default=None):
        d = self._site
        for k in path.split('.'):
            if not isinstance(d, dict) or k not in d: return default
            d = d[k]
        return d

    def cfg(self): return self._cfg
    def save_cfg(self): self.saved += 1
    def log(self, msg): self.logs.append(str(msg))

    def file(self, name):
        p = os.path.realpath(os.path.join(self.dir, name))
        if not p.startswith(os.path.realpath(self.dir)): raise ValueError('outside the plugin folder')
        return p

    # ---- test helpers
    def call(self, method, path, args=None):
        fn = self.routes.get((method.upper(), path))
        if not fn: raise KeyError('no route %s %s' % (method, path))
        return fn(None, args or {})

    def is_busy(self):
        out = []
        for f in self.busy: out += list(f() or [])
        return out


def load_plugin(folder, cfg=None, site=None):
    meta = json.load(open(os.path.join(folder, 'plugin.json'), encoding='utf-8'))
    api = FakeAPI(meta['id'], folder, cfg, site)
    f = os.path.join(folder, 'plugin.py')
    ns = {'__name__': 'plugin_' + meta['id'], '__file__': f}
    exec(compile(open(f, encoding='utf-8').read(), f, 'exec'), ns)
    ns['setup'](api)
    return api, meta, ns


class Checker:
    def __init__(self): self.ok = self.bad = 0

    def __call__(self, name, cond, extra=''):
        if cond: self.ok += 1
        else: self.bad += 1; print('FAIL', name, extra)

    def done(self, label):
        print('%s: %d ok, %d failed' % (label, self.ok, self.bad))
        raise SystemExit(1 if self.bad else 0)
