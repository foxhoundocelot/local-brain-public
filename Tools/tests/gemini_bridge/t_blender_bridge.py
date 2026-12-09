"""Tests for the Blender bridge (blender_bridge.py + blender_worker.py).
Run:  <venv python> Tools\\tests\\gemini_bridge\\t_blender_bridge.py
Uses real Blender if it is installed, or the bpy module when this venv has it; otherwise only the offline tests run."""
import asyncio, base64, importlib.util, json, os, shutil, socket, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "gemini_bridge"))
sys.path.insert(0, PKG)
import blender_bridge as bb  # noqa: E402
import uvicorn  # noqa: E402
from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

PASS = FAIL = 0


def check(name, ok, extra=""):
    global PASS, FAIL
    PASS, FAIL = PASS + bool(ok), FAIL + (not ok)
    print(("PASS " if ok else "FAIL ") + name + (("  " + extra) if extra and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def launcher_or_none():
    if importlib.util.find_spec("bpy"):
        return lambda script, tail: [sys.executable, script] + tail
    try:
        bb.find_blender({"blender_exe": ""}); return None   # real Blender: Worker uses it
    except Exception:
        return False


def make_root():
    root = tempfile.mkdtemp(prefix="bbtest-")
    os.makedirs(os.path.join(root, "Keys"))
    with open(os.path.join(root, "Keys", "blender-bridge.json"), "w") as fh:
        json.dump({"port": free_port(), "worker_port": free_port(), "secret": "t" * 24 + "sec", "idle_off_minutes": 0}, fh)
    return root


def t_offline():
    root = make_root()
    cfg = bb.load_config(root)
    check("config loads, 127.0.0.1 only", cfg["host"] == "127.0.0.1" and cfg["work"].endswith(os.path.join("Workspace", "gemini-blender")))
    mcp = bb.build_server(cfg)
    names = tuple(mcp._tool_manager._tools.keys())
    check("exactly the 11 fixed tools, no code tool", names == bb.TOOL_NAMES and not any("code" in n or "python" in n for n in names), str(names))
    os.makedirs(os.path.join(root, "Assets", "Props", "rock_a")); open(os.path.join(root, "Assets", "Props", "rock_a", "rock_a_game.glb"), "wb").close()
    os.makedirs(os.path.join(root, "Assets", "Props", "vox")); open(os.path.join(root, "Assets", "Props", "vox", "vox_voxels.glb"), "wb").close()
    check("asset list finds glb, skips voxels", bb.list_assets(os.path.join(root, "Assets")) == [{"asset": "rock_a", "group": "Props"}])
    bad = make_root(); p = os.path.join(bad, "Keys", "blender-bridge.json"); d = json.load(open(p)); d["host"] = "0.0.0.0"; json.dump(d, open(p, "w"))
    try: bb.load_config(bad); check("refuses non-local bind", False)
    except ValueError: check("refuses non-local bind", True)
    shutil.rmtree(root, ignore_errors=True); shutil.rmtree(bad, ignore_errors=True)


async def mcp_session(url, fn):
    async with streamablehttp_client(url) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


def t_live(launch):
    root = make_root()
    os.makedirs(os.path.join(root, "Assets", "Props", "pebble"))
    have_glb = True
    try:
        import bpy  # noqa
        bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2)
        bpy.ops.export_scene.gltf(filepath=os.path.join(root, "Assets", "Props", "pebble", "pebble_game.glb"), export_format="GLB")
    except ImportError:
        have_glb = False   # real Blender run: no bpy here to make a test .glb
    cfg = bb.load_config(root)
    worker = bb.Worker(cfg, launcher=launch)
    app = bb.build_app(cfg, worker)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=cfg["port"], log_level="error", access_log=False))
    th = threading.Thread(target=srv.run, daemon=True); th.start()
    while not srv.started: time.sleep(0.1)
    base = "http://127.0.0.1:%d" % cfg["port"]
    import urllib.request, urllib.error
    try: urllib.request.urlopen(base + "/mcp", timeout=5); code = 200
    except urllib.error.HTTPError as e: code = e.code
    check("wrong path is 404", code == 404)

    async def flow(s):
        out = {}
        out["tools"] = [t.name for t in (await s.list_tools()).tools]
        out["new"] = await s.call_tool("bl_new", {})
        out["add"] = await s.call_tool("bl_add", {"shape": "monkey", "name": "Suzy", "color": "#3c78c8"})
        out["bad"] = await s.call_tool("bl_add", {"shape": "cube", "name": "x;import os"})
        out["edit"] = await s.call_tool("bl_edit", {"object": "Suzy", "smooth": True, "rotation_deg": [0, 0, 30]})
        out["mod"] = await s.call_tool("bl_modifier", {"object": "Suzy", "kind": "subdivision", "amount": 2})
        out["big"] = await s.call_tool("bl_modifier", {"object": "Suzy", "kind": "remesh", "amount": 0.002})
        out["clean"] = await s.call_tool("bl_cleanup", {"object": "Suzy", "merge_distance": 0.0001})
        out["imp"] = await s.call_tool("bl_import_asset", {"asset": "pebble"})
        out["render"] = await s.call_tool("bl_render", {"view": "front", "size": 256, "samples": 4})
        out["save"] = await s.call_tool("bl_save", {"name": "suzy_test"})
        out["savebad"] = await s.call_tool("bl_save", {"name": "..\\..\\evil"})
        out["scene"] = await s.call_tool("bl_scene", {})
        return out
    o = asyncio.run(mcp_session(base + "/%s/mcp" % cfg["secret"], flow))
    check("tools listed over MCP", o["tools"] == list(bb.TOOL_NAMES))
    check("add works", not o["add"].isError and "Suzy" in o["add"].content[0].text, str(o["add"].content)[:300])
    check("bad name refused", o["bad"].isError)
    check("modifier reports faces", not o["mod"].isError and '"faces_before": 500' in o["mod"].content[0].text, str(o["mod"].content)[:300])
    check("face guard stops huge remesh", o["big"].isError and "too small" in o["big"].content[0].text, str(o["big"].content)[:300])
    check("cleanup works", not o["clean"].isError)
    if have_glb: check("asset import works", not o["imp"].isError, str(o["imp"].content)[:300])
    else: check("missing asset refused politely", o["imp"].isError and "no .glb" in o["imp"].content[0].text, str(o["imp"].content)[:300])
    imgs = [c for c in o["render"].content if c.type == "image"]
    check("render returns a JPEG picture", not o["render"].isError and imgs and base64.b64decode(imgs[0].data)[:2] == b"\xff\xd8", str(o["render"].content)[:300])
    work = os.path.join(root, "Workspace", "gemini-blender")
    check("save writes .blend + .glb inside work folder", os.path.isfile(os.path.join(work, "suzy_test.blend")) and os.path.isfile(os.path.join(work, "out", "suzy_test.glb")))
    check("save outside work folder refused", o["savebad"].isError)
    worker.autosave_and_stop()
    again = asyncio.run(mcp_session(base + "/%s/mcp" % cfg["secret"], lambda s: s.call_tool("bl_scene", {})))
    check("idle close autosaves and the next call reopens the scene", not again.isError and "Suzy" in again.content[0].text, str(again.content)[:300])
    open(os.path.join(work, "BLENDER-OFF"), "w").close()
    off = asyncio.run(mcp_session(base + "/%s/mcp" % cfg["secret"], lambda s: s.call_tool("bl_scene", {})))
    check("BLENDER-OFF kill file stops tools", off.isError and "switched off" in off.content[0].text)
    log = open(os.path.join(root, "Logs", "blender-bridge.log")).read()
    check("log never holds the secret", cfg["secret"] not in log and "bl_render" in log)
    srv.should_exit = True; th.join(10); worker.stop()
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    t_offline()
    launch = launcher_or_none()
    if launch is False:
        print("SKIP live tests (no Blender and no bpy module here)")
    else:
        t_live(launch)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)
