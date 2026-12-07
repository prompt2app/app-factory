#!/usr/bin/env python3
"""Keeps the AI生剧 job's callback key away from the AI (build-app.yml "video" job).

The AI runs as the runner's own user, so anything it leaves behind (a process, a file in PATH or in the user's Python
packages, a line in $GITHUB_ENV) could reach a later step that holds CALLBACK_SECRET. This script is installed
root-owned in /opt/p2a-guard before the AI runs (the "Lock the runner" step, which also takes away sudo and docker),
and is always run as `/usr/bin/python3 -I /opt/p2a-guard/guard.py`, so neither PATH, PYTHON* variables, the user's
site-packages nor the working directory can change what it does. Only the standard library is used.

    guard.py snapshot <out>          the processes of this user that may live on (the runner itself): every one but
                                     this command's parent (the step shell) and its children
    guard.py sweep <allow> [<pid>]   freeze, then kill, every process of this user that is not in <allow>, not an
                                     ancestor of this command and not <pid> (the progress watcher). Exit 1 when some
                                     are still alive after three rounds.
    guard.py wipe [output]           empty $GITHUB_ENV, $GITHUB_PATH and $GITHUB_STEP_SUMMARY (and $GITHUB_OUTPUT with
                                     "output") even when the AI made them read-only, replaced them with a link or a
                                     folder or made their folder read-only. Exit 1 when one could not be emptied.
"""
import os
import shutil
import signal
import stat
import subprocess
import sys
import time


def procs():
    """{pid: (ppid, start)} of this user's processes (start: clock ticks after boot, so a reused pid is not the
    process the snapshot saw)."""
    uid, out = os.getuid(), {}
    if os.path.isdir("/proc/self"):
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                if os.stat(f"/proc/{name}").st_uid != uid:
                    continue
                with open(f"/proc/{name}/stat", "rb") as f:
                    data = f.read().decode("ascii", "replace")
                # pid (comm) state ppid ... starttime (field 22): comm may hold spaces and parentheses, so read
                # after the last ")".
                rest = data[data.rindex(")") + 2:].split()
                if rest[0] in ("Z", "X"):
                    continue  # dead, only waiting to be reaped: it cannot run anything
                out[int(name)] = (int(rest[1]), int(rest[19]))
            except (OSError, ValueError, IndexError):
                continue
        return out
    # Not Linux (local tests only).
    res = subprocess.run(["/bin/ps", "-A", "-o", "pid=,ppid=,uid=,stat="], capture_output=True, text=True, check=False)
    for line in res.stdout.splitlines():
        p = line.split()
        if len(p) == 4 and int(p[2]) == uid and not p[3].startswith("Z"):
            out[int(p[0])] = (int(p[1]), 0)
    return out


def ancestors(table, pid):
    seen = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        pid = table[pid][0] if pid in table else parent_of(pid)
    return seen


def parent_of(pid):
    """The parent of a process of another user (the chain may pass through one)."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            data = f.read().decode("ascii", "replace")
        return int(data[data.rindex(")") + 2:].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def subtree(table, root):
    out, todo = set(), [root]
    while todo:
        p = todo.pop()
        if p in out:
            continue
        out.add(p)
        todo.extend(c for c, v in table.items() if v[0] == p)
    return out


def snapshot(path):
    table = procs()
    skip = subtree(table, os.getppid()) | {os.getpid()}
    keep = sorted(p for p in table if p not in skip)
    with open(path, "w", encoding="ascii") as f:
        f.write("".join(f"{p}:{table[p][1]}\n" for p in keep))
    print(f"guard: {len(keep)} processes of the runner itself")


def read_allow(path):
    out = set()
    with open(path, encoding="ascii") as f:
        for x in f.read().split():
            pid, _, start = x.partition(":")
            if pid.isdigit() and start.isdigit():
                out.add((int(pid), int(start)))
    return out


def leftovers(table, allow, extra):
    keep = ancestors(table, os.getpid()) | ({extra} if extra else set())
    me = os.getpid()
    # (v[0] == me: only the /bin/ps of the local-test fallback; on Linux this has no children.)
    return [p for p, v in table.items() if p not in keep and v[0] != me and (p, v[1]) not in allow]


def sweep(allow_path, extra=None):
    allow, extra = read_allow(allow_path), int(extra) if extra else None
    for rnd in range(3):
        left = leftovers(procs(), allow, extra)
        if not left:
            return 0
        for sig in (signal.SIGSTOP, signal.SIGKILL):
            for p in left:
                try:
                    os.kill(p, sig)
                except OSError:
                    pass
        print(f"guard: stopped {len(left)} leftover processes (round {rnd + 1})")
        time.sleep(1)
    left = leftovers(procs(), allow, extra)
    if left:
        print(f"::error::guard: {len(left)} leftover processes could not be stopped")
        return 1
    return 0


def reset(path):
    """Makes <path> an empty regular file again, whatever the AI did to it. True when it is."""
    if not path:
        return True
    parent = os.path.dirname(path) or "."
    try:
        os.chmod(parent, stat.S_IRWXU | (os.stat(parent).st_mode & 0o077))
    except OSError:
        pass
    try:
        st = os.lstat(path)
        if stat.S_ISDIR(st.st_mode):
            for root, dirs, _ in os.walk(path):
                for d in dirs:
                    try:
                        os.chmod(os.path.join(root, d), stat.S_IRWXU)
                    except OSError:
                        pass
            os.chmod(path, stat.S_IRWXU)
            shutil.rmtree(path)
        else:
            os.unlink(path)
    except FileNotFoundError:
        pass
    except OSError as err:
        print(f"::error::guard: could not remove {os.path.basename(path)}: {type(err).__name__}")
        return False
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        os.close(fd)
        st = os.lstat(path)
        return stat.S_ISREG(st.st_mode) and st.st_size == 0
    except OSError as err:
        print(f"::error::guard: could not recreate {os.path.basename(path)}: {type(err).__name__}")
        return False


def wipe(output=False):
    names = ["GITHUB_ENV", "GITHUB_PATH", "GITHUB_STEP_SUMMARY"] + (["GITHUB_OUTPUT"] if output else [])
    ok = True
    for n in names:
        if not reset(os.environ.get(n, "")):
            print(f"::error::guard: ${n} could not be emptied")
            ok = False
    return 0 if ok else 1


def main(argv):
    if len(argv) == 3 and argv[1] == "snapshot":
        snapshot(argv[2])
        return 0
    if len(argv) in (3, 4) and argv[1] == "sweep":
        return sweep(argv[2], argv[3] if len(argv) == 4 else None)
    if len(argv) in (2, 3) and argv[1] == "wipe":
        return wipe(len(argv) == 3 and argv[2] == "output")
    print(__doc__.split("\n\n")[2] if "\n\n" in __doc__ else __doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
