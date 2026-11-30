#!/usr/bin/env python3
"""Live progress of the Claude Code run for the prompt2app page ("正在执行…").

Reads the stream-json log Claude Code writes (agent.raw.log) and reports through scripts/callback.sh:
  intent    the first sentence the agent says (what it is going to do)
  plan      the agent's own task list (TodoWrite): [{"t": text, "s": pending|in_progress|completed}]
  activity  {"n": total steps so far, "items": the last 10 [{"k": kind, "d": detail}]}
            kinds: read, write, edit, run, find, plan, other; detail is a work-relative path or a command
  summary   the agent's closing message (what it built / changed), sent once at the end

Usage:
  activity.py watch <log> <stopfile>   report every ~8 s while the run lasts; one last report and the
                                       summary when <stopfile> appears
Never fails the build: every error is printed as a warning and ignored.
Only the owner of the job sees this (the Worker serves it on their own job). File contents are never sent.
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


def first_sentence(text):
    t = " ".join(text.split())
    m = re.search(r"^(.{6,160}?(?:[。！？]|[.!?](?=\s|$)))", t)
    return m.group(1) if m else clip(t, 160)


class State:
    def __init__(self):
        self.items, self.n, self.plan, self.intent, self.last_text, self.result, self.pos = [], 0, [], "", "", "", 0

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
                elif c.get("type") == "tool_use":
                    self.tool(c.get("name", ""), c.get("input") or {})

    def tool(self, name, inp):
        kind = KINDS.get(name, "other")
        if kind == "plan":
            todos = inp.get("todos") or []
            self.plan = [{"t": clip(t.get("content") or t.get("activeForm"), 80), "s": t.get("status", "pending")} for t in todos[:8] if isinstance(t, dict)]
            return
        if kind in ("read", "write", "edit"):
            d = rel(inp.get("file_path") or inp.get("notebook_path"))
        elif kind == "run":
            d = SECRETISH.sub("…", clip(inp.get("command"), 90))
        elif kind == "find":
            d = clip(inp.get("pattern") or inp.get("path"), 60)
        else:
            d = name
        self.n += 1
        self.items = (self.items + [{"k": kind, "d": clip(d, 90)}])[-10:]

    def body(self, final=False):
        b = {"status": "generating", "activity": {"n": self.n, "items": self.items}}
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
