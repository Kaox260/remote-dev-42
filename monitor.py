#!/usr/bin/env python3
"""Read-only live terminal dashboard for RemoteDev42."""
from pathlib import Path
import json
import os
import time

BASE = Path(__file__).resolve().parent
LOG_DIR = Path(os.environ.get("REMOTE_LOG_DIR", BASE / "logs"))
JOBS_DIR = LOG_DIR / "jobs"
AUDIT_FILE = LOG_DIR / "commands.jsonl"


def load_jobs():
    jobs = []
    for path in JOBS_DIR.glob("*.json"):
        try:
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    return sorted(jobs, key=lambda item: item.get("created_at", ""), reverse=True)


def load_events(limit=15):
    if not AUDIT_FILE.exists():
        return []
    try:
        lines = AUDIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return list(reversed(events))


def short(value, width):
    value = str(value).replace("\\n", " ")
    return value if len(value) <= width else value[:width - 1] + "…"


def main():
    while True:
        jobs = load_jobs()
        events = load_events()
        active = [job for job in jobs if job.get("status") in {"queued", "running"}]
        finished = [job for job in jobs if job.get("status") not in {"queued", "running"}]
        os.system("clear")
        print("=" * 90)
        print(" REMOTEDEV42 MONITOR | actualisation 2s | Ctrl+C pour quitter")
        print("=" * 90)
        print(f"Tâches actives : {len(active)} | Tâches enregistrées : {len(jobs)}")
        print("\\nTÂCHES EN COURS")
        print("-" * 90)
        if not active:
            print("Aucune tâche en cours.")
        for job in active:
            print(f"[{job.get('status', '?').upper():7}] {job.get('id', '')[:8]} "
                  f"{short(job.get('command', ''), 14)} {short(' '.join(job.get('args', [])), 45)}")
            print(f"         PID={job.get('pid') or '-'} | cwd={short(job.get('cwd', ''), 65)}")
        print("\\nDERNIERS ÉVÉNEMENTS")
        print("-" * 90)
        if not events:
            print("Aucun événement enregistré pour le moment.")
        for event in events:
            print(f"{short(event.get('timestamp', ''), 25):25} "
                  f"{short(event.get('type', ''), 18):18} "
                  f"{short(event.get('command', event.get('job_id', '')), 20):20} "
                  f"rc={event.get('returncode', '-')}")
        print("\\nDERNIÈRES TÂCHES TERMINÉES")
        print("-" * 90)
        for job in finished[:5]:
            print(f"{job.get('status', '?'):10} {job.get('id', '')[:8]} "
                  f"{short(job.get('command', ''), 15):15} rc={job.get('returncode', '-')}")
        print("\\nJournal : logs/commands.jsonl")
        print("Sorties : logs/jobs/<job-id>.log")
        print("Ctrl+C ferme uniquement le moniteur, pas le serveur ni les tâches.")
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\\nMoniteur fermé. Les tâches continuent.")
