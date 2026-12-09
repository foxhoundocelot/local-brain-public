# Local-Brain plugins

A plugin is a folder in `Plugins\<id>\` (your own and other people's) or `Panel\plugins\<id>\` (the ones that come with
Local-Brain). Local-Brain loads a plugin only when it is turned on (Plugins page). Third-party plugins arrive **off**.

**A plugin is a program with the same rights as Local-Brain.** It can read and change your files. Install only plugins you
trust. Nothing is ever installed by itself: only the owner adds one, from a folder or a GitHub address they type.

## The folder

```
Plugins\my-plugin\
  plugin.json     what it is (required)
  plugin.py       setup(api) (optional: a plugin can be page-only)
  page.js         anything under the folder can be served at /p/<id>/<file>
  install.ps1     optional: run by the owner, never by Local-Brain itself
```

### plugin.json

```json
{
  "id": "my-plugin",
  "name": "My plugin",
  "version": "1.0",
  "author": "your name",
  "what": "One line: what it does.",
  "api": 1,
  "app": "hub",
  "needs": {"vram_gb": 0, "engines": [], "files": [], "helpers": []},
  "permissions": ["reads files in Assets", "sends pictures to a Neuron"],
  "repo": "you/local-brain-my-plugin"
}
```

`api` is the version of the plugin interface it was written for. Local-Brain refuses a plugin that asks for a newer one.

## plugin.py

```python
def setup(api):
    api.route('GET', '/api/p/my-plugin/hello', lambda h, q: {'hello': api.site('hub.name', 'this PC')})
    api.page_script('/p/my-plugin/page.js')
    api.nav_page('mine', 'My page')        # a tab; page.js fills <div id="plugin-my-plugin-mine">
```

What `api` offers (api 1). A plugin uses these and nothing else; if it needs more, that gets added to `api`.

| call | does |
|---|---|
| `api.route(method, path, fn, prefix=False)` | an HTTP route. Paths must start with `/api/p/<id>/` or `/p/<id>/`. `fn(handler, args)` returns a dict (JSON), `('FILE', path)`, or None (not mine). GET args are the query string, POST args the JSON body. |
| `api.runner_tool(name, fn)` | a task-runner tool, called `p_<id>_<name>`: `fn(request) -> dict` |
| `api.chat_tool(name, spec)` / `api.agent_tool(name, spec)` | a tool for the chat AI / the agents (same shape as the built-in ones) |
| `api.capability(kind, entry)` | a new Studio kind (`title`, `build`, `ext`, `needs`, ...) |
| `api.busy_check(fn)` | `fn() -> ['a long job', ...]`: a safe restart waits while this lists anything |
| `api.background(fn)` | a loop started with Local-Brain's own loops |
| `api.page_script(url)` | a `<script>` added to the panel page |
| `api.nav_page(id, title)` | a tab in the panel |
| `api.site(path, default)` | facts about this install (site.json): `hub.name`, `owner.name`, `storage.*`, ... |
| `api.cfg()` / `api.save_cfg()` | this plugin's own settings (kept in panel-config.json under `plugin_cfg.<id>`) |
| `api.log(msg)` | a line in the panel log |
| `api.file(name)` | the full path of a file inside the plugin's folder |

See `_example-plugin` for a working one (copy the folder without the leading `_` to try it).
