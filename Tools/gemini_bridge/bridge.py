"""One-way MCP Streamable HTTP bridge for Local-Brain -> Gemini Web."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from typing import Any, Literal, Optional

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

VERSION = "1.0"
TOOL_NAMES = (
    "lb_inbox_list",
    "lb_inbox_read",
    "lb_reply_submit",
    "lb_status",
    "lb_logs",
    "lb_docs",
)

DEFAULT_ROOT = r"C:\LocalAI"
DEFAULT_PANEL_URL = "http://127.0.0.1:8190"
DEFAULT_PORT = 8197
DEFAULT_IDLE_MINUTES = 120
ALLOWED_HOST = "127.0.0.1"

MAX_RESPONSE_CHARS = 20_000
MAX_BODY_BYTES = 256 * 1024
MAX_DOC_BYTES = 5 * 1024 * 1024
MAX_REPLIES_PER_ITEM = 5
TOOL_TIMEOUT_SECS = 30.0
RATE_LIMIT_PER_MIN = 60
DAILY_REPLY_LIMIT = 300

SERVER_INSTRUCTIONS = (
    "Local-Brain review desk. Start with lb_inbox_list, read an item with "
    "lb_inbox_read (page long files), answer with lb_reply_submit. "
    "lb_status/lb_logs/lb_docs are read-only context. You cannot start jobs "
    "or change anything except writing review replies."
)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{5,80}$")
NODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
REPLY_FILE_RE = re.compile(r"^r([1-9][0-9]*)\.json$")
DRIVE_RE = re.compile(r"^[A-Za-z]:")
SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")

KIND_VALUES = ("code_review", "video_check", "plan_review", "log_triage", "question")
KindLiteral = Literal["code_review", "video_check", "plan_review", "log_triage", "question"]
StatusFilterLiteral = Literal["pending", "answered", "done", "all"]
VerdictLiteral = Literal["GO", "NO-GO", "OK", "PROBLEM", "UNSURE", "NEEDS-INFO", "NONE"]
SeverityLiteral = Literal["blocker", "should", "nit"]
StatusSectionLiteral = Literal[
    "cluster", "pcs", "board", "queue", "services", "storage", "glia", "usage", "node"
]
LogWhichLiteral = Literal["panel", "queue", "runner", "video_eye", "tool_calls", "glia"]
DocsActionLiteral = Literal["list", "read"]

DIRECT_LOG_FILES = {
    "video_eye": os.path.join("Logs", "video-eye-server.txt"),
    "tool_calls": os.path.join("Logs", "tool-calls.jsonl"),
    "glia": os.path.join("Logs", "glia-jobs.jsonl"),
}

EXACT_ALLOWLIST_DOCS = frozenset(
    {
        "panel/guide.md",
        "panel/devlog.md",
        "panel/local-brain-todo.md",
        "hardware-and-cluster.md",
        "agents.md",
        "claude.md",
        "library/archive/index.md",
        "library/archive/docs-index.md",
    }
)

BLOCKED_DIRS = frozenset({"keys", ".git", ".claude"})
BLOCKED_TOP_DIRS = frozenset({"brainstem"})   # the Brainstem app folder (approvals); Staged\brainstem docs stay readable
BLOCKED_REL_PATHS = frozenset(
    {
        "panel/panel-config.json",
        "panel/remote.json",
        "panel/nodes.json",
        "panel/phone.json",
        "panel/site.json",
        "panel/connectors.json",
        "logs/remote.log",
    }
)
BLOCKED_PANEL_FILES = frozenset(
    {
        "panel-config.json",
        "remote.json",
        "nodes.json",
        "phone.json",
        "site.json",
        "connectors.json",
    }
)
BLOCKED_NAME_SUBSTRINGS = ("token", "secret", "credential", "password")
BLOCKED_KEY_EXTS = (".pem", ".key", ".pfx")
BLOCKED_BINARY_EXTS = frozenset(
    {
        ".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".flv",
        ".exe", ".dll", ".so", ".dylib", ".pyd", ".pyc", ".pyo",
        ".bin", ".dat", ".db", ".sqlite", ".sqlite3",
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tif", ".tiff",
        ".pdf", ".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz",
        ".mp3", ".wav", ".flac", ".ogg", ".m4a",
        ".woff", ".woff2", ".ttf", ".otf",
        ".gguf", ".safetensors", ".pt", ".pth", ".onnx",
        ".obj", ".fbx", ".blend", ".glb", ".gltf",
        ".class", ".jar", ".msi", ".cab", ".iso",
    }
)

REDACT_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"github_pat_\w{20,}"),
    re.compile(r"xox[abp]-[\w-]{10,}"),
    re.compile(r"Bearer\s+[\w.-]{16,}"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*\S+"),
)

_SECRET_LOCK = threading.Lock()
_ACTIVE_SECRETS: set[str] = set()


def _register_secret(secret: str) -> None:
    if secret and len(secret) >= 8:
        with _SECRET_LOCK:
            _ACTIVE_SECRETS.add(secret)


def redact(text: str) -> str:
    """Mask bridge secrets and common credential patterns."""
    if not isinstance(text, str) or not text:
        return text
    out = text
    with _SECRET_LOCK:
        active = sorted(_ACTIVE_SECRETS, key=len, reverse=True)
    for sec in active:
        if sec in out:
            out = out.replace(sec, "[redacted]")
    for pat in REDACT_PATTERNS:
        out = pat.sub("[redacted]", out)
    return out


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, list):
        return [_redact_obj(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _redact_obj(v) for k, v in obj.items()}
    return obj


def _is_blocked_rel(parts: list[str], resolved_abs: str | None = None) -> bool:
    """Return True if any segment or target matches the always-blocked list."""
    lower_parts = [p.lower() for p in parts if p]
    if not lower_parts:
        return True

    joined = "/".join(lower_parts)
    if lower_parts[0] in BLOCKED_TOP_DIRS:
        return True
    if joined in BLOCKED_REL_PATHS:
        return True

    for seg in lower_parts[:-1]:
        if seg in BLOCKED_DIRS:
            return True
        for sub in BLOCKED_NAME_SUBSTRINGS:
            if sub in seg:
                return True

    name = lower_parts[-1]
    if name in BLOCKED_DIRS:
        return True
    if name == ".env" or name.startswith(".env.") or name.endswith(".env"):
        return True
    if name == "mcp.json":
        return True
    if name.endswith(BLOCKED_KEY_EXTS):
        return True
    for sub in BLOCKED_NAME_SUBSTRINGS:
        if sub in name:
            return True

    _, ext = os.path.splitext(name)
    if ext in BLOCKED_BINARY_EXTS:
        return True

    parent = lower_parts[-2] if len(lower_parts) >= 2 else ""
    if parent == "panel" and name in BLOCKED_PANEL_FILES:
        return True
    if parent == "logs" and name == "remote.log":
        return True

    if resolved_abs:
        parent_dir = os.path.basename(os.path.dirname(resolved_abs)).lower()
        base_name = os.path.basename(resolved_abs).lower()
        if parent_dir == "panel" and base_name in BLOCKED_PANEL_FILES:
            return True
        if parent_dir == "logs" and base_name == "remote.log":
            return True
        if parent_dir in BLOCKED_DIRS:
            return True

    return False


def safe_path(base: str, rel: str) -> str:
    """Resolve rel under base; raise ValueError if outside base or blocked."""
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("Path must be a non-empty relative path.")
    if "\x00" in rel:
        raise ValueError("Path contains a NUL byte.")
    if rel.startswith(("\\\\", "//", "/", "\\")):
        raise ValueError("Absolute and UNC paths are not allowed.")
    if DRIVE_RE.match(rel) or os.path.isabs(rel):
        raise ValueError("Absolute paths and drive letters are not allowed.")

    norm_rel = rel.replace("\\", "/")
    raw_parts = norm_rel.split("/")
    parts: list[str] = []
    for part in raw_parts:
        if part == "..":
            raise ValueError("Parent directory traversal ('..') is not allowed.")
        if part in ("", "."):
            continue
        parts.append(part)
    if not parts:
        raise ValueError("Path is empty.")

    if _is_blocked_rel(parts):
        raise ValueError("Access to this path is blocked.")

    base_real = os.path.realpath(base)
    cand_joined = os.path.join(base_real, *parts)
    cand_real = os.path.realpath(cand_joined)

    norm_base = os.path.normcase(base_real)
    norm_cand = os.path.normcase(cand_real)
    try:
        common = os.path.commonpath([norm_base, norm_cand])
    except ValueError:
        raise ValueError("Path resolves outside the allowed directory.") from None
    if common != norm_base:
        raise ValueError("Path resolves outside the allowed directory.")

    rel_from_base = os.path.relpath(cand_real, base_real)
    if rel_from_base in (".", ""):
        raise ValueError("Path resolves to the base directory itself.")
    resolved_parts = rel_from_base.replace("\\", "/").split("/")
    if any(p == ".." for p in resolved_parts):
        raise ValueError("Path resolves outside the allowed directory.")
    if _is_blocked_rel(resolved_parts, resolved_abs=cand_real):
        raise ValueError("Access to this path is blocked.")

    return cand_real


def _matches_doc_allowlist(rel_posix: str) -> bool:
    """Check whether a normalized root-relative POSIX path is in the docs allowlist."""
    low = rel_posix.replace("\\", "/").lstrip("/").lower()
    if low in EXACT_ALLOWLIST_DOCS:
        return True
    parts = low.split("/")
    if len(parts) == 2 and parts[0] == "panel":
        if parts[1].startswith("plan-") and parts[1].endswith(".md"):
            return True
    if len(parts) >= 2 and parts[0] == "staged":
        if parts[-1].endswith((".md", ".patch", ".diff")):
            return True
    if len(parts) >= 2 and parts[0] == "handoff":
        if parts[-1].endswith(".md"):
            return True
    return False


def _guess_kind(path_or_name: str) -> str:
    low = path_or_name.lower()
    if low.endswith((".patch", ".diff")):
        return "diff"
    if low.endswith((".log", ".jsonl")):
        return "log"
    if low.endswith(".md"):
        return "markdown"
    if low.endswith(".json"):
        return "json"
    return "text"


def _validate_item_id(item_id: str) -> str:
    if not isinstance(item_id, str) or not ID_RE.match(item_id):
        raise ValueError("Invalid item_id format.")
    return item_id


def _normalize_public_host(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if "://" in val:
        parsed = urllib.parse.urlparse(val)
        val = parsed.netloc
    return val.strip().rstrip("/")


def _validate_panel_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError("LB_PANEL must be an http://127.0.0.1 URL.")
    return url.rstrip("/")


def _atomic_write_text(target_path: str, content: str, private: bool = False) -> None:
    parent = os.path.dirname(target_path)
    os.makedirs(parent, exist_ok=True)
    tmp_name = f".{os.path.basename(target_path)}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    tmp_path = os.path.join(parent, tmp_name)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        mode = 0o600 if private else 0o644
        fd = os.open(tmp_path, flags, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
        if private and os.name != "nt":
            try:
                os.chmod(target_path, 0o600)
            except OSError:
                pass
    except BaseException:
        with contextlib.suppress(OSError):
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        raise


def load_config(root: str) -> dict[str, Any]:
    """Read or create Keys/gemini-bridge.json and apply environment overrides."""
    root_abs = os.path.abspath(root or os.environ.get("LOCALAI_ROOT") or DEFAULT_ROOT)
    keys_dir = os.path.join(root_abs, "Keys")
    cfg_path = os.path.join(keys_dir, "gemini-bridge.json")

    raw: dict[str, Any] = {}
    created = False
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if not isinstance(loaded, dict):
                raise ValueError("Keys/gemini-bridge.json must contain a JSON object.")
            raw = loaded
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in Keys/gemini-bridge.json: {exc}") from exc
    else:
        raw = {
            "port": DEFAULT_PORT,
            "secret": secrets.token_urlsafe(32),
            "public_host": "",
            "idle_off_minutes": DEFAULT_IDLE_MINUTES,
        }
        _atomic_write_text(cfg_path, json.dumps(raw, indent=2) + "\n", private=True)
        created = True

    host = str(raw.get("host", ALLOWED_HOST)).strip()
    if host != ALLOWED_HOST:
        raise ValueError(f"Refusing to bind non-local host '{host}'; only 127.0.0.1 is allowed.")

    secret = str(raw.get("secret") or "").strip()
    if not secret:
        secret = secrets.token_urlsafe(32)
        raw["secret"] = secret
        _atomic_write_text(cfg_path, json.dumps(raw, indent=2) + "\n", private=True)
    if not SECRET_RE.match(secret):
        raise ValueError("Bridge secret must be 16-128 URL-safe characters.")

    port_val = os.environ.get("GB_PORT")
    try:
        port = int(port_val) if port_val else int(raw.get("port", DEFAULT_PORT))
    except (TypeError, ValueError) as exc:
        raise ValueError("Port must be a valid integer.") from exc
    if not (1 <= port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")

    try:
        idle_minutes = int(raw.get("idle_off_minutes", DEFAULT_IDLE_MINUTES))
    except (TypeError, ValueError) as exc:
        raise ValueError("idle_off_minutes must be an integer.") from exc
    if idle_minutes < 0:
        raise ValueError("idle_off_minutes cannot be negative.")

    panel_url = _validate_panel_url(os.environ.get("LB_PANEL") or DEFAULT_PANEL_URL)
    queue_dir = os.path.abspath(
        os.environ.get("LB_REVIEW_QUEUE") or os.path.join(root_abs, "Review-Queue")
    )
    public_host = _normalize_public_host(str(raw.get("public_host") or ""))

    _register_secret(secret)

    return {
        "root": root_abs,
        "config_path": cfg_path,
        "created_config": created,
        "host": ALLOWED_HOST,
        "port": port,
        "secret": secret,
        "public_host": public_host,
        "idle_off_minutes": idle_minutes,
        "panel_url": panel_url,
        "review_queue": queue_dir,
    }


def _ensure_queue_dirs(queue_dir: str) -> None:
    for sub in ("pending", "replies", "done"):
        os.makedirs(os.path.join(queue_dir, sub), exist_ok=True)


def _read_text_file(abs_path: str, max_bytes: int = MAX_DOC_BYTES) -> str:
    if not os.path.isfile(abs_path):
        raise ValueError("File not found.")
    size = os.path.getsize(abs_path)
    if size > max_bytes:
        raise ValueError(f"File exceeds the {max_bytes // (1024 * 1024)} MB size limit.")
    with open(abs_path, "rb") as fh:
        head = fh.read(8192)
        if b"\x00" in head:
            raise ValueError("Binary files cannot be read.")
        rest = fh.read()
    data = head + rest
    if b"\x00" in data:
        raise ValueError("Binary files cannot be read.")
    return data.decode("utf-8", errors="replace")


def _tail_text_file(abs_path: str, max_lines: int, max_scan_bytes: int = 2 * 1024 * 1024) -> list[str]:
    """Read the last max_lines lines from a UTF-8 text file without loading huge logs."""
    size = os.path.getsize(abs_path)
    chunk_size = 65536
    buf = b""
    with open(abs_path, "rb") as fh:
        pos = size
        scanned = 0
        while pos > 0 and scanned < max_scan_bytes:
            step = min(chunk_size, pos, max_scan_bytes - scanned)
            pos -= step
            fh.seek(pos)
            chunk = fh.read(step)
            if b"\x00" in chunk:
                raise ValueError("Binary files cannot be read.")
            buf = chunk + buf
            scanned += step
            if buf.count(b"\n") >= max_lines + 1:
                break
    text = buf.decode("utf-8", errors="replace")
    lines = text.splitlines()
    return lines[-max_lines:]


def _panel_get_json(panel_url: str, path_and_query: str, timeout: float = 10.0) -> Any:
    """Perform a direct GET to 127.0.0.1 panel (no proxies, no outbound network)."""
    base = _validate_panel_url(panel_url)
    url = base + path_and_query
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024)
    return json.loads(raw.decode("utf-8", errors="replace"))


def _format_callosum_board(data: Any) -> str:
    if not isinstance(data, dict):
        return "Board data unavailable."
    lines: list[str] = []
    problem = data.get("problem")
    if problem:
        lines.append(f"Problem: {problem}")
    board = data.get("board")
    if not isinstance(board, list) or not board:
        lines.append("Board: no active holds.")
        return "\n".join(lines)
    for row in board[:50]:
        if not isinstance(row, dict):
            continue
        chat = row.get("chat") or "unknown"
        status = row.get("status") or "unknown"
        holds = row.get("holds") or []
        holds_str = ", ".join(str(h) for h in holds) if isinstance(holds, list) else str(holds)
        parts = [f"- {chat} [{status}]"]
        if holds_str:
            parts.append(f"holds: {holds_str}")
        if row.get("doing"):
            parts.append(f"doing: {row['doing']}")
        if row.get("done_by"):
            parts.append(f"done_by: {row['done_by']}")
        if row.get("panel_job"):
            parts.append(f"job: {row['panel_job']}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _format_glia_summary(data: Any) -> str:
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        return data["text"]
    if isinstance(data, list):
        if not data:
            return "Glia: no jobs."
        lines = [f"Glia jobs: {len(data)}"]
        for item in data[:25]:
            if isinstance(item, dict):
                jid = item.get("id") or item.get("job_id") or "?"
                st = item.get("status") or item.get("state") or "?"
                kind = item.get("kind") or item.get("type") or item.get("name") or ""
                lines.append(f"- {jid} [{st}] {kind}".strip())
            else:
                lines.append(f"- {str(item)[:160]}")
        return "\n".join(lines)
    if isinstance(data, dict):
        lines = []
        for key in ("status", "summary", "running", "queued", "active", "recent", "jobs"):
            if key not in data:
                continue
            val = data[key]
            if isinstance(val, list):
                lines.append(f"{key}: {len(val)}")
                for row in val[:15]:
                    if isinstance(row, dict):
                        jid = row.get("id") or row.get("job_id") or row.get("name") or "?"
                        st = row.get("status") or row.get("state") or ""
                        lines.append(f"  - {jid} {f'[{st}]' if st else ''}".strip())
                    else:
                        lines.append(f"  - {str(row)[:140]}")
            else:
                lines.append(f"{key}: {str(val)[:200]}")
        if lines:
            return "\n".join(lines)
        return json.dumps(data, ensure_ascii=False)[:4000]
    return str(data)[:4000]


def _trim_text(text: str, max_chars: int = 18_500, tail: bool = False) -> str:
    if len(text) <= max_chars:
        return text
    if tail:
        prefix = "...[earlier output trimmed]\n"
        return prefix + text[-(max_chars - len(prefix)):]
    suffix = "\n...[output trimmed]"
    return text[: max_chars - len(suffix)] + suffix


def _page_text(
    name: str,
    kind: str,
    full_text: str,
    offset: int,
    limit: int,
    overhead: int = 400,
) -> tuple[str, int | None]:
    """Slice text so the serialized JSON response stays strictly <= 20,000 chars."""
    if offset < 0:
        raise ValueError("offset must be >= 0.")
    if limit < 1:
        raise ValueError("limit must be >= 1.")
    total = len(full_text)
    if offset >= total:
        return "", None

    cap = min(limit, MAX_RESPONSE_CHARS - overhead)
    if cap < 1:
        cap = 1
    chunk = full_text[offset : offset + cap]

    # Shrink chunk if JSON escaping (newlines, quotes, unicode) expands past budget.
    while chunk:
        probe = json.dumps(
            {
                "name": name,
                "kind": kind,
                "chars": total,
                "offset": offset,
                "text": chunk,
                "next_offset": offset + len(chunk),
            },
            ensure_ascii=False,
        )
        if len(probe) <= MAX_RESPONSE_CHARS - 250:
            break
        over = len(probe) - (MAX_RESPONSE_CHARS - 250)
        cut = max(1, over // 2)
        chunk = chunk[: max(1, len(chunk) - cut)]
        if len(chunk) == 1:
            break

    next_off = offset + len(chunk)
    return chunk, (next_off if next_off < total else None)


# --- Pydantic tool schemas ---

class Finding(BaseModel):
    severity: SeverityLiteral
    file: Optional[str] = None
    line: Optional[int] = None
    text: str


class InboxItemSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    kind: str
    title: str
    from_: str = Field(alias="from", serialization_alias="from")
    priority: str
    created: str
    replies: int
    files: list[str]


class InboxListOut(BaseModel):
    items: list[InboxItemSummary]
    total: int


class ReplySummary(BaseModel):
    rev: int
    at: str
    by: str
    verdict: str
    summary: str
    findings_count: int
    patch_file: Optional[str] = None


class InboxReadOut(BaseModel):
    # Envelope mode fields
    item: Optional[dict[str, Any]] = None
    replies: Optional[list[ReplySummary]] = None
    location: Optional[Literal["pending", "done"]] = None
    # Paged file mode fields
    name: Optional[str] = None
    kind: Optional[str] = None
    chars: Optional[int] = None
    offset: Optional[int] = None
    text: Optional[str] = None
    next_offset: Optional[int] = None


class ReplySubmitOut(BaseModel):
    ok: bool
    item_id: str
    rev: int
    saved: str


class StatusOut(BaseModel):
    section: str
    text: str


class LogsOut(BaseModel):
    which: str
    lines: int
    text: str


class DocEntry(BaseModel):
    path: str
    chars: int
    modified: str


class DocsOut(BaseModel):
    # List mode fields
    files: Optional[list[DocEntry]] = None
    total: Optional[int] = None
    # Read mode fields
    name: Optional[str] = None
    kind: Optional[str] = None
    chars: Optional[int] = None
    offset: Optional[int] = None
    text: Optional[str] = None
    next_offset: Optional[int] = None


# --- Bridge runtime state ---

class BridgeState:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.root = cfg["root"]
        self.queue_dir = cfg["review_queue"]
        self.panel_url = cfg["panel_url"]
        self.secret = cfg["secret"]
        self.log_path = os.path.join(self.root, "Logs", "tool-calls.jsonl")

        self.last_activity = time.monotonic()
        self._rate_lock = threading.Lock()
        self._call_times: deque[float] = deque()
        self._reply_day = ""
        self._reply_count = 0
        self._reply_lock = threading.Lock()
        self._log_lock = threading.Lock()

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def is_switched_off(self) -> bool:
        return os.path.exists(os.path.join(self.queue_dir, "BRIDGE-OFF"))

    def check_rate_limit(self, is_reply: bool = False) -> None:
        now = time.monotonic()
        today = datetime.date.today().isoformat()
        with self._rate_lock:
            while self._call_times and now - self._call_times[0] >= 60.0:
                self._call_times.popleft()
            if len(self._call_times) >= RATE_LIMIT_PER_MIN:
                raise ToolError(f"Rate limit exceeded: max {RATE_LIMIT_PER_MIN} calls per minute.")
            if is_reply:
                if self._reply_day != today:
                    self._reply_day = today
                    self._reply_count = 0
                if self._reply_count >= DAILY_REPLY_LIMIT:
                    raise ToolError(
                        f"Daily reply limit exceeded: max {DAILY_REPLY_LIMIT} replies per day."
                    )
            self._call_times.append(now)

    def record_reply_sent(self) -> None:
        today = datetime.date.today().isoformat()
        with self._rate_lock:
            if self._reply_day != today:
                self._reply_day = today
                self._reply_count = 0
            self._reply_count += 1

    def log_tool_call(
        self, tool: str, args: dict[str, Any], ok: bool, result_str: str, elapsed: float
    ) -> None:
        try:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            args_json = redact(json.dumps(args, ensure_ascii=False, separators=(",", ":")))[:300]
            res_cut = redact(result_str)[:300]
            entry = {
                "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "server": "gemini-bridge",
                "tool": tool,
                "args": args_json,
                "ok": ok,
                "result": res_cut,
                "secs": round(elapsed, 3),
            }
            line = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
            with self._log_lock:
                with open(self.log_path, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line)
        except OSError:
            pass

    def _count_replies(self, item_id: str) -> int:
        reply_dir = os.path.join(self.queue_dir, "replies", item_id)
        if not os.path.isdir(reply_dir):
            return 0
        count = 0
        try:
            for name in os.listdir(reply_dir):
                if REPLY_FILE_RE.match(name):
                    count += 1
        except OSError:
            return 0
        return count

    def _load_replies(self, item_id: str) -> list[ReplySummary]:
        replies_root = os.path.join(self.queue_dir, "replies")
        if not os.path.isdir(replies_root):
            return []
        try:
            reply_dir = safe_path(replies_root, item_id)
        except ValueError:
            return []
        if not os.path.isdir(reply_dir):
            return []

        found: list[tuple[int, str]] = []
        for name in os.listdir(reply_dir):
            m = REPLY_FILE_RE.match(name)
            if m:
                found.append((int(m.group(1)), name))
        found.sort(key=lambda x: x[0])

        out: list[ReplySummary] = []
        for rev, name in found:
            try:
                fpath = safe_path(reply_dir, name)
                data = json.loads(_read_text_file(fpath))
                if not isinstance(data, dict):
                    continue
                findings = data.get("findings")
                out.append(
                    ReplySummary(
                        rev=int(data.get("rev", rev)),
                        at=redact(str(data.get("at", ""))),
                        by=redact(str(data.get("by", ""))),
                        verdict=redact(str(data.get("verdict", ""))),
                        summary=redact(str(data.get("summary", ""))),
                        findings_count=len(findings) if isinstance(findings, list) else 0,
                        patch_file=(
                            redact(str(data["patch_file"]))
                            if data.get("patch_file")
                            else None
                        ),
                    )
                )
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        return out

    def _scan_bucket(self, bucket: Literal["pending", "done"]) -> list[tuple[float, InboxItemSummary]]:
        bucket_dir = os.path.join(self.queue_dir, bucket)
        if not os.path.isdir(bucket_dir):
            return []
        results: list[tuple[float, InboxItemSummary]] = []
        for fname in os.listdir(bucket_dir):
            if not fname.endswith(".json"):
                continue
            item_id = fname[:-5]
            if not ID_RE.match(item_id):
                continue
            try:
                fpath = safe_path(bucket_dir, fname)
                if not os.path.isfile(fpath):
                    continue
                env = json.loads(_read_text_file(fpath))
                if not isinstance(env, dict):
                    continue
            except (OSError, ValueError, json.JSONDecodeError):
                continue

            created_str = str(env.get("created") or "")
            sort_ts = os.path.getmtime(fpath)
            if created_str:
                try:
                    sort_ts = datetime.datetime.fromisoformat(created_str).timestamp()
                except ValueError:
                    pass

            files_raw = env.get("files") or []
            file_names: list[str] = []
            if isinstance(files_raw, list):
                for fobj in files_raw:
                    if isinstance(fobj, dict) and fobj.get("name"):
                        file_names.append(redact(str(fobj["name"])))

            summary = InboxItemSummary(
                id=item_id,
                kind=redact(str(env.get("kind") or "question")),
                title=redact(str(env.get("title") or item_id)),
                from_=redact(str(env.get("from") or "")),
                priority=redact(str(env.get("priority") or "normal")),
                created=redact(created_str),
                replies=self._count_replies(item_id),
                files=file_names,
            )
            results.append((sort_ts, summary))
        return results

    def inbox_list(
        self,
        status: StatusFilterLiteral = "pending",
        kind: Optional[KindLiteral] = None,
        limit: int = 20,
    ) -> InboxListOut:
        limit = max(1, min(50, int(limit)))
        collected: list[tuple[float, InboxItemSummary]] = []
        seen_ids: set[str] = set()

        if status in ("pending", "answered", "all"):
            for ts, item in self._scan_bucket("pending"):
                if status == "pending" and item.replies > 0:
                    continue
                if status == "answered" and item.replies == 0:
                    continue
                seen_ids.add(item.id)
                collected.append((ts, item))

        if status in ("done", "all"):
            for ts, item in self._scan_bucket("done"):
                if item.id in seen_ids:
                    continue
                collected.append((ts, item))

        if kind is not None:
            collected = [(ts, it) for ts, it in collected if it.kind == kind]

        collected.sort(key=lambda pair: (pair[0], pair[1].id), reverse=True)
        total = len(collected)
        items = [it for _, it in collected[:limit]]

        # Keep serialized payload <= 20,000 chars.
        out = InboxListOut(items=items, total=total)
        while len(out.model_dump_json(by_alias=True)) > MAX_RESPONSE_CHARS and out.items:
            out.items.pop()
        return out

    def _find_item(self, item_id: str) -> tuple[Literal["pending", "done"], str, dict[str, Any]]:
        _validate_item_id(item_id)
        for bucket in ("pending", "done"):
            bucket_dir = os.path.join(self.queue_dir, bucket)
            if not os.path.isdir(bucket_dir):
                continue
            fpath = safe_path(bucket_dir, f"{item_id}.json")
            if os.path.isfile(fpath):
                data = json.loads(_read_text_file(fpath))
                if not isinstance(data, dict):
                    raise ValueError("Item envelope is not a JSON object.")
                return bucket, fpath, data
        raise ValueError(f"Item not found: {item_id}")

    def inbox_read(
        self,
        item_id: str,
        file: Optional[str] = None,
        offset: int = 0,
        limit: int = MAX_RESPONSE_CHARS,
    ) -> InboxReadOut:
        location, _, env = self._find_item(item_id)

        if file is None:
            redacted_env = _redact_obj(env)
            replies = self._load_replies(item_id)
            out = InboxReadOut(item=redacted_env, replies=replies, location=location)
            if len(out.model_dump_json()) > MAX_RESPONSE_CHARS:
                if isinstance(redacted_env.get("context"), str):
                    redacted_env["context"] = _trim_text(redacted_env["context"], 6000)
                if isinstance(redacted_env.get("ask"), str):
                    redacted_env["ask"] = _trim_text(redacted_env["ask"], 3000)
                out = InboxReadOut(item=redacted_env, replies=replies, location=location)
            return out

        if not isinstance(file, str) or not file.strip():
            raise ValueError("file must be a non-empty filename.")
        if limit < 1 or limit > MAX_RESPONSE_CHARS:
            raise ValueError(f"limit must be between 1 and {MAX_RESPONSE_CHARS}.")
        if offset < 0:
            raise ValueError("offset must be >= 0.")

        # Block reading listed binary attachments.
        for att in env.get("attachments") or []:
            if isinstance(att, dict):
                att_name = str(att.get("name") or "")
                att_path = str(att.get("local_path") or "")
                if file == att_name or file == att_path:
                    raise ValueError("Binary attachments are not served by the bridge.")

        item_dir = safe_path(os.path.join(self.queue_dir, location), item_id)
        if not os.path.isdir(item_dir):
            raise ValueError(f"No files folder found for item: {item_id}")

        rel_inside: Optional[str] = None
        kind = _guess_kind(file)
        display_name = os.path.basename(file.replace("\\", "/"))

        file_norm = file.replace("\\", "/")
        prefixes = (f"{location}/{item_id}/", f"pending/{item_id}/", f"done/{item_id}/")

        for fobj in env.get("files") or []:
            if not isinstance(fobj, dict):
                continue
            fname = str(fobj.get("name") or "")
            fpath_raw = str(fobj.get("path") or "").replace("\\", "/")
            if file == fname or file_norm == fpath_raw:
                display_name = fname or os.path.basename(fpath_raw)
                kind = str(fobj.get("kind") or _guess_kind(display_name))
                matched_rel = fpath_raw
                for pref in prefixes:
                    if matched_rel.startswith(pref):
                        matched_rel = matched_rel[len(pref):]
                        break
                else:
                    if "/" in matched_rel:
                        raise ValueError("Item file path escapes the item folder.")
                rel_inside = matched_rel
                break

        if rel_inside is None:
            candidate = file_norm
            for pref in prefixes:
                if candidate.startswith(pref):
                    candidate = candidate[len(pref):]
                    break
            rel_inside = candidate

        abs_target = safe_path(item_dir, rel_inside)
        text = redact(_read_text_file(abs_target))
        chunk, next_off = _page_text(display_name, kind, text, offset, limit)
        return InboxReadOut(
            name=redact(display_name),
            kind=redact(kind),
            chars=len(text),
            offset=offset,
            text=chunk,
            next_offset=next_off,
        )

    def reply_submit(
        self,
        item_id: str,
        verdict: VerdictLiteral,
        summary: str,
        findings: Optional[list[Finding]] = None,
        body_markdown: str = "",
        patch: str = "",
    ) -> ReplySubmitOut:
        _validate_item_id(item_id)
        findings_list = findings or []

        if len(summary) > 2000:
            raise ValueError("summary exceeds 2,000 characters.")
        if len(findings_list) > 50:
            raise ValueError("findings exceeds maximum of 50 entries.")
        for f in findings_list:
            if len(f.text) > 1000:
                raise ValueError("A finding text exceeds 1,000 characters.")
        if len(body_markdown) > 20_000:
            raise ValueError("body_markdown exceeds 20,000 characters.")
        if len(patch) > 20_000:
            raise ValueError("patch exceeds 20,000 characters.")

        pending_dir = os.path.join(self.queue_dir, "pending")
        if not os.path.isdir(pending_dir):
            raise ValueError(f"Item not found in pending queue: {item_id}")
        item_file = safe_path(pending_dir, f"{item_id}.json")
        if not os.path.isfile(item_file):
            raise ValueError(f"Item not found in pending queue: {item_id}")

        replies_root = os.path.join(self.queue_dir, "replies")
        os.makedirs(replies_root, exist_ok=True)
        reply_dir = safe_path(replies_root, item_id)

        with self._reply_lock:
            os.makedirs(reply_dir, exist_ok=True)
            existing_revs: list[int] = []
            for name in os.listdir(reply_dir):
                m = REPLY_FILE_RE.match(name)
                if m:
                    existing_revs.append(int(m.group(1)))
            rev = (max(existing_revs) if existing_revs else 0) + 1
            if rev > MAX_REPLIES_PER_ITEM:
                raise ValueError(
                    f"Reply limit reached for {item_id} (max {MAX_REPLIES_PER_ITEM} replies)."
                )

            json_name = f"r{rev}.json"
            patch_name = f"r{rev}.patch" if patch else None
            json_path = safe_path(reply_dir, json_name)
            if os.path.exists(json_path):
                raise ValueError(f"Refusing to overwrite existing reply {json_name}.")

            if patch_name:
                patch_path = safe_path(reply_dir, patch_name)
                if os.path.exists(patch_path):
                    raise ValueError(f"Refusing to overwrite existing patch {patch_name}.")
                _atomic_write_text(patch_path, patch)

            payload = {
                "schema": "lb.review.reply.v1",
                "item_id": item_id,
                "rev": rev,
                "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "by": "gemini-web",
                "verdict": verdict,
                "summary": summary,
                "findings": [f.model_dump() for f in findings_list],
                "body_markdown": body_markdown,
                "patch_file": patch_name,
            }
            _atomic_write_text(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            self.record_reply_sent()

        return ReplySubmitOut(
            ok=True,
            item_id=item_id,
            rev=rev,
            saved=f"replies/{item_id}/{json_name}",
        )

    def status(self, section: StatusSectionLiteral, node: Optional[str] = None) -> StatusOut:
        if section == "node":
            if not node or not NODE_RE.match(node):
                raise ValueError("Section 'node' requires a valid 'node' name.")
            path = f"/api/chat_tool?tool=node_detail&name={urllib.parse.quote(node, safe='')}"
        elif section == "cluster":
            path = "/api/chat_tool?tool=cluster_status"
        elif section == "queue":
            path = "/api/chat_tool?tool=queue_status&limit=20"
        elif section == "services":
            path = "/api/chat_tool?tool=services_status"
        elif section == "storage":
            path = "/api/chat_tool?tool=storage_status"
        elif section == "usage":
            path = "/api/chat_tool?tool=usage_today"
        elif section == "pcs":
            path = "/api/x/status?text=1"
        elif section == "board":
            path = "/api/x/callosum"
        elif section == "glia":
            path = "/api/x/glia?short=1"
        else:
            raise ValueError(f"Unknown status section: {section}")

        try:
            data = _panel_get_json(self.panel_url, path)
        except (urllib.error.URLError, TimeoutError, OSError):
            return StatusOut(section=section, text="Local-Brain is not running.")
        except json.JSONDecodeError:
            return StatusOut(section=section, text="Local-Brain returned invalid JSON.")

        if section == "board":
            text = _format_callosum_board(data)
        elif section == "glia":
            text = _format_glia_summary(data)
        elif isinstance(data, dict) and "text" in data:
            text = str(data["text"])
        else:
            text = json.dumps(data, ensure_ascii=False)

        return StatusOut(section=section, text=_trim_text(redact(text)))

    def logs(self, which: LogWhichLiteral, lines: int = 100) -> LogsOut:
        lines = max(1, min(400, int(lines)))

        if which in ("panel", "queue", "runner"):
            req_lines = min(lines, 40)
            path = f"/api/chat_tool?tool=recent_log&which={which}&lines={req_lines}"
            try:
                data = _panel_get_json(self.panel_url, path)
            except (urllib.error.URLError, TimeoutError, OSError):
                return LogsOut(which=which, lines=0, text="Local-Brain is not running.")
            except json.JSONDecodeError:
                return LogsOut(which=which, lines=0, text="Local-Brain returned invalid JSON.")
            text = str(data.get("text", "")) if isinstance(data, dict) else str(data)
            cleaned = _trim_text(redact(text), tail=True)
            line_count = len(cleaned.splitlines()) if cleaned else 0
            return LogsOut(which=which, lines=line_count, text=cleaned)

        rel_log = DIRECT_LOG_FILES[which]
        abs_log = safe_path(self.root, rel_log)
        if not os.path.isfile(abs_log):
            return LogsOut(which=which, lines=0, text=f"Log file not found: {rel_log}")
        tail_lines = _tail_text_file(abs_log, lines)
        cleaned = _trim_text(redact("\n".join(tail_lines)), tail=True)
        return LogsOut(
            which=which,
            lines=len(cleaned.splitlines()) if cleaned else 0,
            text=cleaned,
        )

    def docs(
        self,
        action: DocsActionLiteral,
        path: Optional[str] = None,
        offset: int = 0,
        limit: int = MAX_RESPONSE_CHARS,
    ) -> DocsOut:
        root_real = os.path.realpath(self.root)

        if action == "list":
            prefix = ""
            if path is not None:
                if "\x00" in path or ".." in path.replace("\\", "/").split("/"):
                    raise ValueError("Invalid path prefix.")
                prefix = path.replace("\\", "/").lstrip("/")

            candidates: list[str] = []
            # Fixed top-level / nested allowlist files
            for rel_exact in (
                "Panel/GUIDE.md",
                "Panel/DEVLOG.md",
                "Panel/LOCAL-BRAIN-TODO.md",
                "HARDWARE-AND-CLUSTER.md",
                "AGENTS.md",
                "CLAUDE.md",
                "Library/Archive/INDEX.md",
                "Library/Archive/DOCS-INDEX.md",
            ):
                candidates.append(rel_exact)

            # Panel/PLAN-*.md
            panel_dir = os.path.join(self.root, "Panel")
            if os.path.isdir(panel_dir):
                for fname in os.listdir(panel_dir):
                    low = fname.lower()
                    if low.startswith("plan-") and low.endswith(".md"):
                        candidates.append(f"Panel/{fname}")

            # Recursive Staged/** and Handoff/**
            for top_dir, exts in (
                ("Staged", (".md", ".patch", ".diff")),
                ("Handoff", (".md",)),
            ):
                base_sub = os.path.join(self.root, top_dir)
                if not os.path.isdir(base_sub):
                    continue
                for dirpath, dirnames, filenames in os.walk(base_sub, followlinks=False):
                    dirnames[:] = [
                        d for d in dirnames
                        if d.lower() not in BLOCKED_DIRS
                        and not any(sub in d.lower() for sub in BLOCKED_NAME_SUBSTRINGS)
                    ]
                    for fname in filenames:
                        if fname.lower().endswith(exts):
                            full = os.path.join(dirpath, fname)
                            rel = os.path.relpath(full, self.root).replace("\\", "/")
                            candidates.append(rel)

            seen: set[str] = set()
            entries: list[DocEntry] = []
            for rel_cand in sorted(set(candidates)):
                try:
                    real_file = safe_path(self.root, rel_cand)
                except ValueError:
                    continue
                if not os.path.isfile(real_file):
                    continue
                real_rel = os.path.relpath(real_file, root_real).replace("\\", "/")
                if not _matches_doc_allowlist(real_rel):
                    continue
                key = real_rel.lower() if os.name == "nt" else real_rel
                if key in seen:
                    continue
                seen.add(key)

                if prefix:
                    cmp_rel = real_rel.lower() if os.name == "nt" else real_rel
                    cmp_pref = prefix.lower() if os.name == "nt" else prefix
                    if not cmp_rel.startswith(cmp_pref):
                        continue

                try:
                    size = os.path.getsize(real_file)
                    mts = os.path.getmtime(real_file)
                except OSError:
                    continue
                if size > MAX_DOC_BYTES:
                    continue
                try:
                    with open(real_file, "rb") as fh:
                        if b"\x00" in fh.read(8192):
                            continue   # binary, skip (cheap check, no full read)
                except OSError:
                    continue
                mtime = datetime.datetime.fromtimestamp(
                    mts, tz=datetime.timezone.utc
                ).astimezone().isoformat(timespec="seconds")
                # chars = file size in bytes (close enough for planning pages; no full read per file)
                entries.append(DocEntry(path=redact(real_rel), chars=size, modified=mtime))

            entries.sort(key=lambda e: e.modified, reverse=True)   # newest first
            total = len(entries)
            capped = entries[:200]
            out = DocsOut(files=capped, total=total)
            while len(out.model_dump_json()) > MAX_RESPONSE_CHARS and out.files:
                out.files.pop()
            return out

        if action == "read":
            if not path:
                raise ValueError("Action 'read' requires a 'path'.")
            if limit < 1 or limit > MAX_RESPONSE_CHARS:
                raise ValueError(f"limit must be between 1 and {MAX_RESPONSE_CHARS}.")
            if offset < 0:
                raise ValueError("offset must be >= 0.")

            real_file = safe_path(self.root, path)
            real_rel = os.path.relpath(real_file, root_real).replace("\\", "/")
            if not _matches_doc_allowlist(real_rel):
                raise ValueError("Path is not in the read-only docs allowlist.")
            text = redact(_read_text_file(real_file, max_bytes=MAX_DOC_BYTES))
            name = os.path.basename(real_rel)
            kind = _guess_kind(real_rel)
            chunk, next_off = _page_text(name, kind, text, offset, limit)
            return DocsOut(
                name=redact(name),
                kind=kind,
                chars=len(text),
                offset=offset,
                text=chunk,
                next_offset=next_off,
            )

        raise ValueError(f"Unknown docs action: {action}")


def _build_allowed_hosts(cfg: dict[str, Any]) -> tuple[list[str], list[str]]:
    port = cfg["port"]
    allowed_hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
    allowed_origins = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]

    public_host = _normalize_public_host(cfg.get("public_host", ""))
    if public_host:
        if public_host not in allowed_hosts:
            allowed_hosts.append(public_host)
        bare = public_host.split(":", 1)[0]
        if bare not in allowed_hosts:
            allowed_hosts.append(bare)
        wildcard = f"{bare}:*"
        if wildcard not in allowed_hosts:
            allowed_hosts.append(wildcard)
        allowed_origins.extend(
            [f"https://{bare}", f"https://{bare}:*", "https://gemini.google.com"]
        )
    return allowed_hosts, allowed_origins


def _host_matches(host_header: str, allowed_hosts: list[str]) -> bool:
    host = (host_header or "").strip().lower()
    if not host:
        return False
    for pattern in allowed_hosts:
        pat = pattern.lower()
        if pat.endswith(":*"):
            prefix = pat[:-2]
            if host.startswith(prefix + ":"):
                port_part = host[len(prefix) + 1 :]
                if port_part.isdigit():
                    return True
        elif host == pat:
            return True
    return False


def build_server(cfg: dict[str, Any]) -> FastMCP:
    """Create the stateless FastMCP server and register the 6 frozen tools."""
    if cfg.get("host", ALLOWED_HOST) != ALLOWED_HOST:
        raise ValueError("Bridge host must be 127.0.0.1 only.")
    _register_secret(cfg["secret"])

    allowed_hosts, allowed_origins = _build_allowed_hosts(cfg)
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )

    mcp = FastMCP(
        name="gemini-bridge",
        instructions=SERVER_INSTRUCTIONS,
        host=ALLOWED_HOST,
        port=cfg["port"],
        streamable_http_path=f"/{cfg['secret']}/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=security,
    )
    state = BridgeState(cfg)
    mcp._bridge_state = state  # type: ignore[attr-defined]

    async def _run_guarded(
        tool_name: str,
        args: dict[str, Any],
        fn: Any,
        *,
        is_reply: bool = False,
    ) -> Any:
        t0 = time.monotonic()
        if state.is_switched_off():
            msg = "Bridge is switched off."
            state.log_tool_call(tool_name, args, False, msg, time.monotonic() - t0)
            raise ToolError(msg)
        try:
            state.check_rate_limit(is_reply=is_reply)
            state.touch()
            res = await asyncio.wait_for(asyncio.to_thread(fn), timeout=TOOL_TIMEOUT_SECS)
            res_json = res.model_dump_json(by_alias=True) if isinstance(res, BaseModel) else str(res)
            state.log_tool_call(tool_name, args, True, res_json, time.monotonic() - t0)
            return res
        except asyncio.TimeoutError:
            msg = f"Tool {tool_name} timed out after {int(TOOL_TIMEOUT_SECS)} seconds."
            state.log_tool_call(tool_name, args, False, msg, time.monotonic() - t0)
            raise ToolError(msg) from None
        except ToolError as exc:
            msg = redact(str(exc))
            state.log_tool_call(tool_name, args, False, msg, time.monotonic() - t0)
            raise ToolError(msg) from None
        except ValueError as exc:
            msg = redact(str(exc))
            state.log_tool_call(tool_name, args, False, msg, time.monotonic() - t0)
            raise ToolError(msg) from None
        except Exception as exc:
            msg = redact(f"Unexpected error in {tool_name}: {type(exc).__name__}")
            state.log_tool_call(tool_name, args, False, msg, time.monotonic() - t0)
            raise ToolError(msg) from None

    @mcp.tool(name="lb_inbox_list")
    async def lb_inbox_list(
        status: StatusFilterLiteral = "pending",
        kind: Optional[KindLiteral] = None,
        limit: int = Field(default=20, ge=1, le=50),
    ) -> InboxListOut:
        """List review queue items, newest first. pending = not answered yet, answered = has your reply but the owner has not archived it, done = archived."""
        args = {"status": status, "kind": kind, "limit": limit}
        return await _run_guarded(
            "lb_inbox_list", args, lambda: state.inbox_list(status=status, kind=kind, limit=limit)
        )

    @mcp.tool(name="lb_inbox_read")
    async def lb_inbox_read(
        item_id: str,
        file: Optional[str] = None,
        offset: int = 0,
        limit: int = Field(default=MAX_RESPONSE_CHARS, ge=1, le=MAX_RESPONSE_CHARS),
    ) -> InboxReadOut:
        """Read a review item: without file you get the envelope (ask, context, files list, attachments) and earlier reply summaries. With file (a name from files) you get up to 20,000 chars; call again with offset=next_offset until next_offset is null. Attachments (videos, pictures) are not served; ask the owner to upload them to the chat."""
        args = {"item_id": item_id, "file": file, "offset": offset, "limit": limit}
        return await _run_guarded(
            "lb_inbox_read",
            args,
            lambda: state.inbox_read(item_id=item_id, file=file, offset=offset, limit=limit),
        )

    @mcp.tool(name="lb_reply_submit")
    async def lb_reply_submit(
        item_id: str,
        verdict: VerdictLiteral,
        summary: str,
        findings: list[Finding] = Field(default_factory=list),
        body_markdown: str = "",
        patch: str = "",
    ) -> ReplySubmitOut:
        """Save your answer to a pending item. verdict: GO/NO-GO for code reviews, OK/PROBLEM/UNSURE for checks, NEEDS-INFO if you need more, NONE otherwise. summary <= 2,000 chars; findings <= 50 (severity blocker/should/nit, text <= 1,000); body_markdown <= 20,000; patch = optional unified diff draft <= 20,000 (saved, never applied). Max 5 replies per item; each new one is a follow-up, nothing is overwritten."""
        args = {
            "item_id": item_id,
            "verdict": verdict,
            "summary": summary[:120],
            "findings_count": len(findings),
            "has_patch": bool(patch),
        }
        return await _run_guarded(
            "lb_reply_submit",
            args,
            lambda: state.reply_submit(
                item_id=item_id,
                verdict=verdict,
                summary=summary,
                findings=findings,
                body_markdown=body_markdown,
                patch=patch,
            ),
            is_reply=True,
        )

    @mcp.tool(name="lb_status")
    async def lb_status(
        section: StatusSectionLiteral,
        node: Optional[str] = None,
    ) -> StatusOut:
        """Read-only cluster, PC, board, queue, services, storage, glia, usage, or node status."""
        args = {"section": section, "node": node}
        return await _run_guarded(
            "lb_status", args, lambda: state.status(section=section, node=node)
        )

    @mcp.tool(name="lb_logs")
    async def lb_logs(
        which: LogWhichLiteral,
        lines: int = Field(default=100, ge=1, le=400),
    ) -> LogsOut:
        """Read the tail of an allowlisted Local-Brain log."""
        args = {"which": which, "lines": lines}
        return await _run_guarded("lb_logs", args, lambda: state.logs(which=which, lines=lines))

    @mcp.tool(name="lb_docs")
    async def lb_docs(
        action: DocsActionLiteral,
        path: Optional[str] = None,
        offset: int = 0,
        limit: int = Field(default=MAX_RESPONSE_CHARS, ge=1, le=MAX_RESPONSE_CHARS),
    ) -> DocsOut:
        """Read-only Local-Brain docs: action=list (newest first, optional path prefix like Staged/ or Panel/PLAN-) or action=read with path, paged like lb_inbox_read."""
        args = {"action": action, "path": path, "offset": offset, "limit": limit}
        return await _run_guarded(
            "lb_docs",
            args,
            lambda: state.docs(action=action, path=path, offset=offset, limit=limit),
        )

    return mcp


class _BodyTooLarge(Exception):
    pass


class _GateAndBodyLimitMiddleware:
    """Enforce exact secret paths (404 elsewhere) and a 256 KB request body cap."""

    def __init__(self, app: ASGIApp, allowed_paths: frozenset[str], max_bytes: int) -> None:
        self.app = app
        self.allowed_paths = allowed_paths
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path not in self.allowed_paths:
            resp = PlainTextResponse("Not Found", status_code=404)
            await resp(scope, receive, send)
            return

        for key, val in scope.get("headers") or ():
            if key.lower() == b"content-length":
                try:
                    length = int(val.decode("ascii"))
                except ValueError:
                    resp = PlainTextResponse("Invalid Content-Length.", status_code=400)
                    await resp(scope, receive, send)
                    return
                if length > self.max_bytes:
                    resp = PlainTextResponse("Request body too large.", status_code=413)
                    await resp(scope, receive, send)
                    return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                resp = PlainTextResponse("Request body too large.", status_code=413)
                await resp(scope, receive, send)


def build_app(cfg: dict[str, Any]) -> Starlette:
    """Build the Starlette ASGI app with /<secret>/mcp, /<secret>/health, and 404 elsewhere."""
    if cfg.get("host", ALLOWED_HOST) != ALLOWED_HOST:
        raise ValueError("Bridge host must be 127.0.0.1 only.")

    mcp = build_server(cfg)
    mcp_app = mcp.streamable_http_app()
    secret = cfg["secret"]
    mcp_path = f"/{secret}/mcp"
    health_path = f"/{secret}/health"
    allowed_hosts, _ = _build_allowed_hosts(cfg)

    async def health(request: Request) -> JSONResponse | PlainTextResponse:
        if not _host_matches(request.headers.get("host", ""), allowed_hosts):
            return PlainTextResponse("Invalid Host header", status_code=421)
        return JSONResponse({"ok": True})

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette):
        async with mcp.session_manager.run():
            yield

    app = Starlette(
        routes=[
            Route(health_path, health, methods=["GET"]),
            Mount("/", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(
        _GateAndBodyLimitMiddleware,
        allowed_paths=frozenset({mcp_path, health_path}),
        max_bytes=MAX_BODY_BYTES,
    )
    app.state.bridge = mcp._bridge_state  # type: ignore[attr-defined]
    app.state.mcp = mcp
    return app


def _check_port_free(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _run_self_check(cfg: dict[str, Any]) -> int:
    _ensure_queue_dirs(cfg["review_queue"])
    os.makedirs(os.path.join(cfg["root"], "Logs"), exist_ok=True)
    mcp = build_server(cfg)
    registered = tuple(mcp._tool_manager._tools.keys())  # type: ignore[attr-defined]
    missing = [name for name in TOOL_NAMES if name not in registered]
    extra = [name for name in registered if name not in TOOL_NAMES]
    if missing or extra:
        print(f"Tool mismatch. missing={missing} extra={extra}", file=sys.stderr)
        return 1

    print(f"gemini-bridge {VERSION} check OK")
    print(f"  root:  {cfg['root']}")
    print(f"  queue: {cfg['review_queue']} (pending, replies, done ready)")
    print(f"  bind:  {cfg['host']}:{cfg['port']}")
    print(f"  tools: {', '.join(TOOL_NAMES)}")
    if os.path.exists(os.path.join(cfg["review_queue"], "BRIDGE-OFF")):
        print("  note:  BRIDGE-OFF file is present (tools will refuse calls)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-Brain -> Gemini Web one-way MCP bridge")
    parser.add_argument("--check", action="store_true", help="Run offline self-test and exit")
    parser.add_argument("--port", type=int, default=None, help="Override listen port (127.0.0.1)")
    args = parser.parse_args(argv)

    root = os.environ.get("LOCALAI_ROOT") or DEFAULT_ROOT
    try:
        cfg = load_config(root)
    except ValueError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    if args.port is not None:
        if not (1 <= args.port <= 65535):
            print("Port must be between 1 and 65535.", file=sys.stderr)
            return 1
        cfg["port"] = args.port

    if args.check:
        try:
            return _run_self_check(cfg)
        except Exception as exc:
            print(f"Check failed: {redact(str(exc))}", file=sys.stderr)
            return 1

    _ensure_queue_dirs(cfg["review_queue"])
    os.makedirs(os.path.join(cfg["root"], "Logs"), exist_ok=True)

    if not _check_port_free(ALLOWED_HOST, cfg["port"]):
        print(
            f"Port {cfg['port']} on 127.0.0.1 is already in use. "
            "Stop the existing process or pass --port.",
            file=sys.stderr,
        )
        return 1

    app = build_app(cfg)
    state: BridgeState = app.state.bridge

    # Disable access_log so the secret path is never written to logs.
    uv_cfg = uvicorn.Config(
        app,
        host=ALLOWED_HOST,
        port=cfg["port"],
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(uv_cfg)

    idle_mins = cfg["idle_off_minutes"]
    stop_watcher = threading.Event()
    if idle_mins > 0:
        idle_secs = idle_mins * 60.0

        def _idle_watcher() -> None:
            while not stop_watcher.wait(15.0):
                if time.monotonic() - state.last_activity >= idle_secs:
                    print("Idle timeout reached; shutting down gemini-bridge.")
                    server.should_exit = True
                    return

        threading.Thread(target=_idle_watcher, name="idle-watcher", daemon=True).start()

    print(f"gemini-bridge {VERSION} ready")
    if cfg["public_host"]:
        print(f"https://{cfg['public_host']}/{cfg['secret']}/mcp")
    else:
        print(f"http://{ALLOWED_HOST}:{cfg['port']}/{cfg['secret']}/mcp")
    sys.stdout.flush()

    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop_watcher.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
