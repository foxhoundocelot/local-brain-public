# ----------------------------------------------------------------------------- api.room_say (Dec 8 2026, lore-room add-on)
# Gives every plug-in a way to answer a room command with a text line all seats are sent (the Writers' Room CANON command uses it):
#   api.room_say(R, text, doc='') -> the room line. doc = the file the text came from (so the room knows it has it).
# The panel already had room_cmd_say (90v_room_cmds.py); a plug-in runs outside the panel's namespace, so this hands it over.
def _plugin_room_say(self, R, text, doc=''):
    return room_cmd_say(R, str(text or '')[:20000], doc=str(doc or 'pull'))


if not hasattr(PluginAPI, 'room_say'): PluginAPI.room_say = _plugin_room_say
