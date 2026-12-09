# ----------------------------------------------------------------------------- add-ons and plugins load here (Dec 4, modular-core)
# Late on purpose: after every core part (the Board Room parts included), so a plugin's api.room_command / api.room_preset /
# api.mcp_tool / api.pipeline_step and an add-on's own panel parts find everything they build on. Before 95 (the server starts).
# Built-in add-ons live in Panel\plugins\<id> (plugin.json "default_on": "legacy" = on for a hub from before the install styles,
# off for a new install); the owner's own plugins in <Root>\Plugins (off until turned on). See 85_portable.py plugins_load().
try: plugins_load()
except Exception as _e: plog('plugins: %r' % _e)
