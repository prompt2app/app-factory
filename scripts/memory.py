#!/usr/bin/env python3
"""AI conversation memory (AI 对话记忆): keeps the Claude Code conversation of an app between machines.

Claude Code writes its conversation to ~/.claude/projects/<work dir, non-alphanumerics as '-'>/<session uuid>.jsonl
(plus <uuid>/ for large tool results and memory/ for its own notes). After a run, `save` packs the newest conversation
of the work dir and stores it on the Worker for the app (its whole version chain); before the first run on a new
machine, `restore` puts it back, so `claude --continue` goes on with the same conversation instead of starting cold.

  restore  GET  /api/factory/jobs/<id>/memory   -> tar.gz (404: none). Headers: x-p2a-memory-sha256,
                                                   x-p2a-memory-stale "1" when the conversation ended on another
                                                   version than this job starts from (a rolled back or older version).
  save     POST /api/factory/jobs/<id>/memory   tar.gz body -> {"ok":true} (or {"ok":true,"skipped":true} when a newer
                                                   job already saved this app's conversation)

Signed like every factory request (scripts/session.py): HMAC-SHA256 with CALLBACK_SECRET over
"<unix time>.<nonce>.GET <path>" or "<unix time>.<nonce>.POST <path> <sha256 hex of the body>".

Usage:
  memory.py restore <job id> <work dir>   prints one word: restored | stale | none   (always exits 0)
  memory.py save <job id> <work dir>      prints: saved | skipped | none | failed      (always exits 0)
Environment: CALLBACK_SECRET, and ORIGIN or CALLBACK_URL (the Worker origin is taken from it).
A missing or broken memory never fails a run: the AI then reads the code like before.
"""
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

UUID = re.compile(r"^[0-9a-f-]{36}$")
MAX_BYTES = 30 * 1024 * 1024
# What a stored archive may hold: the conversation, its side folder, and Claude Code's own memory notes.
MEMBER = re.compile(r"^(?:[0-9a-f-]{36}\.jsonl|[0-9a-f-]{36}(?:/[A-Za-z0-9._-]+)+|memory(?:/[A-Za-z0-9._-]+)*)$")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def origin():
    o = os.environ.get("ORIGIN", "").rstrip("/")
    if not o:
        cb = os.environ.get("CALLBACK_URL", "")
        o = cb.split("/api/callback/")[0] if "/api/callback/" in cb else ""
    return o if re.match(r"^https?://[A-Za-z0-9.-]+(:[0-9]+)?$", o) else ""


