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

Usage:
  activity.py watch <log> <stopfile>   report every ~8 s while the run lasts; one last report and the
                                       summary when <stopfile> appears
Never fails the build: every error is printed as a warning and ignored.
Each step may also carry "x": what it really is, for the page to show under the newest step: the command line of a
shell step (cd / export prefixes dropped), the lines an edit removes ("- ") and adds ("+ "), or the first lines of a
new file. At most 400 characters, things that look like keys masked.
Only the owner of the job sees this (the Worker serves it on their own job).
"""
import json
import os
import re
import subprocess
import sys
import time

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


def watch(log, stop):
    st, last = State(), None
    while True:
        done = os.path.exists(stop)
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
        if len(sys.argv) == 4 and sys.argv[1] == "watch":
            watch(sys.argv[2], sys.argv[3])
    except Exception as err:  # noqa: BLE001
        print(f"::warning::activity watcher stopped: {err}")
    sys.exit(0)
