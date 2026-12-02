#!/usr/bin/env python3
"""Live progress of the Claude Code run for the prompt2app page ("正在执行…").

Reads the stream-json log Claude Code writes (agent.raw.log) and reports through scripts/callback.sh:
  intent    the first sentence the agent says (what it is going to do)
  plan      the agent's own task list (TodoWrite): [{"t": text, "s": pending|in_progress|completed}]
  activity  {"n": total steps so far, "items": the last 10 [{"k": kind, "d": detail}],
             "feed": the last 40 entries in order: what the agent said ({"k": "say", "d": text}) and each step}
            kinds: read, write, edit, run, find, build, other; detail is a work-relative path, a search pattern or a
            short command. Shell commands are read for what they do (sed -n / cat -> read the file, sed -i or a
            python script writing a file -> edit it, grep -> find, npm run build -> build) so the page can say so.
  summary   the agent's closing message (what it built / changed), sent once at the end

  live code  the files of the workspace (<workdir>, default the current directory) that changed since the last
            look, whole, to POST <site>/api/factory/jobs/<id>/live (signed like callback.sh) for the page's 代码
            pane, with the list of every file. Same files as the source zip (no private uploads, dependencies,
            build output). A new app (MODE is not revise) also sends the files that were there at the start.

Usage:
  activity.py watch <log> <stopfile> [<workdir>]   report every ~8 s while the run lasts; one last report and the
                                       summary when <stopfile> appears
Never fails the build: every error is printed as a warning and ignored.
Each step may also carry "x": what it really is, for the page to show under the newest step: the command line of a
shell step (cd / export prefixes dropped), the lines an edit removes ("- ") and adds ("+ "), or the first lines of a
new file. At most 400 characters, things that look like keys masked.
Only the owner of the job sees this (the Worker serves it on their own job).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALLBACK = os.path.join(ROOT, "scripts", "callback.sh")
KINDS = {"Read": "read", "Write": "write", "Edit": "edit", "MultiEdit": "edit", "NotebookEdit": "edit",
         "Bash": "run", "Glob": "find", "Grep": "find", "LS": "find", "TodoWrite": "plan"}
SECRETISH = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}|[A-Za-z0-9+/=_-]{40,})")


def clip(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def rel(path):
    p = str(path or "")
    i = p.rfind("/work/")
    return p[i + 6:] if i >= 0 else os.path.basename(p) if p.startswith("/") else p


SHELL_READ = {"cat", "head", "tail", "wc", "less", "nl", "file", "stat"}
SHELL_FIND = {"grep", "rg", "ls", "find", "tree", "fd"}
BUILD_WORDS = re.compile(r"\b(build|test|tsc|vue-tsc|check|lint|vitest|jest|install)\b")


def _words(part):
    try:
        import shlex
        return shlex.split(part, posix=True)
    except ValueError:
        return part.split()


def describe_shell(cmd):
    """(kind, detail) for a shell command, read for what it does; never the whole command line."""
    c = str(cmd or "")
    body = c.split("<<", 1)[0]
    parts = [p.strip() for p in re.split(r"&&|;|\|\||\n", body) if p.strip()]
    parts = [p for p in parts if not re.match(r"^(cd|export|set|source|\.)\b", p)] or parts
    if re.search(r"\bpython3?\b", body) and "<<" in c:
        written = re.findall(r"""(?:open\(\s*|Path\(\s*|\bf\s*=\s*|\bp\s*=\s*|\bpath\s*=\s*)['"]([^'"]+\.[A-Za-z0-9]{1,6})['"]""", c)
        if re.search(r"write|\.replace\(|sub\(", c) and written:
            files = list(dict.fromkeys(rel(w) for w in written))
            return "edit", "、".join(files[:3]) + (f" 等 {len(files)} 个文件" if len(files) > 3 else "")
        return "run", "Python 脚本"
    if not parts:
        return "run", clip(c, 60)
    w = _words(parts[0].split("|")[0])
    if not w:
        return "run", clip(c, 60)
    prog = os.path.basename(w[0])
    args = [a for a in w[1:] if not a.startswith("-")]
    if prog == "sed":
        target = rel(args[-1]) if len(args) >= 2 else ""
        return ("edit" if any(a.startswith("-i") for a in w[1:]) else "read"), target or "文件"
    if prog in SHELL_READ:
        return "read", "、".join(rel(a) for a in args[:3]) or prog
    if prog in ("grep", "rg"):
        return "find", clip(args[0], 50) if args else prog
    if prog in SHELL_FIND:
        return "find", rel(args[0]) if args else "文件列表"
    if prog in ("npm", "pnpm", "yarn", "npx", "cargo", "node") and BUILD_WORDS.search(parts[0]):
        return "build", clip(" ".join(w[:4]), 50)
    if prog == "git":
        return "run", clip(" ".join(w[:3]), 40)
    return "run", clip(SECRETISH.sub("…", " ".join(w[:4])), 60)


X_MAX = 400


def xclip(text):
    t = SECRETISH.sub("…", str(text or "")).strip("\n")
    return t if len(t) <= X_MAX else t[: X_MAX - 1] + "…"


def shell_text(cmd):
    """The command line without the cd / export set-up in front, heredoc bodies cut to their first lines."""
    c = str(cmd or "").strip()
    c = re.sub(r"^(?:\s*(?:cd|export|set|source)\b[^;&\n]*(?:&&|;|\n)\s*)+", "", c)
    lines = c.splitlines()
    return "\n".join(lines[:8]) + ("\n…" if len(lines) > 8 else "")


def lines_of(text, mark, n):
    ls = [l for l in str(text or "").splitlines() if l.strip()]
    out = [mark + l.rstrip() for l in ls[:n]]
    if len(ls) > n:
        out.append(f"{mark}… 还有 {len(ls) - n} 行")
    return out


def change_text(name, inp):
    """Removed and added lines of an edit, or the start of a written file."""
    if name == "Write":
        return "\n".join(lines_of(inp.get("content"), "+ ", 8))
    edits = inp.get("edits") if name == "MultiEdit" else [inp]
    out = []
    for e in (edits or [])[:2]:
        if not isinstance(e, dict):
            continue
        out += lines_of(e.get("old_string"), "- ", 3) + lines_of(e.get("new_string"), "+ ", 6)
    return "\n".join(out)


def first_sentence(text):
    t = " ".join(text.split())
    m = re.search(r"^(.{6,160}?(?:[。！？]|[.!?](?=\s|$)))", t)
    return m.group(1) if m else clip(t, 160)


class State:
    def __init__(self):
        self.items, self.n, self.plan, self.intent, self.last_text, self.result, self.pos = [], 0, [], "", "", "", 0
        self.log = []

    def feed(self, path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self.pos)
                data = f.read()
        except FileNotFoundError:
            return
        # keep a partial last line for the next read
        cut = data.rfind("\n")
        if cut < 0:
            return
        self.pos += len(data[: cut + 1].encode("utf-8"))
        for line in data[: cut + 1].splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "result" and isinstance(ev.get("result"), str):
                self.result = ev["result"]
            if ev.get("type") != "assistant":
                continue
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "text" and c.get("text", "").strip():
                    self.last_text = c["text"]
                    if not self.intent:
                        self.intent = first_sentence(c["text"])
                    self.add({"k": "say", "d": clip(SECRETISH.sub("…", c["text"]), 200)})
                elif c.get("type") == "tool_use":
                    self.tool(c.get("name", ""), c.get("input") or {})

    def tool(self, name, inp):
        kind = KINDS.get(name, "other")
        if kind == "plan":
            todos = inp.get("todos") or []
            self.plan = [{"t": clip(t.get("content") or t.get("activeForm"), 80), "s": t.get("status", "pending")} for t in todos[:8] if isinstance(t, dict)]
            return
        x = ""
        if kind in ("read", "write", "edit"):
            d = rel(inp.get("file_path") or inp.get("notebook_path"))
            if kind != "read":
                x = change_text(name, inp)
        elif kind == "run":
            kind, d = describe_shell(inp.get("command"))
            x = shell_text(inp.get("command"))
        elif kind == "find":
            d = clip(inp.get("pattern") or inp.get("path"), 60)
        else:
            d = name
        self.n += 1
        self.items = (self.items + [{"k": kind, "d": clip(d, 90)}])[-10:]
        entry = {"k": kind, "d": clip(d, 120)}
        if x.strip():
            entry["x"] = xclip(x)
        self.add(entry)

    def add(self, entry):
        # Bounded: the callback body must stay well under the Worker's 64 KB.
        self.log = (self.log + [entry])[-40:]

    def body(self, final=False):
        feed = self.log
        # The closing message becomes the summary; it is not repeated at the end of the feed.
        if final and feed and feed[-1]["k"] == "say":
            feed = feed[:-1]
        b = {"status": "generating", "activity": {"n": self.n, "items": self.items, "feed": feed}}
        if self.intent:
            b["intent"] = self.intent
        if self.plan:
            b["plan"] = self.plan
        if final:
            text = self.result or self.last_text
            if text.strip():
                b["summary"] = text.strip()[:1500]
        return b


def send(body):
    try:
        subprocess.run([CALLBACK, json.dumps(body, ensure_ascii=False)], check=False, timeout=60, stdout=subprocess.DEVNULL)
    except Exception as err:  # noqa: BLE001 - progress is best effort
        print(f"::warning::activity callback failed: {err}")


# ---- Live code ----

LIVE_SKIP_TOP = {"CLAUDE.md", "REQUEST.md", "REQUEST.orig.md", "requirements", ".git", "node_modules", "dist", "_render"}
LIVE_SKIP_DIR = {"node_modules", "target", "gen", "dist", "unpackage", ".git", ".vite", ".cache", "__pycache__"}
LIVE_MAX_TEXT = 300_000
LIVE_MAX_FILES = 3000
LIVE_MAX_BODY = 1_500_000


class Live:
    """Snapshots of the workspace: sends what changed since the last snapshot it sent."""

    def __init__(self, workdir):
        self.dir = workdir
        url, self.secret = os.environ.get("CALLBACK_URL", ""), os.environ.get("CALLBACK_SECRET", "")
        m = re.match(r"^(https?://[^/]+)/api/callback/([0-9a-f-]{36})$", url)
        self.url = f"{m.group(1)}/api/factory/jobs/{m.group(2)}/live" if m and self.secret and workdir else ""
        self.sent = {}  # path -> (mtime_ns, size, sha1)
        self.list_key = None
        self.on = bool(self.url)
        if self.on and os.environ.get("MODE", "revise") == "revise":
            self.sent = {p: v for p, v in self.scan().items()}  # the parent's code: the page has it from its zip

    def scan(self):
        out = {}
        for root, dirs, files in os.walk(self.dir):
            relroot = os.path.relpath(root, self.dir).replace(os.sep, "/")
            top = relroot == "."
            dirs[:] = sorted(d for d in dirs if d not in LIVE_SKIP_DIR and not (top and (d in LIVE_SKIP_TOP or d.startswith("ref-"))))
            for n in files:
                if n == ".DS_Store" or (top and (n in LIVE_SKIP_TOP or n.startswith("ref-"))):
                    continue
                full = os.path.join(root, n)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if not os.path.isfile(full):
                    continue
                p = n if top else f"{relroot}/{n}"
                old = self.sent.get(p)
                if old and old[0] == st.st_mtime_ns and old[1] == st.st_size:
                    out[p] = old
                    continue
                h = hashlib.sha1()
                try:
                    with open(full, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 16), b""):
                            h.update(chunk)
                except OSError:
                    continue
                out[p] = (st.st_mtime_ns, st.st_size, h.hexdigest())
                if len(out) >= LIVE_MAX_FILES:
                    return out
        return out

    def entry(self, p, size):
        if size > LIVE_MAX_TEXT:
            return {"p": p, "size": size, "big": True}
        try:
            with open(os.path.join(self.dir, p), "rb") as f:
                data = f.read()
        except OSError:
            return None
        if b"\0" in data[:8000]:
            return {"p": p, "size": size, "bin": True}
        try:
            return {"p": p, "size": size, "t": data.decode("utf-8")}
        except UnicodeDecodeError:
            return {"p": p, "size": size, "bin": True}

    def tick(self):
        if not self.on:
            return
        now = self.scan()
        changed = [p for p, v in now.items() if (self.sent.get(p) or (0, 0, ""))[2] != v[2]]
        gone = [p for p in self.sent if p not in now]
        lst = sorted([p, v[1]] for p, v in now.items())
        key = hashlib.sha1(json.dumps(lst).encode()).hexdigest()
        if not changed and not gone and key == self.list_key:
            return
        files = [{"p": p, "del": True} for p in gone]
        for p in sorted(changed):
            e = self.entry(p, now[p][1])
            if e:
                files.append(e)
        batches, cur, size = [], [], 0
        for f in files:
            n = len(f.get("t", "")) + 200
            if cur and size + n > LIVE_MAX_BODY:
                batches.append(cur)
                cur, size = [], 0
            cur.append(f)
            size += n
        batches.append(cur)
        ok = True
        for i, b in enumerate(batches):
            body = {"files": b}
            if i == len(batches) - 1:
                body["list"] = lst
            ok = self.post(body) and ok
        if ok:
            self.sent, self.list_key = now, key

    def post(self, body):
        raw = json.dumps(body, ensure_ascii=False)
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        sig = hmac.new(self.secret.encode(), f"{ts}.{nonce}.{raw}".encode(), hashlib.sha256).hexdigest()
        req = urllib.request.Request(self.url, data=raw.encode(), method="POST", headers={
            "content-type": "application/json", "user-agent": "prompt2app-factory", "X-P2A-Timestamp": ts, "X-P2A-Nonce": nonce,
            "X-P2A-Signature": f"sha256={sig}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return 200 <= resp.status < 300
        except urllib.error.HTTPError as err:
            if err.code == 404:  # a site without the 代码 pane: stop trying
                self.on = False
            print(f"::warning::live code upload failed: HTTP {err.code}")
        except Exception as err:  # noqa: BLE001 - best effort
            print(f"::warning::live code upload failed: {err}")
        return False


def watch(log, stop, workdir=None):
    st, last = State(), None
    try:
        live = Live(workdir or os.getcwd())
    except Exception as err:  # noqa: BLE001
        print(f"::warning::live code off: {err}")
        live = None
    while True:
        done = os.path.exists(stop)
        if live:
            try:
                live.tick()
            except Exception as err:  # noqa: BLE001
                print(f"::warning::live code: {err}")
        st.feed(log)
        body = st.body(final=done)
        key = json.dumps(body, sort_keys=True)
        if key != last and (st.n or st.intent or done):
            send(body)
            last = key
        if done:
            return
        for _ in range(8):
            if os.path.exists(stop):
                break
            time.sleep(1)


if __name__ == "__main__":
    try:
        if len(sys.argv) in (4, 5) and sys.argv[1] == "watch":
            watch(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) == 5 else None)
    except Exception as err:  # noqa: BLE001
        print(f"::warning::activity watcher stopped: {err}")
    sys.exit(0)
