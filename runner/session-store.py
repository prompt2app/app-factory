#!/usr/bin/env python3
"""Keeps the AI's conversation (Claude Code session) between rounds of the same app, on the runner host.

The generate job on our own machine (runner/README.md) calls this before and after the AI runs:
  POST /restore?parent=<job id>   -> the saved session of the parent round (tar.gz), 404 when none
  POST /save                      -> stores the body (tar.gz) as this job's session
So round N+1 continues round N's conversation instead of starting cold.

Who is calling is not taken from the request: the caller's IP gives its container (p2a-runner-<n>),
and GitHub says which job is running on runner p2a-hk-<n> right now ("app <job id>"). Each job may
restore once and save once; the workflow restores before the AI starts, so the AI cannot use it to
read another app's session afterwards. The caller passes its GITHUB_TOKEN (actions: read) for the API.

Listens on the Docker bridge only (172.17.0.1:8790), never on the public interface.
Sessions older than 30 days are removed by the cleanup timer (session-store-clean).
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

REPO = "prompt2app/app-factory"
STORE = "/srv/p2a/state"
MAX_BYTES = 64 * 1024 * 1024
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
used = {}  # (job id, action) -> time
lock = threading.Lock()


def container_of(ip):
    out = subprocess.run(["docker", "ps", "--filter", "name=p2a-runner-", "--format", "{{.Names}}"],
                         capture_output=True, text=True, timeout=10).stdout.split()
    for name in out:
        cip = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        if cip == ip:
            return name
    return None


def gh(path, token):
    req = urllib.request.Request("https://api.github.com/repos/" + REPO + path, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "User-Agent": "p2a-session-store"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def job_of(ip, token):
    """The job id ("app <uuid>" run) running on the caller's runner right now, else None."""
    name = container_of(ip)
    if not name:
        return None
    runner = "p2a-hk-" + name.rsplit("-", 1)[1]
    for run in gh("/actions/runs?status=in_progress&per_page=50", token).get("workflow_runs", []):
        m = re.fullmatch(r"app ([0-9a-f-]{36})", run.get("display_title") or "")
        if not m:
            continue
        for job in gh("/actions/runs/%d/jobs?filter=latest" % run["id"], token).get("jobs", []):
            if job.get("runner_name") == runner and job.get("status") == "in_progress":
                return m.group(1)
    return None


def once(job, action):
    with lock:
        now = time.time()
        for k in [k for k, t in used.items() if now - t > 3 * 3600]:
            del used[k]
        if (job, action) in used:
            return False
        used[(job, action)] = now
        return True


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_POST(self):
        try:
            url = urlparse(self.path)
            token = (self.headers.get("Authorization") or "").replace("Bearer ", "").strip()
            if not token:
                return self.reply(401, b"no token")
            job = job_of(self.client_address[0], token)
            if not job:
                return self.reply(403, b"no running job on this runner")
            if url.path == "/restore":
                parent = (parse_qs(url.query).get("parent") or [""])[0]
                if not once(job, "restore"):
                    return self.reply(409, b"already restored")
                if not parent:
                    return self.reply(204)
                if not UUID.match(parent):
                    return self.reply(400, b"bad parent")
                path = os.path.join(STORE, parent + ".tgz")
                if not os.path.exists(path):
                    return self.reply(404, b"no session")
                with open(path, "rb") as f:
                    return self.reply(200, f.read(), "application/gzip")
            if url.path == "/save":
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BYTES:
                    return self.reply(413, b"too large")
                if not once(job, "save"):
                    return self.reply(409, b"already saved")
                data = self.rfile.read(n)
                tmp = os.path.join(STORE, job + ".tmp")
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, os.path.join(STORE, job + ".tgz"))
                return self.reply(201, b"saved")
            return self.reply(404)
        except Exception as err:  # noqa: BLE001
            print("error:", err, flush=True)
            return self.reply(500, b"error")

    def log_message(self, fmt, *args):
        print("%s %s" % (self.client_address[0], fmt % args), flush=True)


if __name__ == "__main__":
    os.makedirs(STORE, exist_ok=True)
    ThreadingHTTPServer(("172.17.0.1", 8790), Handler).serve_forever()
