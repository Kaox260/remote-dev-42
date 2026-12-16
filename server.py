#!/usr/bin/env python3
"""Authenticated, restricted HTTP control API for a Fedora dev workstation.

Binds to localhost only; expose it to the Tailscale tailnet with `tailscale serve`.
No shell=True and no arbitrary shell command endpoint.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import hmac
import os
import shutil
import subprocess
import time
import urllib.parse

ROOT = Path(os.environ.get("REMOTE_WORKSPACE", Path(__file__).resolve().parent / "workspace")).resolve()
TOKEN_FILE = Path(os.environ.get("REMOTE_TOKEN_FILE", Path(__file__).resolve().parent / "token"))
HOST = os.environ.get("REMOTE_HOST", "127.0.0.1")
PORT = int(os.environ.get("REMOTE_PORT", "8765"))
MAX_BODY = 2 * 1024 * 1024
MAX_OUTPUT = 30_000
ALLOWED_COMMANDS = {"git", "python3", "python", "godot", "godot4", "blender", "pytest", "ruff"}


def load_token():
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SystemExit(f"Cannot read API token file {TOKEN_FILE}: {exc}")

TOKEN = load_token()
ROOT.mkdir(parents=True, exist_ok=True)


def safe_path(relative):
    if not isinstance(relative, str) or not relative or relative.startswith("/"):
        raise ValueError("path must be a non-empty relative path")
    candidate = (ROOT / relative).resolve()
    if candidate != ROOT and ROOT not in candidate.parents:
        raise ValueError("path escapes workspace")
    return candidate


class Handler(BaseHTTPRequestHandler):
    server_version = "RemoteDev42/1.0"

    def _json(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self):
        supplied = self.headers.get("Authorization", "")
        return supplied.startswith("Bearer ") and hmac.compare_digest(supplied[7:], TOKEN)

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > MAX_BODY:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8")) if raw else {}

    def do_GET(self):
        if not self._authorized():
            return self._json(401, {"error": "unauthorized"})
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            return self._json(200, {"status": "online", "machine": os.uname().nodename,
                                    "workspace": str(ROOT)})
        if parsed.path == "/files/read":
            try:
                rel = urllib.parse.parse_qs(parsed.query).get("path", [""])[0]
                path = safe_path(rel)
                if not path.is_file():
                    return self._json(404, {"error": "file not found"})
                if path.stat().st_size > MAX_BODY:
                    return self._json(413, {"error": "file too large; max 2 MiB"})
                return self._json(200, {"path": rel, "content": path.read_text(encoding="utf-8")})
            except (ValueError, OSError, UnicodeError) as exc:
                return self._json(400, {"error": str(exc)})
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._authorized():
            return self._json(401, {"error": "unauthorized"})
        try:
            data = self._body()
        except Exception as exc:
            return self._json(400, {"error": f"invalid request: {exc}"})
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/files/write":
            try:
                rel, content = data.get("path"), data.get("content")
                if not isinstance(content, str):
                    raise ValueError("content must be a string")
                if len(content.encode("utf-8")) > MAX_BODY:
                    return self._json(413, {"error": "file too large; max 2 MiB"})
                path = safe_path(rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                return self._json(200, {"ok": True, "path": rel})
            except (ValueError, OSError) as exc:
                return self._json(400, {"error": str(exc)})
        if parsed.path == "/run":
            command, args = data.get("command"), data.get("args", [])
            cwd = data.get("cwd", ".")
            timeout = data.get("timeout", 60)
            if command not in ALLOWED_COMMANDS:
                return self._json(403, {"error": "command not allowlisted", "allowed": sorted(ALLOWED_COMMANDS)})
            if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
                return self._json(400, {"error": "args must be an array of strings"})
            if not isinstance(timeout, int) or timeout < 1 or timeout > 120:
                return self._json(400, {"error": "timeout must be between 1 and 120 seconds"})
            try:
                workdir = safe_path(cwd)
                workdir.mkdir(parents=True, exist_ok=True)
                executable = shutil.which(command)
                if not executable:
                    return self._json(404, {"error": f"{command} not found in PATH"})
                started = time.time()
                result = subprocess.run([executable, *args], cwd=workdir, text=True,
                                        capture_output=True, timeout=timeout, check=False,
                                        env={**os.environ, "HOME": os.environ.get("HOME", "")})
                return self._json(200, {
                    "returncode": result.returncode,
                    "stdout": result.stdout[-MAX_OUTPUT:],
                    "stderr": result.stderr[-MAX_OUTPUT:],
                    "duration_seconds": round(time.time() - started, 3),
                    "cwd": str(workdir),
                })
            except subprocess.TimeoutExpired as exc:
                return self._json(408, {"error": "command timed out", "stdout": (exc.stdout or "")[-MAX_OUTPUT:],
                                         "stderr": (exc.stderr or "")[-MAX_OUTPUT:]})
            except (ValueError, OSError) as exc:
                return self._json(400, {"error": str(exc)})
        return self._json(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}", flush=True)


if __name__ == "__main__":
    print(f"RemoteDev42 API listening on http://{HOST}:{PORT}", flush=True)
    print(f"Workspace: {ROOT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
