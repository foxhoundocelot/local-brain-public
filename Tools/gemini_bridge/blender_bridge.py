"""Blender bridge: lets Gemini Web (Developer Mode app) drive a headless Blender through fixed, safe buttons.

    Gemini Web --HTTPS (Tailscale Funnel :10000)--> 127.0.0.1:8211 /<secret>/mcp  (this file, MCP Streamable HTTP, stateless)
                                                   --> 127.0.0.1:8212 blender_worker.py inside `blender -b` (CPU only)

There is no "run code" tool. Every tool maps to one fixed command in blender_worker.py, which checks and clamps its inputs.
Blender reads asset .glb files (copies them into its scene) and writes only inside <root>\\Workspace\\gemini-blender.
Secret: Keys\\blender-bridge.json (made on first run). Kill switch: <root>\\Workspace\\gemini-blender\\BLENDER-OFF.
The Dell's GTX 1660 is never used: Cycles is forced to CPU and the worker starts with CUDA_VISIBLE_DEVICES=-1.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import glob
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Any, Literal, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import uvicorn  # noqa: E402
from mcp.server.fastmcp import FastMCP, Image  # noqa: E402
from mcp.server.fastmcp.exceptions import ToolError  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from pydantic import Field  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse, PlainTextResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402

from bridge import (  # noqa: E402  (shared helpers from the Gemini review bridge)
    ALLOWED_HOST, MAX_BODY_BYTES, SECRET_RE, _atomic_write_text, _build_allowed_hosts, _check_port_free,
    _GateAndBodyLimitMiddleware, _host_matches, _normalize_public_host, _register_secret, redact,
)

VERSION = "1.0"
TOOL_NAMES = ("bl_scene", "bl_new", "bl_assets", "bl_import_asset", "bl_add", "bl_edit", "bl_modifier",
              "bl_cleanup", "bl_render", "bl_save", "bl_open")
DEFAULT_ROOT = r"C:\LocalAI"
DEFAULT_PORT = 8211
DEFAULT_WORKER_PORT = 8212
DEFAULT_IDLE_MINUTES = 60
WORKER_IDLE_SECS = 15 * 60
AUTOSAVE = "_autosave"
CALL_TIMEOUT_SECS = 300.0
RATE_LIMIT_PER_MIN = 60
NAME_RE = re.compile(r"^[A-Za-z0-9 _.-]{1,60}$")
FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
INSTRUCTIONS = (
    "Local-Brain Blender bridge. You drive a headless Blender with fixed buttons (no code). "
    "Typical loop: bl_scene -> bl_add / bl_import_asset -> bl_edit / bl_modifier / bl_cleanup -> bl_render to SEE the "
    "result (look at the picture before the next step) -> bl_save. Units are metres, Z is up. Keep meshes under "
    "600k faces. Files only go to the Blender work folder on the hub."
)
Shape = Literal["cube", "sphere", "cylinder", "cone", "torus", "plane", "monkey"]
ModKind = Literal["decimate", "subdivision", "remesh", "bevel", "smooth", "weld", "mirror", "solidify", "triangulate"]
View = Literal["front", "back", "left", "right", "top", "three_quarter"]


def load_config(root: str) -> dict[str, Any]:
    root_abs = os.path.abspath(root or DEFAULT_ROOT)
    path = os.path.join(root_abs, "Keys", "blender-bridge.json")
    raw: dict[str, Any] = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("Keys/blender-bridge.json must hold a JSON object.")
    if not str(raw.get("secret") or "").strip():
        raw.setdefault("port", DEFAULT_PORT)
        raw.setdefault("worker_port", DEFAULT_WORKER_PORT)
        raw.setdefault("public_host", "")
        raw.setdefault("idle_off_minutes", DEFAULT_IDLE_MINUTES)
        raw.setdefault("blender_exe", "")
        raw["secret"] = secrets.token_urlsafe(32)
        _atomic_write_text(path, json.dumps(raw, indent=2) + "\n", private=True)
    secret = str(raw["secret"]).strip()
    if not SECRET_RE.match(secret):
        raise ValueError("Blender bridge secret must be 16-128 URL-safe characters.")
    if str(raw.get("host", ALLOWED_HOST)) != ALLOWED_HOST:
        raise ValueError("Only 127.0.0.1 is allowed.")
    port, wport = int(raw.get("port", DEFAULT_PORT)), int(raw.get("worker_port", DEFAULT_WORKER_PORT))
    if port == wport or not (1 <= port <= 65535 and 1 <= wport <= 65535):
        raise ValueError("port and worker_port must be different valid ports.")
    _register_secret(secret)
    return {
        "root": root_abs, "config_path": path, "host": ALLOWED_HOST, "port": port, "worker_port": wport,
        "secret": secret, "public_host": _normalize_public_host(str(raw.get("public_host") or "")),
        "idle_off_minutes": max(0, int(raw.get("idle_off_minutes", DEFAULT_IDLE_MINUTES))),
        "blender_exe": str(raw.get("blender_exe") or "").strip(),
        "work": os.path.join(root_abs, "Workspace", "gemini-blender"),
        "assets": os.path.join(root_abs, "Assets"),
    }


def find_blender(cfg: dict[str, Any]) -> str:
    if cfg.get("blender_exe") and os.path.isfile(cfg["blender_exe"]):
        return cfg["blender_exe"]
    hits: list[str] = []
    for base in {os.environ.get("ProgramFiles", r"C:\Program Files"), r"C:\Program Files", r"D:\Program Files"}:
        hits += glob.glob(os.path.join(base, "Blender Foundation", "*", "blender.exe"))
    if os.name != "nt":
        hits += [p for p in ("/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender") if os.path.isfile(p)]

    def ver(p: str) -> tuple:
        return tuple(int(x) for x in re.findall(r"\d+", os.path.basename(os.path.dirname(p)))) or (0,)
    if not hits:
        raise ToolError("Blender is not installed where I looked (Program Files\\Blender Foundation). "
                        "Set blender_exe in the bridge settings.")
    return sorted(hits, key=ver)[-1]


class Worker:
    """Starts blender_worker.py inside a headless Blender on demand and talks JSON lines to it."""

    def __init__(self, cfg: dict[str, Any], launcher=None) -> None:
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.last_used = time.monotonic()
        self.lock = threading.Lock()
        self.launcher = launcher  # tests pass their own (e.g. python + bpy module)

    def _alive(self) -> bool:
        if self.launcher is None and (self.proc is None or self.proc.poll() is not None):
            return False
        try:
            with socket.create_connection((ALLOWED_HOST, self.cfg["worker_port"]), timeout=1):
                return True
        except OSError:
            return False

    def start(self) -> bool:
        """Start Blender if needed. True when a fresh Blender was started."""
        if self._alive():
            return False
        os.makedirs(self.cfg["work"], exist_ok=True)
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_worker.py")
        tail = ["--", "--port", str(self.cfg["worker_port"]), "--work", self.cfg["work"], "--assets", self.cfg["assets"]]
        if self.launcher:
            cmd = self.launcher(script, tail)
        else:
            cmd = [find_blender(self.cfg), "-b", "--factory-startup", "--python", script] + tail
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="-1", HIP_VISIBLE_DEVICES="-1", BLENDER_USER_SCRIPTS="")
        flags = 0
        if os.name == "nt":
            flags = 0x00004000 | 0x08000000  # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
        log = open(os.path.join(self.cfg["work"], "blender-worker.log"), "ab")
        self.proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     creationflags=flags, cwd=self.cfg["work"])
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise ToolError("Blender closed while starting; see Workspace\\gemini-blender\\blender-worker.log")
            if self._alive():
                return True
            time.sleep(0.5)
        self.stop()
        raise ToolError("Blender took too long to start.")

    def _send(self, cmd: str, params: dict[str, Any]) -> bytes:
        body = json.dumps({"cmd": cmd, "params": {k: v for k, v in params.items() if v is not None}}) + "\n"
        with socket.create_connection((ALLOWED_HOST, self.cfg["worker_port"]), timeout=CALL_TIMEOUT_SECS) as s:
            with s.makefile("rwb") as f:   # close it here: the worker serves one connection at a time
                f.write(body.encode("utf-8"))
                f.flush()
                return f.readline()

    def call(self, cmd: str, params: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            fresh = self.start()
            if fresh and cmd not in ("new", "open") and os.path.isfile(os.path.join(self.cfg["work"], AUTOSAVE + ".blend")):
                with contextlib.suppress(Exception):
                    self._send("open", {"name": AUTOSAVE})   # pick up where the last Blender left off
            self.last_used = time.monotonic()
            line = self._send(cmd, params)
            self.last_used = time.monotonic()
        if not line:
            raise ToolError("Blender stopped answering (it may have crashed). Try again; it restarts on its own.")
        out = json.loads(line)
        if out.get("error"):
            raise ToolError(redact(str(out["error"])))
        return out.get("result") or {}

    def autosave_and_stop(self) -> None:
        """Idle close: save the scene first so nothing is lost; the next call reopens it."""
        with self.lock:
            if self._alive():
                with contextlib.suppress(Exception):
                    self._send("save", {"name": AUTOSAVE, "glb": False})
            self.stop()

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            with contextlib.suppress(OSError):
                with socket.create_connection((ALLOWED_HOST, self.cfg["worker_port"]), timeout=2) as s:
                    s.sendall(b"quit\n")
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


def list_assets(assets_dir: str, search: str = "") -> list[dict[str, str]]:
    out = []
    if not os.path.isdir(assets_dir):
        return out
    q = search.lower().strip()
    for sect in sorted(os.listdir(assets_dir)):
        sd = os.path.join(assets_dir, sect)
        if not os.path.isdir(sd) or sect.startswith((".", "_")):
            continue
        for name in sorted(os.listdir(sd)):
            d = os.path.join(sd, name)
            if not os.path.isdir(d) or not FILE_RE.match(name) or (q and q not in name.lower() and q not in sect.lower()):
                continue
            if any(f.lower().endswith(".glb") and "_voxels" not in f.lower() for f in os.listdir(d)):
                out.append({"asset": name, "group": sect})
            if len(out) >= 200:
                return out
    return out


def build_server(cfg: dict[str, Any], worker: Worker | None = None) -> FastMCP:
    allowed_hosts, allowed_origins = _build_allowed_hosts(cfg)
    mcp = FastMCP(
        name="Local-Brain Blender", instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
        streamable_http_path=f"/{cfg['secret']}/mcp",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                                     allowed_hosts=allowed_hosts, allowed_origins=allowed_origins),
    )
    worker = worker or Worker(cfg)
    calls: deque[float] = deque()
    state = {"last": time.monotonic()}
    log_path = os.path.join(cfg["root"], "Logs", "blender-bridge.log")
    mcp._lb_worker = worker  # type: ignore[attr-defined]
    mcp._lb_state = state  # type: ignore[attr-defined]

    def log(tool: str, args: dict[str, Any], ok: bool, note: str = "") -> None:
        with contextlib.suppress(OSError):
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(redact(json.dumps({"t": datetime.datetime.now().isoformat(timespec="seconds"), "tool": tool,
                                            "args": args, "ok": ok, "note": note[:200]})) + "\n")

    async def run(tool: str, cmd: str, args: dict[str, Any]) -> dict[str, Any]:
        state["last"] = time.monotonic()
        if os.path.exists(os.path.join(cfg["work"], "BLENDER-OFF")):
            raise ToolError("The Blender bridge is switched off on the hub (BLENDER-OFF).")
        now = time.monotonic()
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= RATE_LIMIT_PER_MIN:
            raise ToolError("Too many calls this minute; wait a moment.")
        calls.append(now)
        try:
            res = await asyncio.wait_for(asyncio.to_thread(worker.call, cmd, args), CALL_TIMEOUT_SECS + 10)
        except ToolError as e:
            log(tool, args, False, str(e))
            raise
        except asyncio.TimeoutError:
            log(tool, args, False, "timeout")
            raise ToolError("Blender took too long on that step.")
        except Exception as e:  # noqa: BLE001
            log(tool, args, False, str(e))
            raise ToolError("Blender bridge error: " + redact(str(e))[:300])
        log(tool, args, True)
        return res

    def text(res: Any) -> str:
        s = json.dumps(res, indent=1)
        return redact(s if len(s) < 18000 else s[:18000] + "\n...(cut)")

    @mcp.tool(name="bl_scene")
    async def bl_scene() -> str:
        """List what is in the Blender scene: every object's name, size in metres, position, rotation, faces, material.
        Call this first, and whenever you are unsure of object names."""
        return text(await run("bl_scene", "scene", {}))

    @mcp.tool(name="bl_new")
    async def bl_new() -> str:
        """Start over with an empty scene (unsaved work is lost; bl_save first if it matters)."""
        return text(await run("bl_new", "new", {}))

    @mcp.tool(name="bl_assets")
    async def bl_assets(search: str = "") -> str:
        """List Local-Brain game assets (3D models) you can bring in with bl_import_asset. Optional search word."""
        state["last"] = time.monotonic()
        return text({"assets": list_assets(cfg["assets"], search[:40])})

    @mcp.tool(name="bl_import_asset")
    async def bl_import_asset(asset: str) -> str:
        """Bring a game asset into the scene by its name from bl_assets (e.g. "sticky_icky"). The original file is never changed."""
        if not FILE_RE.match(asset or ""):
            raise ToolError("asset name: letters, numbers, _ and - only")
        return text(await run("bl_import_asset", "import_asset", {"asset": asset}))

    @mcp.tool(name="bl_add")
    async def bl_add(shape: Shape, name: Optional[str] = None,
                     location: Optional[list[float]] = Field(default=None, description="[x, y, z] metres"),
                     size: float = Field(default=1.0, ge=0.01, le=100, description="metres across"),
                     color: Optional[str] = Field(default=None, description="hex like #c83c3c")) -> str:
        """Add a basic shape (cube, sphere, cylinder, cone, torus, plane, monkey) and optionally name and colour it."""
        return text(await run("bl_add", "add", {"shape": shape, "name": name, "location": location, "size": size, "color": color}))

    @mcp.tool(name="bl_edit")
    async def bl_edit(object: str,
                      location: Optional[list[float]] = Field(default=None, description="[x, y, z] metres"),
                      rotation_deg: Optional[list[float]] = Field(default=None, description="[x, y, z] degrees"),
                      scale: Optional[list[float]] = Field(default=None, description="[x, y, z] multipliers"),
                      rename: Optional[str] = None,
                      color: Optional[str] = Field(default=None, description="hex like #c83c3c"),
                      roughness: Optional[float] = Field(default=None, ge=0, le=1),
                      metallic: Optional[float] = Field(default=None, ge=0, le=1),
                      smooth: Optional[bool] = Field(default=None, description="smooth (true) or flat (false) shading"),
                      duplicate: bool = Field(default=False, description="copy the object first and edit the copy"),
                      delete: bool = False) -> str:
        """Move, rotate, scale, rename, recolour, smooth/flat shade, duplicate or delete one object."""
        return text(await run("bl_edit", "edit", {"object": object, "location": location, "rotation_deg": rotation_deg,
                                                   "scale": scale, "rename": rename, "color": color, "roughness": roughness,
                                                   "metallic": metallic, "smooth": smooth,
                                                   "duplicate": duplicate or None, "delete": delete or None}))

    @mcp.tool(name="bl_modifier")
    async def bl_modifier(object: str, kind: ModKind,
                          amount: Optional[float] = Field(default=None, description=(
                              "decimate: keep ratio 0.01-1; subdivision: levels 1-3; remesh: voxel size m; bevel: width m; "
                              "smooth: factor 0-2; weld: distance m; solidify: thickness m")),
                          segments: Optional[int] = Field(default=None, ge=1, le=30, description="bevel segments or smooth repeats"),
                          axis: Optional[Literal["x", "y", "z"]] = Field(default=None, description="mirror axis")) -> str:
        """Change a mesh's shape with a modifier, applied right away: decimate (fewer faces), subdivision (smoother),
        remesh (rebuild as clean even mesh), bevel, smooth, weld (merge close points), mirror, solidify, triangulate.
        Reports faces before and after."""
        return text(await run("bl_modifier", "modifier", {"object": object, "kind": kind, "amount": amount,
                                                           "segments": segments, "axis": axis}))

    @mcp.tool(name="bl_cleanup")
    async def bl_cleanup(object: str,
                         merge_distance: Optional[float] = Field(default=None, ge=0, le=0.5, description="merge points closer than this (m), e.g. 0.0001"),
                         delete_loose: bool = Field(default=False, description="remove stray points with no faces"),
                         fill_holes: Optional[int] = Field(default=None, ge=3, le=64, description="fill holes up to this many sides"),
                         dissolve_angle_deg: Optional[float] = Field(default=None, ge=0.1, le=30, description="simplify flat areas"),
                         recalc_normals: bool = Field(default=True, description="point faces outward")) -> str:
        """Tidy a mesh: merge doubled points, drop loose bits, fill holes, simplify flat areas, fix inside-out faces."""
        return text(await run("bl_cleanup", "cleanup", {"object": object, "merge_distance": merge_distance,
                                                         "delete_loose": delete_loose or None, "fill_holes": fill_holes,
                                                         "dissolve_angle_deg": dissolve_angle_deg,
                                                         "recalc_normals": recalc_normals}))

    @mcp.tool(name="bl_render")
    async def bl_render(view: View = "three_quarter", object: Optional[str] = None,
                        size: int = Field(default=512, ge=128, le=768), samples: int = Field(default=12, ge=1, le=32)) -> list:
        """Take a picture of the scene (or one object) so you can SEE your work. Auto camera and lights, CPU render.
        Returns the image plus where it was saved on the hub."""
        res = await run("bl_render", "render", {"view": view, "object": object, "size": size, "samples": samples})
        img_path = str(res.get("image") or "")
        work = os.path.abspath(cfg["work"])
        if not img_path or not os.path.abspath(img_path).startswith(work + os.sep) or not os.path.isfile(img_path):
            raise ToolError("render finished but the picture is missing")
        with open(img_path, "rb") as fh:
            data = fh.read()
        return [text(res), Image(data=data, format="jpeg")]

    @mcp.tool(name="bl_save")
    async def bl_save(name: str, glb: bool = True) -> str:
        """Save the scene as <name>.blend (and <name>.glb for games) in the hub's Blender work folder."""
        if not FILE_RE.match(name or ""):
            raise ToolError("file name: letters, numbers, _ and - only")
        return text(await run("bl_save", "save", {"name": name, "glb": glb}))

    @mcp.tool(name="bl_open")
    async def bl_open(name: str) -> str:
        """Open a scene you saved earlier with bl_save (by name)."""
        if not FILE_RE.match(name or ""):
            raise ToolError("file name: letters, numbers, _ and - only")
        return text(await run("bl_open", "open", {"name": name}))

    return mcp