def project_dir(work):
    """Where Claude Code keeps the conversations of runs started in `work`."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
    return base / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(Path(work).resolve()))


def signed(raw):
    secret = os.environ.get("CALLBACK_SECRET", "")
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    sig = hmac.new(secret.encode(), f"{ts}.{nonce}.".encode() + raw, hashlib.sha256).hexdigest()
    return {"X-P2A-Timestamp": ts, "X-P2A-Nonce": nonce, "X-P2A-Signature": f"sha256={sig}", "user-agent": "prompt2app-factory"}


def request(method, path, body=None, tries=3):
    """(status, headers, bytes); status 0 for a network error. Retries network errors and 5xx."""
    url = origin() + path
    for attempt in range(tries):
        raw = f"GET {path}".encode() if body is None else f"POST {path} {hashlib.sha256(body).hexdigest()}".encode()
        headers = signed(raw)
        if body is not None:
            headers["content-type"] = "application/octet-stream"
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return resp.status, resp.headers, resp.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as err:
            status, hdrs, data = err.code, err.headers, (err.read() if err.fp else b"")
        except (urllib.error.URLError, OSError, ValueError) as err:
            log(f"::warning::memory: request failed: {err}")
            status, hdrs, data = 0, {}, b""
        if status and status < 500:
            return status, hdrs, data
        if attempt + 1 < tries:
            time.sleep(3 * (2 ** attempt))
    return status, hdrs, data


def engine_of(model):
    """"gpt" for the gateway models (gpt-* / deepseek-*, scripts/ai-env.sh), else "claude". A conversation never
    continues across the two: each side's thinking blocks are signed for its own service and would be rejected by the
    other."""
    return "gpt" if str(model or "").startswith(("gpt-", "deepseek-")) else "claude"


def conversation_engine(path):
    """Engine of the last assistant message in a Claude Code conversation file, or None when there is none."""
    last = None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"assistant"' not in line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                model = (ev.get("message") or {}).get("model") if ev.get("type") == "assistant" else None
                if model and model != "<synthetic>":
                    last = model
    except OSError:
        return None
    return engine_of(last) if last else None


def restore(job_id, work, model=None):
    """Puts the app's stored conversation back for runs in `work`. Returns "restored", "stale" or "none".
    `model` (default $CLAUDE_MODEL): a conversation of the other engine (Claude vs GPT) is not restored."""
    if not UUID.match(job_id or "") or not origin() or not os.environ.get("CALLBACK_SECRET"):
        return "none"
    status, headers, data = request("GET", f"/api/factory/jobs/{job_id}/memory")
    if status != 200 or not data or len(data) > MAX_BYTES:
        if status not in (200, 404):
            log(f"::warning::memory: restore answered {status}")
        return "none"
    want = (headers.get("x-p2a-memory-sha256") or "").lower()
    if want and hashlib.sha256(data).hexdigest() != want:
        log("::warning::memory: checksum mismatch, not restored")
        return "none"
    dest = project_dir(work)
    tmp = dest.with_name(dest.name + ".restore")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            members = []
            for m in tar.getmembers():
                name = m.name.lstrip("./")
                if not name or not MEMBER.match(name) or not (m.isfile() or m.isdir()):
                    continue
                m.name = name
                members.append(m)
            if not any(m.name.endswith(".jsonl") and "/" not in m.name for m in members):
                return "none"
            tar.extractall(tmp, members=members, filter="data")
        want_engine = engine_of(model if model is not None else os.environ.get("CLAUDE_MODEL", ""))
        convs = [p for p in tmp.glob("*.jsonl") if UUID.match(p.stem)]
        had = {conversation_engine(p) for p in convs} - {None}
        if had and want_engine not in had:
            log(f"memory: the stored conversation is from {'/'.join(sorted(had))}, this run uses {want_engine}: not restored")
            return "none"
        dest.mkdir(parents=True, exist_ok=True)
        for p in tmp.iterdir():
            target = dest / p.name
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
            shutil.move(str(p), str(target))
    except (tarfile.TarError, OSError, EOFError) as err:
        log(f"::warning::memory: could not unpack: {err!r}")
        return "none"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return "stale" if headers.get("x-p2a-memory-stale") == "1" else "restored"


def pack(work):
    """tar.gz of the newest conversation of `work` (with its side folder and memory/), or None."""
    d = project_dir(work)
    convs = sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []
    convs = [p for p in convs if UUID.match(p.stem)]
    if not convs:
        return None
    conv = convs[0]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
        tar.add(conv, arcname=conv.name)
        for extra in (d / conv.stem, d / "memory"):
            if extra.is_dir():
                for p in sorted(extra.rglob("*")):
                    rel = p.relative_to(d).as_posix()
                    if p.is_file() and not p.is_symlink() and MEMBER.match(rel):
                        tar.add(p, arcname=rel, recursive=False)
    data = buf.getvalue()
    if len(data) > MAX_BYTES:
        # Too big with the side folder: the conversation alone.
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=9) as tar:
            tar.add(conv, arcname=conv.name)
        data = buf.getvalue()
    return data if len(data) <= MAX_BYTES else None


def save(job_id, work):
    """Stores the newest conversation of `work` as the app's memory. Returns "saved", "skipped", "none" or "failed"."""
    if not UUID.match(job_id or "") or not origin() or not os.environ.get("CALLBACK_SECRET"):
        return "none"
    try:
        data = pack(work)
    except OSError as err:
        log(f"::warning::memory: could not pack: {err!r}")
        return "failed"
    if data is None:
        return "none"
    status, _, body = request("POST", f"/api/factory/jobs/{job_id}/memory", data)
    if status != 200:
        log(f"::warning::memory: save answered {status} {body[:200]!r}")
        return "failed"
    try:
        answer = json.loads(body.decode("utf-8") or "{}")
    except ValueError:
        answer = {}
    return "skipped" if answer.get("skipped") else "saved"


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("restore", "save"):
        log("usage: memory.py restore|save <job id> <work dir>")
        return 0
    _, cmd, job_id, work = sys.argv
    try:
        out = restore(job_id, work) if cmd == "restore" else save(job_id, work)
    except Exception as err:  # noqa: BLE001 - memory is a bonus, never a reason to fail a run
        log(f"::warning::memory {cmd} crashed: {err!r}")
        out = "none" if cmd == "restore" else "failed"
    print(out, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
