"""Offline unit tests for Tools/gemini_bridge/bridge.py (no network)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

BRIDGE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "gemini_bridge")
)
if BRIDGE_DIR not in sys.path:
    sys.path.insert(0, BRIDGE_DIR)

import bridge  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _mcp_headers(host: str) -> dict[str, str]:
    return {
        "Host": host,
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }


def _mcp_call(client: TestClient, path: str, host: str, method: str, params: dict | None = None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post(path, headers=_mcp_headers(host), json=body)


class GeminiBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._env_backup = {
            k: os.environ.get(k)
            for k in ("LOCALAI_ROOT", "LB_PANEL", "LB_REVIEW_QUEUE", "GB_PORT")
        }
        os.environ["LOCALAI_ROOT"] = self.root
        os.environ.pop("LB_PANEL", None)
        os.environ.pop("LB_REVIEW_QUEUE", None)
        os.environ.pop("GB_PORT", None)

        self.cfg = bridge.load_config(self.root)
        self.cfg["public_host"] = "hub.example.ts.net"
        _write(
            self.cfg["config_path"],
            json.dumps(
                {
                    "port": self.cfg["port"],
                    "secret": self.cfg["secret"],
                    "public_host": self.cfg["public_host"],
                    "idle_off_minutes": 120,
                }
            ),
        )
        bridge._ensure_queue_dirs(self.cfg["review_queue"])
        self.state = bridge.BridgeState(self.cfg)

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def _add_item(
        self,
        item_id: str = "20261208-1942-video-kz52-a1b2",
        *,
        bucket: str = "pending",
        kind: str = "video_check",
        extra_files: dict[str, str] | None = None,
        extra_fields: dict | None = None,
    ) -> None:
        files_meta = []
        if extra_files:
            for fname, content in extra_files.items():
                rel = f"{bucket}/{item_id}/{fname}"
                _write(os.path.join(self.cfg["review_queue"], bucket, item_id, fname), content)
                files_meta.append(
                    {"name": fname, "path": rel, "kind": "text", "chars": len(content)}
                )
        env = {
            "schema": "lb.review.v1",
            "id": item_id,
            "kind": kind,
            "title": f"Review {item_id}",
            "from": "video-eye",
            "created": "2026-12-08T19:42:00-05:00",
            "priority": "normal",
            "ask": "Check this item.",
            "context": "Sample context.",
            "files": files_meta,
            "attachments": [
                {
                    "name": "clip.mp4",
                    "local_path": os.path.join(self.root, "clip.mp4"),
                    "bytes": 1234,
                    "note": "binary, not served",
                }
            ],
        }
        if extra_fields:
            env.update(extra_fields)
        _write(
            os.path.join(self.cfg["review_queue"], bucket, f"{item_id}.json"),
            json.dumps(env),
        )

    # 1. ID regex
    def test_id_regex(self) -> None:
        valid = [
            "abcdef",
            "20261208-1942-video-kz52-a1b2",
            "a1.b2_c3-d4",
            "a" * 81,
        ]
        invalid = [
            "",
            "short",
            "-starts-dash",
            ".starts-dot",
            "HasUpper-1234",
            "has space-123",
            "../escape-123",
            "sub/dir-12345",
            "a" * 82,
            "bad\x00id-1234",
        ]
        for v in valid:
            self.assertEqual(bridge._validate_item_id(v), v)
        for bad in invalid:
            with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                bridge._validate_item_id(bad)
            with self.assertRaises(ValueError):
                self.state.inbox_read(bad)
            with self.assertRaises(ValueError):
                self.state.reply_submit(bad, "OK", "summary")

    # 2. Path traversal (.., absolute, UNC, drive, NUL, symlink/junction, case)
    def test_safe_path_traversal_and_escapes(self) -> None:
        bad_inputs = [
            "../outside.txt",
            "Staged/../../outside.txt",
            "/etc/passwd",
            "\\Windows\\System32\\cmd.exe",
            "C:\\LocalAI\\AGENTS.md",
            "C:AGENTS.md",
            "\\\\server\\share\\file.md",
            "//server/share/file.md",
            "AGENTS.md\x00.txt",
            "",
            "   ",
            ".",
        ]
        for bad in bad_inputs:
            with self.assertRaises(ValueError, msg=f"safe_path allowed {bad!r}"):
                bridge.safe_path(self.root, bad)
            with self.assertRaises(ValueError, msg=f"lb_docs allowed {bad!r}"):
                self.state.docs("read", path=bad)

        self._add_item(extra_files={"notes.txt": "hello"})
        for bad in bad_inputs:
            with self.assertRaises(ValueError, msg=f"lb_inbox_read allowed {bad!r}"):
                self.state.inbox_read("20261208-1942-video-kz52-a1b2", file=bad)

        # Symlink / junction escape (simulated via realpath + real symlink when OS allows)
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside_file = os.path.join(outside_dir.name, "escape.md")
        _write(outside_file, "outside secret data")

        link_path = os.path.join(self.root, "Staged", "link.md")
        os.makedirs(os.path.dirname(link_path), exist_ok=True)
        try:
            os.symlink(outside_file, link_path)
            with self.assertRaises(ValueError):
                bridge.safe_path(self.root, "Staged/link.md")
            with self.assertRaises(ValueError):
                self.state.docs("read", path="Staged/link.md")
        except OSError:
            # Fallback when Windows lacks symlink privilege: verify realpath escape check directly.
            real_root = os.path.realpath(self.root)
            orig_realpath = os.path.realpath

            def fake_realpath(p: str) -> str:
                if os.path.basename(p) == "junction.md":
                    return outside_file
                if p == self.root:
                    return real_root
                return orig_realpath(p)

            with mock.patch("os.path.realpath", side_effect=fake_realpath):
                with self.assertRaises(ValueError):
                    bridge.safe_path(self.root, "Staged/junction.md")

    # 3. Block list beats allowlist (including case tricks and binaries)
    def test_blocklist_beats_allowlist(self) -> None:
        _write(os.path.join(self.root, "AGENTS.md"), "Allowed doc")
        _write(os.path.join(self.root, "Staged", "branch", "ok.md"), "Allowed staged")
        _write(os.path.join(self.root, "Staged", "branch", "my-SECRET.md"), "blocked")
        _write(os.path.join(self.root, "Staged", "branch", "api_token.md"), "blocked")
        _write(os.path.join(self.root, "Staged", "branch", "creds-password.diff"), "blocked")
        _write(os.path.join(self.root, "Staged", "branch", "credential_dump.patch"), "blocked")
        _write(os.path.join(self.root, "Panel", "PLAN-secret-stuff.md"), "blocked")
        _write(os.path.join(self.root, "Panel", "panel-config.json"), '{"x":1}')
        _write(os.path.join(self.root, "Panel", "remote.json"), '{"x":1}')
        _write(os.path.join(self.root, "Logs", "remote.log"), "secret")
        _write(os.path.join(self.root, "Staged", ".env"), "A=1")
        _write(os.path.join(self.root, "Staged", ".git", "notes.md"), "git")
        _write(os.path.join(self.root, "Staged", ".claude", "notes.md"), "claude")
        _write(os.path.join(self.root, "Staged", "mcp.json"), "{}")
        _write(os.path.join(self.root, "Staged", "priv.pem"), "key")
        _write(os.path.join(self.root, "Brainstem", "approvals.md"), "no")
        _write_bytes(os.path.join(self.root, "Staged", "binary.md"), b"abc\x00def")

        listed = self.state.docs("list")
        listed_paths = {e.path for e in (listed.files or [])}
        self.assertIn("AGENTS.md", listed_paths)
        self.assertIn("Staged/branch/ok.md", listed_paths)
        self.assertEqual(len(listed_paths), 2)

        blocked_reads = [
            "Keys/gemini-bridge.json",
            "KEYS/gemini-bridge.json",
            "Panel/panel-config.json",
            "PANEL/PANEL-CONFIG.JSON",
            "Panel/remote.json",
            "Logs/remote.log",
            "Staged/branch/my-SECRET.md",
            "Staged/branch/api_token.md",
            "Staged/branch/creds-password.diff",
            "Staged/branch/credential_dump.patch",
            "Panel/PLAN-secret-stuff.md",
            "Staged/.env",
            "Staged/.git/notes.md",
            "Staged/.claude/notes.md",
            "Staged/mcp.json",
            "Staged/priv.pem",
            "Brainstem/approvals.md",
            "Staged/binary.md",
        ]
        for p in blocked_reads:
            with self.assertRaises(ValueError, msg=f"Blocklist failed for {p}"):
                self.state.docs("read", path=p)

        # Binary attachments on review items cannot be read.
        self._add_item()
        with self.assertRaises(ValueError):
            self.state.inbox_read("20261208-1942-video-kz52-a1b2", file="clip.mp4")

    # 4. Paging and 20k cap
    def test_paging_and_20k_cap(self) -> None:
        big_text = "".join(f"line-{i:05d} " + ("x" * 40) + "\n" for i in range(1100))
        self.assertGreater(len(big_text), 50_000)

        self._add_item(extra_files={"big.patch": big_text})
        reassembled = []
        offset = 0
        pages = 0
        while True:
            res = self.state.inbox_read(
                "20261208-1942-video-kz52-a1b2", file="big.patch", offset=offset, limit=20_000
            )
            self.assertLessEqual(len(res.model_dump_json()), 20_000)
            reassembled.append(res.text or "")
            pages += 1
            if res.next_offset is None:
                break
            self.assertGreater(res.next_offset, offset)
            offset = res.next_offset
        self.assertGreaterEqual(pages, 3)
        self.assertEqual("".join(reassembled), big_text)

        # Same check on lb_docs
        _write(os.path.join(self.root, "Staged", "big.diff"), big_text)
        doc_parts = []
        offset = 0
        while True:
            res = self.state.docs("read", path="Staged/big.diff", offset=offset, limit=20_000)
            self.assertLessEqual(len(res.model_dump_json()), 20_000)
            doc_parts.append(res.text or "")
            if res.next_offset is None:
                break
            offset = res.next_offset
        self.assertEqual("".join(doc_parts), big_text)

    # 5. Reply rev numbering, 5-reply cap, never overwrite, atomic write
    def test_replies_rev_cap_atomic_and_no_overwrite(self) -> None:
        item_id = "20261208-1942-code-kz52-beef"
        self._add_item(item_id, kind="code_review", extra_fields={"custom_tag": "keep-me"})

        # Verify unknown envelope fields pass through untouched.
        env_out = self.state.inbox_read(item_id)
        self.assertEqual(env_out.item["custom_tag"], "keep-me")

        for expected_rev in range(1, 6):
            patch_text = f"--- a/f.py\n+++ b/f.py\n# rev {expected_rev}\n" if expected_rev == 1 else ""
            res = self.state.reply_submit(
                item_id=item_id,
                verdict="PROBLEM",
                summary=f"Reply {expected_rev}",
                findings=[bridge.Finding(severity="should", file="f.py", line=10, text="Fix it")],
                body_markdown=f"Details {expected_rev}",
                patch=patch_text,
            )
            self.assertTrue(res.ok)
            self.assertEqual(res.rev, expected_rev)
            self.assertEqual(res.saved, f"replies/{item_id}/r{expected_rev}.json")

        # 6th reply refused.
        with self.assertRaises(ValueError):
            self.state.reply_submit(item_id=item_id, verdict="OK", summary="Too many")

        reply_dir = os.path.join(self.cfg["review_queue"], "replies", item_id)
        files = sorted(os.listdir(reply_dir))
        self.assertFalse(any(f.endswith(".tmp") for f in files))
        self.assertIn("r1.patch", files)
        self.assertIn("r5.json", files)

        # r1.json still holds original content (never overwritten).
        with open(os.path.join(reply_dir, "r1.json"), "r", encoding="utf-8") as fh:
            r1 = json.load(fh)
        self.assertEqual(r1["schema"], "lb.review.reply.v1")
        self.assertEqual(r1["rev"], 1)
        self.assertEqual(r1["summary"], "Reply 1")
        self.assertEqual(r1["patch_file"], "r1.patch")

        # Pending vs answered listing
        self.assertEqual(len(self.state.inbox_list(status="pending").items), 0)
        ans = self.state.inbox_list(status="answered")
        self.assertEqual(len(ans.items), 1)
        self.assertEqual(ans.items[0].replies, 5)

    # 6. Redaction patterns and secret masking
    def test_redaction(self) -> None:
        sec = self.cfg["secret"]
        sample = (
            f"bridge={sec} "
            "google=AIzaSyA12345678901234567890123456789012 "
            "openai=sk-abcdefghijklmnopqrstuvwxyz1234 "
            "gh=ghp_1234567890abcdefghijklmnopqrstuvwxyz "
            "ghp2=github_pat_1234567890abcdefghijklmno "
            "slack=xoxb-123456789012-abcdef "
            "auth=Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig "
            "api_key=superSecretVal123 "
            "Password: myPassValue "
            "token=tok_value_999"
        )
        cleaned = bridge.redact(sample)
        for leak in (
            sec,
            "AIzaSyA",
            "sk-abcdef",
            "ghp_1234",
            "github_pat_1234",
            "xoxb-1234",
            "eyJhbGci",
            "superSecretVal123",
            "myPassValue",
            "tok_value_999",
        ):
            self.assertNotIn(leak, cleaned)
        self.assertIn("[redacted]", cleaned)

        # Verify tool output is redacted too.
        _write(os.path.join(self.root, "AGENTS.md"), f"Leaked {sec} and sk-abcdefghijklmnopqrstuvwx")
        doc = self.state.docs("read", path="AGENTS.md")
        self.assertNotIn(sec, doc.text or "")
        self.assertNotIn("sk-abcdef", doc.text or "")

    # 7. Panel down message
    def test_panel_down_friendly_message(self) -> None:
        with mock.patch.object(
            bridge, "_panel_get_json", side_effect=urllib.error.URLError("connection refused")
        ):
            st = self.state.status("cluster")
            self.assertEqual(st.text, "Local-Brain is not running.")
            lg = self.state.logs("panel", lines=20)
            self.assertEqual(lg.text, "Local-Brain is not running.")
            self.assertEqual(lg.lines, 0)

    # 8. In-process HTTP tests: 404 wrong secret, Host allowlist, BRIDGE-OFF, tool logging, 413 cap
    def test_http_security_bridge_off_and_mcp_roundtrip(self) -> None:
        self._add_item()
        _write(os.path.join(self.root, "Logs", "video-eye-server.txt"), "line1\nline2\n")
        app = bridge.build_app(self.cfg)
        mcp_path = f"/{self.cfg['secret']}/mcp"
        health_path = f"/{self.cfg['secret']}/health"
        local_host = f"127.0.0.1:{self.cfg['port']}"
        public_host = self.cfg["public_host"]

        with TestClient(app) as client:
            # 404 on wrong paths with no hints
            for bad_path in ("/", "/mcp", "/wrong-secret/mcp", "/wrong-secret/health", "/sse"):
                r = client.get(bad_path, headers={"Host": local_host})
                self.assertEqual(r.status_code, 404)
                self.assertNotIn("lb_inbox_list", r.text)
                self.assertNotIn(self.cfg["secret"], r.text)

            # Health OK on allowed host, 421 on bad host
            r_ok = client.get(health_path, headers={"Host": local_host})
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json(), {"ok": True})

            r_bad_host = client.get(health_path, headers={"Host": "evil.example.com"})
            self.assertEqual(r_bad_host.status_code, 421)

            # Host header allowlist on MCP endpoint
            r_mcp_bad = _mcp_call(
                client,
                mcp_path,
                "evil.example.com",
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            )
            self.assertEqual(r_mcp_bad.status_code, 421)

            # Allowed public_host succeeds
            r_init = _mcp_call(
                client,
                mcp_path,
                public_host,
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            )
            self.assertEqual(r_init.status_code, 200)
            self.assertEqual(r_init.json()["result"]["serverInfo"]["name"], "gemini-bridge")

            # tools/list returns exact 6 frozen tool names
            r_list = _mcp_call(client, mcp_path, local_host, "tools/list")
            self.assertEqual(r_list.status_code, 200)
            names = tuple(t["name"] for t in r_list.json()["result"]["tools"])
            self.assertEqual(set(names), set(bridge.TOOL_NAMES))
            self.assertEqual(len(names), 6)

            # Call lb_inbox_list and verify "from" alias + Logs/tool-calls.jsonl entry
            r_call = _mcp_call(
                client,
                mcp_path,
                local_host,
                "tools/call",
                {"name": "lb_inbox_list", "arguments": {"status": "pending"}},
            )
            self.assertEqual(r_call.status_code, 200)
            payload = r_call.json()["result"]
            self.assertFalse(payload.get("isError", False))
            structured = payload["structuredContent"]
            self.assertEqual(structured["total"], 1)
            self.assertEqual(structured["items"][0]["from"], "video-eye")

            # Body limit (> 256 KB) -> 413
            oversized = b"x" * (bridge.MAX_BODY_BYTES + 100)
            r_big = client.post(mcp_path, headers=_mcp_headers(local_host), content=oversized)
            self.assertEqual(r_big.status_code, 413)

            # BRIDGE-OFF stops all 6 tools
            off_flag = os.path.join(self.cfg["review_queue"], "BRIDGE-OFF")
            _write(off_flag, "off")
            tool_args = {
                "lb_inbox_list": {},
                "lb_inbox_read": {"item_id": "20261208-1942-video-kz52-a1b2"},
                "lb_reply_submit": {
                    "item_id": "20261208-1942-video-kz52-a1b2",
                    "verdict": "OK",
                    "summary": "hi",
                },
                "lb_status": {"section": "cluster"},
                "lb_logs": {"which": "video_eye"},
                "lb_docs": {"action": "list"},
            }
            for tname, targs in tool_args.items():
                r_off = _mcp_call(
                    client, mcp_path, local_host, "tools/call", {"name": tname, "arguments": targs}
                )
                self.assertEqual(r_off.status_code, 200)
                res = r_off.json()["result"]
                self.assertTrue(res.get("isError", False))
                self.assertIn("Bridge is switched off.", res["content"][0]["text"])
            os.unlink(off_flag)

        # Verify Logs/tool-calls.jsonl shape
        log_file = os.path.join(self.root, "Logs", "tool-calls.jsonl")
        self.assertTrue(os.path.isfile(log_file))
        with open(log_file, "r", encoding="utf-8") as fh:
            entries = [json.loads(line) for line in fh if line.strip()]
        self.assertGreaterEqual(len(entries), 7)
        self.assertEqual(entries[0]["server"], "gemini-bridge")
        self.assertEqual(entries[0]["tool"], "lb_inbox_list")
        self.assertTrue(entries[0]["ok"])
        self.assertLessEqual(len(entries[0]["args"]), 300)

    # 9. CLI --check
    def test_cli_check(self) -> None:
        code = bridge.main(["--check"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