def build_app(cfg: dict[str, Any], worker: Worker | None = None) -> Starlette:
    mcp = build_server(cfg, worker)
    secret = cfg["secret"]
    mcp_path, health_path = f"/{secret}/mcp", f"/{secret}/health"
    allowed_hosts, _ = _build_allowed_hosts(cfg)

    async def health(request: Request):
        if not _host_matches(request.headers.get("host", ""), allowed_hosts):
            return PlainTextResponse("Invalid Host header", status_code=421)
        return JSONResponse({"ok": True})

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            yield

    app = Starlette(routes=[Route(health_path, health, methods=["GET"]), Mount("/", app=mcp.streamable_http_app())],
                    lifespan=lifespan)
    app.add_middleware(_GateAndBodyLimitMiddleware, allowed_paths=frozenset({mcp_path, health_path}), max_bytes=MAX_BODY_BYTES)
    app.state.mcp = mcp
    return app


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Local-Brain Blender bridge for Gemini Web")
    ap.add_argument("--check", action="store_true", help="check settings and Blender, then exit")
    a = ap.parse_args(argv)
    try:
        cfg = load_config(os.environ.get("LOCALAI_ROOT") or DEFAULT_ROOT)
    except (ValueError, OSError) as e:
        print("Config error: %s" % redact(str(e)), file=sys.stderr)
        return 1
    if a.check:
        try:
            exe = find_blender(cfg)
        except ToolError as e:
            print(str(e), file=sys.stderr)
            return 1
        mcp = build_server(cfg)
        names = tuple(mcp._tool_manager._tools.keys())  # type: ignore[attr-defined]
        if names != TOOL_NAMES:
            print("tool mismatch: %s" % (names,), file=sys.stderr)
            return 1
        print("blender-bridge %s check OK" % VERSION)
        print("  blender: %s" % exe)
        print("  work:    %s" % cfg["work"])
        print("  bind:    127.0.0.1:%d (worker 127.0.0.1:%d)" % (cfg["port"], cfg["worker_port"]))
        print("  tools:   %s" % ", ".join(TOOL_NAMES))
        return 0
    for p in (cfg["port"], cfg["worker_port"]):
        if not _check_port_free(ALLOWED_HOST, p):
            print("Port %d on 127.0.0.1 is already in use (is the Blender bridge already on?)." % p, file=sys.stderr)
            return 1
    os.makedirs(cfg["work"], exist_ok=True)
    app = build_app(cfg)
    mcp = app.state.mcp
    worker: Worker = mcp._lb_worker
    state = mcp._lb_state
    server = uvicorn.Server(uvicorn.Config(app, host=ALLOWED_HOST, port=cfg["port"], log_level="warning", access_log=False))
    stop = threading.Event()

    def watcher() -> None:
        while not stop.wait(15):
            if worker.proc is not None and time.monotonic() - worker.last_used > WORKER_IDLE_SECS and not worker.lock.locked():
                print("Blender idle 15 min; saving to _autosave and closing it (it reopens on the next call).", flush=True)
                worker.autosave_and_stop()
            if cfg["idle_off_minutes"] and time.monotonic() - state["last"] > cfg["idle_off_minutes"] * 60:
                print("Idle timeout reached; shutting down blender-bridge.", flush=True)
                server.should_exit = True
                return
    threading.Thread(target=watcher, daemon=True).start()
    print("blender-bridge %s ready" % VERSION)
    print(("https://%s/%s/mcp" % (cfg["public_host"], cfg["secret"])) if cfg["public_host"]
          else ("http://127.0.0.1:%d/%s/mcp" % (cfg["port"], cfg["secret"])))
    sys.stdout.flush()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        worker.autosave_and_stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
