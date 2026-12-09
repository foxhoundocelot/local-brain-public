# blender_mcp_autostart.py - makes sure the BlenderMCP server is on a few seconds after Blender opens,
# so the local chat AI can use Blender without anyone clicking Connect. Also keeps the add-on's
# own telemetry switched off (fully offline). Used by Launch-All (blender.exe --python this_file).
# If it fails, just click BlenderMCP > Connect in the N panel.
import bpy


def _start_blendermcp():
    # keep the add-on's opt-in telemetry off
    try:
        for name, addon in bpy.context.preferences.addons.items():
            prefs = getattr(addon, "preferences", None)
            if prefs is not None and hasattr(prefs, "telemetry_consent") and prefs.telemetry_consent:
                prefs.telemetry_consent = False
                print("BlenderMCP telemetry switched off for add-on:", name)
    except Exception as e:
        print("BlenderMCP telemetry check skipped:", e)

    # the add-on usually auto-starts its server; only start it if it isn't running
    server = getattr(bpy.types, "blendermcp_server", None)
    if server is not None and getattr(server, "running", False):
        print("BlenderMCP server already running")
        return None
    try:
        bpy.ops.blendermcp.start_server()
        print("BlenderMCP server started")
    except Exception as e:
        print("BlenderMCP autostart failed - click BlenderMCP > Connect in the N panel:", e)
    return None  # run once


bpy.app.timers.register(_start_blendermcp, first_interval=8.0)
