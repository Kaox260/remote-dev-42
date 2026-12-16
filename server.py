#!/usr/bin/env python3
"""RemoteDev42 API: authenticated workspace, command audit and background jobs."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime
import hmac
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.parse
import uuid

BASE = Path(__file__).resolve().parent
WORKSPACE = Path(os.environ.get("REMOTE_WORKSPACE", BASE / "workspace")).resolve()
TOKEN_FILE = Path(os.environ.get("REMOTE_TOKEN_FILE", BASE / "token"))
LOG_DIR = Path(os.environ.get("REMOTE_LOG_DIR", BASE / "logs")).resolve()
JOBS_DIR = LOG_DIR / "jobs"
AUDIT_FILE = LOG_DIR / "commands.jsonl"

HOST = os.environ.get("REMOTE_HOST", "127.0.0.1")
PORT = int(os.environ.get("REMOTE_PORT", "8765"))
MAX_BODY = 2 * 1024 * 1024
MAX_OUTPUT = 30_000
MAX_ACTIVE_JOBS = 20
ALLOWED_COMMANDS = {
    "git", "python3", "python", "godot", "godot4", "blender", "pytest", "ruff"
}

WORKSPACE.mkdir(parents=True, exist_ok=True)
JOBS_DIR.mkdir(parents=True, exist_ok=True)
if not TOKEN_FILE.is_file():
    raise SystemExit(f"Token file not found: {TOKEN_FILE}")
TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip()
if not TOKEN:
    raise SystemExit("Token file is empty")

LOCK = threading.RLock()
RUNNING_PROCESSES = {}


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def audit(event_type, **fields):
    """Append a JSONL event. Never log the Authorization header or bearer token."""
    record = {"timestamp": timestamp(), "type": event_type, **fields}
    with LOCK:
        with AUDIT_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def safe_workspace_path(relative_path):
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        raise ValueError("path must be a non-empty relative path")
    candidate = (WORKSPACE / relative_path).resolve()
    if candidate != WORKSPACE and WORKSPACE not in candidate.parents:
        raise ValueError("path escapes workspace")
    return candidate


def job_json_path(job_id):
    try:
        normalized = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("invalid job id")
    return JOBS_DIR / f"{normalized}.json"


def load_job(job_id):
    path = job_json_path(job_id)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_job(job):
    path = job_json_path(job["id"])
    temporary = path.with_suffix(".tmp")
    with LOCK:
        temporary.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)


def list_jobs():
    result = []
    for path in JOBS_DIR.glob("*.json"):
        try:
            result.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(result, key=lambda item: item.get("created_at", ""), reverse=True)


def public_job(job):
    return {key: value for key, value in job.items() if key != "internal"}


def redact_args(args):
    result = []
    hide_next = False
    secret_flags = {"--token", "--password", "--secret", "--api-key", "--apikey"}
    for arg in args:
        if hide_next:
            result.append("[REDACTED]")
            hide_next = False
        elif arg.lower() in secret_flags:
            result.append(arg)
            hide_next = True
        elif any(arg.lower().startswith(flag + "=") for flag in secret_flags):
            result.append(arg.split("=", 1)[0] + "=[REDACTED]")
        else:
            result.append(arg)
    return result


def validate_command(command, args, cwd):
    if not isinstance(command, str) or command not in ALLOWED_COMMANDS:
        raise PermissionError("command is not in the allowlist")
    if not isinstance(args, list) or len(args) > 200 or not all(isinstance(arg, str) for arg in args):
        raise ValueError("args must be an array of at most 200 strings")
    workdir = safe_workspace_path(cwd)
    workdir.mkdir(parents=True, exist_ok=True)
    executable = shutil.which(command)
    if not executable:
        raise FileNotFoundError(f"{command} is not installed or not in PATH")
    return executable, workdir


def run_background_job(job_id, executable, args, workdir):
    job = load_job(job_id)
    log_path = JOBS_DIR / f"{job_id}.log"
    job["status"] = "running"
    job["started_at"] = timestamp()
    save_job(job)

    try:
        with log_path.open("ab") as output:
            process = subprocess.Popen(
                [executable, *args],
                cwd=str(workdir),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
            with LOCK:
                RUNNING_PROCESSES[job_id] = process
            job["pid"] = process.pid
            save_job(job)
            return_code = process.wait()

        job = load_job(job_id) or job
        job.update(
            status="completed" if return_code == 0 else "failed",
            returncode=return_code,
            finished_at=timestamp(),
        )
        audit("job_finished", job_id=job_id, command=job["command"],
              status=job["status"], returncode=return_code)
    except Exception as exc:
        job = load_job(job_id) or job
        job.update(status="failed", error=str(exc), finished_at=timestamp())
        audit("job_failed", job_id=job_id, error=str(exc))
    finally:
        with LOCK:
            RUNNING_PROCESSES.pop(job_id, None)
        save_job(job)


class Handler(BaseHTTPRequestHandler):
    server_version = "RemoteDev42/2.0"

    def log_message(self, fmt, *args):
        # Do not log request headers, especially Authorization.
        print(f"[{self.log_date_time_string()}] {fmt % args}", flush=True)

    def send_json(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        value = self.headers.get("Authorization", "")
        return value.startswith("Bearer ") and hmac.compare_digest(value[7:], TOKEN)

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length < 0 or length > MAX_BODY:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8")) if raw else {}
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def do_GET(self):
        if not self.authorized():
            return self.send_json(401, {"error": "unauthorized"})

        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/health":
            active = sum(job.get("status") in {"queued", "running"} for job in list_jobs())
            return self.send_json(200, {
                "status": "online",
                "machine": os.uname().nodename,
                "workspace": str(WORKSPACE),
                "jobs_active": active,
            })

        if parsed.path == "/files/read":
            try:
                relative = urllib.parse.parse_qs(parsed.query).get("path", [""])[0]
                path = safe_workspace_path(relative)
                if not path.is_file():
                    return self.send_json(404, {"error": "file not found"})
                if path.stat().st_size > MAX_BODY:
                    return self.send_json(413, {"error": "file too large"})
                return self.send_json(200, {
                    "path": relative,
                    "content": path.read_text(encoding="utf-8"),
                })
            except (ValueError, OSError, UnicodeError) as exc:
                return self.send_json(400, {"error": str(exc)})

        if parsed.path == "/jobs":
            return self.send_json(200, {"jobs": [public_job(job) for job in list_jobs()[:100]]})

        if parsed.path.startswith("/jobs/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) not in (2, 3):
                return self.send_json(404, {"error": "not found"})
            try:
                job = load_job(parts[1])
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            if not job:
                return self.send_json(404, {"error": "job not found"})
            if len(parts) == 2:
                return self.send_json(200, public_job(job))
            if parts[2] == "logs":
                log_path = JOBS_DIR / f"{job['id']}.log"
                content = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
                return self.send_json(200, {"job_id": job["id"], "logs": content[-MAX_OUTPUT * 10:]})

        return self.send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self.authorized():
            return self.send_json(401, {"error": "unauthorized"})
        try:
            data = self.read_body()
        except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
            return self.send_json(400, {"error": f"invalid request: {exc}"})

        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/files/write":
            try:
                relative, content = data.get("path"), data.get("content")
                if not isinstance(content, str):
                    raise ValueError("content must be a string")
                if len(content.encode("utf-8")) > MAX_BODY:
                    return self.send_json(413, {"error": "file too large"})
                path = safe_workspace_path(relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                audit("file_write", path=relative, bytes=len(content.encode("utf-8")))
                return self.send_json(200, {"ok": True, "path": relative})
            except (ValueError, OSError) as exc:
                return self.send_json(400, {"error": str(exc)})

        if parsed.path == "/run":
            command, args, cwd = data.get("command"), data.get("args", []), data.get("cwd", ".")
            timeout = data.get("timeout", 60)
            try:
                if not isinstance(timeout, int) or not 1 <= timeout <= 120:
                    raise ValueError("timeout must be between 1 and 120 seconds")
                executable, workdir = validate_command(command, args, cwd)
                started = time.monotonic()
                result = subprocess.run(
                    [executable, *args], cwd=str(workdir), text=True,
                    capture_output=True, timeout=timeout, check=False,
                )
                duration = round(time.monotonic() - started, 3)
                audit("command", command=command, args=redact_args(args), cwd=str(workdir),
                      returncode=result.returncode, duration_seconds=duration,
                      stdout=result.stdout[-MAX_OUTPUT:], stderr=result.stderr[-MAX_OUTPUT:])
                return self.send_json(200, {
                    "returncode": result.returncode,
                    "stdout": result.stdout[-MAX_OUTPUT:],
                    "stderr": result.stderr[-MAX_OUTPUT:],
                    "duration_seconds": duration,
                    "cwd": str(workdir),
                })
            except PermissionError as exc:
                return self.send_json(403, {"error": str(exc), "allowed": sorted(ALLOWED_COMMANDS)})
            except FileNotFoundError as exc:
                return self.send_json(404, {"error": str(exc)})
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            except subprocess.TimeoutExpired:
                audit("command_timeout", command=command, args=redact_args(args), cwd=cwd)
                return self.send_json(408, {"error": "command timed out"})
            except OSError as exc:
                return self.send_json(500, {"error": str(exc)})

        if parsed.path == "/jobs":
            command, args, cwd = data.get("command"), data.get("args", []), data.get("cwd", ".")
            try:
                executable, workdir = validate_command(command, args, cwd)
                active = sum(job.get("status") in {"queued", "running"} for job in list_jobs())
                if active >= MAX_ACTIVE_JOBS:
                    return self.send_json(429, {"error": "maximum active jobs reached"})
                job_id = str(uuid.uuid4())
                job = {
                    "id": job_id, "status": "queued", "command": command,
                    "args": redact_args(args), "cwd": str(workdir),
                    "created_at": timestamp(), "started_at": None, "finished_at": None,
                    "pid": None, "returncode": None, "error": None,
                }
                save_job(job)
                audit("job_submitted", job_id=job_id, command=command,
                      args=redact_args(args), cwd=str(workdir))
                thread = threading.Thread(
                    target=run_background_job,
                    args=(job_id, executable, args, workdir),
                    daemon=True,
                    name=f"remote42-{job_id[:8]}",
                )
                thread.start()
                return self.send_json(202, {"ok": True, "job": public_job(job)})
            except PermissionError as exc:
                return self.send_json(403, {"error": str(exc), "allowed": sorted(ALLOWED_COMMANDS)})
            except FileNotFoundError as exc:
                return self.send_json(404, {"error": str(exc)})
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            except OSError as exc:
                return self.send_json(500, {"error": str(exc)})

        if parsed.path.startswith("/jobs/") and parsed.path.endswith("/stop"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 3:
                return self.send_json(404, {"error": "not found"})
            try:
                job = load_job(parts[1])
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            if not job:
                return self.send_json(404, {"error": "job not found"})
            with LOCK:
                process = RUNNING_PROCESSES.get(parts[1])
            if not process or process.poll() is not None:
                return self.send_json(409, {"error": "job is not running"})
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            audit("job_stop_requested", job_id=parts[1])
            return self.send_json(202, {"ok": True, "job_id": parts[1], "status": "stop_requested"})

        return self.send_json(404, {"error": "not found"})


if __name__ == "__main__":
    print(f"RemoteDev42 API listening on http://{HOST}:{PORT}", flush=True)
    print(f"Workspace: {WORKSPACE}", flush=True)
    print(f"Audit log: {AUDIT_FILE}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
