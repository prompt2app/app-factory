#!/usr/bin/env python3
"""Catches file-export mistakes that only show up on an Android phone (run by scripts/android-check.sh).

Usage:  python3 scripts/android-file-check.py <project-dir>
Exit:   0  no finding (or no Tauri project)
        1  findings; each is printed as "<file>:<line>: <problem>" and says what to do instead

Why: on Android, Tauri's download / document folders are the app's own folder under Android/data/<id>/files, which
does not exist until something creates it, and a file picked with the save dialog is a content:// URI that std::fs
cannot open. Both fail with "No such file or directory (os error 2)" at the user's first 导出备份 (2026-12-09). The
desktop build works, so no check that runs on Linux sees it. The rules are in agent/CLAUDE.md ("Android (Tauri)").

Checks (on the app's own sources: src/ and src-tauri/src/; node_modules, dist, gen and target are skipped):
  A  an Android-only absolute path in a string literal (/sdcard, /storage/emulated, /storage/self, /data/data, /data/user/N)
  B  a download / document / desktop / public folder API (JS or Rust) in a file that also writes files, unless that file
     chooses its target with the save dialog
  C  a #[tauri::command] that hands one of its string parameters straight to std::fs / File / OpenOptions (a picked
     file is a content:// URI there; write it from the front end with @tauri-apps/plugin-fs instead)
Only the standard library is used. The scanner blanks comments (and, for B and C, string contents) first, so a
mention in a comment or a string does not trigger a check.
"""
import re
import sys
from pathlib import Path

SKIP_DIRS = {"node_modules", "dist", "gen", "target", ".git"}
JS_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".svelte"}
RUST_EXT = {".rs"}


def blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def scan(text: str, js: bool) -> tuple[str, str]:
    """Returns (comments blanked, strings kept; comments and strings blanked). Same length as the input."""
    keep, code = [], []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            keep.append(blank(text[i:j])); code.append(blank(text[i:j])); i = j
        elif ch == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            keep.append(blank(text[i:j])); code.append(blank(text[i:j])); i = j
        elif ch == '"' or (js and ch in "'`"):
            j = i + 1
            while j < n and text[j] != ch:
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            keep.append(text[i:j]); code.append(blank(text[i:j])); i = j
        else:
            keep.append(ch); code.append(ch); i += 1
    return "".join(keep), "".join(code)


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def matching(text: str, open_index: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    for k in range(open_index, len(text)):
        if text[k] == open_ch:
            depth += 1
        elif text[k] == close_ch:
            depth -= 1
            if depth == 0:
                return k
    return len(text) - 1


ANDROID_ONLY_PATH = re.compile(r"""["'`](?:/sdcard\b|/mnt/sdcard\b|/storage/emulated\b|/storage/self\b|/data/data/|/data/user/\d+/)""")
JS_FOLDER_API = re.compile(
    r"\b(?:downloadDir|documentDir|desktopDir|publicDir|pictureDir|videoDir|audioDir|homeDir)\s*\("
    r"|\bBaseDirectory\.(?:Download|Document|Desktop|Public|Picture|Video|Audio|Home)\b")
RUST_FOLDER_API = re.compile(
    r"\b(?:download_dir|document_dir|desktop_dir|public_dir|picture_dir|video_dir|audio_dir|home_dir)\s*\(")
JS_WRITE = re.compile(r"\b(?:writeTextFile|writeFile|writeBinaryFile|mkdir|copyFile)\s*\(")
RUST_WRITE = re.compile(r"\bfs::(?:write|create_dir|create_dir_all|copy|rename)\s*\(|\bFile::create\s*\(|\.write_all\s*\(")
JS_SAVE_DIALOG = re.compile(r"\bsave\s*\(")
RUST_SAVE_DIALOG = re.compile(r"\bsave_file\s*\(")
COMMAND_ATTR = re.compile(r"#\[(?:tauri::)?command\b[^\]]*\]")
FN_HEAD = re.compile(r"\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+\w+\s*(?:<[^>]*>)?\s*\(")
STRING_PARAM = re.compile(r"^\s*(?:&\s*(?:'\w+\s+)?)?(?:mut\s+)?(?:String|str|PathBuf|Path|OsString)\b")


def split_params(text: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch in "<([":
            depth += 1
        elif ch in ">)]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def check_commands(rel: str, keep: str, code: str) -> list[str]:
    found = []
    for attr in COMMAND_ATTR.finditer(code):
        head = FN_HEAD.match(code, attr.end())
        if not head:
            continue
        open_paren = head.end() - 1
        close_paren = matching(code, open_paren, "(", ")")
        names = []
        origin = {}  # a local alias of a parameter -> the parameter's name
        for p in split_params(code[open_paren + 1:close_paren]):
            if ":" not in p:
                continue
            name, typ = p.split(":", 1)
            name = name.strip().removeprefix("mut ").strip()
            if STRING_PARAM.match(typ) and re.fullmatch(r"\w+", name):
                names.append(name)
                origin[name] = name
        brace = code.find("{", close_paren)
        if not names or brace < 0:
            continue
        body = code[brace:matching(code, brace, "{", "}") + 1]
        # let p = PathBuf::from(&name) / Path::new(name): the path is the parameter too
        for alias in re.finditer(r"\blet\s+(?:mut\s+)?(\w+)\s*(?::[^=;]+)?=\s*(?:std::path::|path::)?(?:PathBuf::from|Path::new)\(\s*&?\s*(\w+)\s*\)", body):
            if alias.group(2) in names:
                names.append(alias.group(1))
                origin[alias.group(1)] = origin[alias.group(2)]
        for name in names:
            use = re.search(
                r"\bfs::\w+\s*\(\s*&?\s*(?:mut\s+)?%s\b|\bFile::(?:create|open|create_new)\s*\(\s*&?\s*%s\b|\.open\s*\(\s*&?\s*%s\b"
                % (name, name, name), body)
            if use:
                at = brace + use.start()
                fn = re.search(r"fn\s+(\w+)", code[attr.start():head.end()]).group(1)
                found.append(
                    f"{rel}:{line_of(keep, at)}: command `{fn}` hands its parameter `{origin[name]}` straight to std::fs / File. "
                    "On Android a picked file is a content:// URI that std::fs cannot open (os error 2). Read and write "
                    "picked files from the front end with @tauri-apps/plugin-fs (see agent/CLAUDE.md, Android export); "
                    "keep Rust to building the content.")
    return found


def check_file(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    js = path.suffix in JS_EXT
    text = path.read_text(encoding="utf-8", errors="replace")
    keep, code = scan(text, js)
    found = []

    for m in ANDROID_ONLY_PATH.finditer(keep):
        found.append(
            f"{rel}:{line_of(keep, m.start())}: absolute path {m.group(0)[1:]}... exists only on other systems; "
            "on Android it is not writable or not there. Use the save dialog for user files, or BaseDirectory "
            "/ app.path() for the app's own files (agent/CLAUDE.md, Android export).")

    folder_api = JS_FOLDER_API if js else RUST_FOLDER_API
    write_api = JS_WRITE if js else RUST_WRITE
    save_api = JS_SAVE_DIALOG if js else RUST_SAVE_DIALOG
    if write_api.search(code) and not save_api.search(code):
        for m in folder_api.finditer(code):
            found.append(
                f"{rel}:{line_of(code, m.start())}: `{m.group(0).strip()}` (download / document folder) is written to in "
                "this file. On Android that folder is the app's own Android/data/<id>/files folder, which does not exist "
                "until created, and the user cannot find it: export with the save dialog instead (agent/CLAUDE.md).")
            break  # one finding per file is enough

    if not js:
        found += check_commands(rel, keep, code)
    return found


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: android-file-check.py <project-dir>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    if not (root / "src-tauri" / "Cargo.toml").is_file():
        print("android-file-check: no Tauri project, nothing to check")
        return 0
    files = []
    for base in (root / "src", root / "src-tauri" / "src"):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
                continue
            if p.suffix in JS_EXT or p.suffix in RUST_EXT:
                files.append(p)
    findings, warnings = [], []
    for p in files:
        try:
            findings += check_file(p, root)
        except Exception as e:  # a scanner bug must not fail the user's change: warn and go on
            warnings.append(f"::warning::android-file-check: {p.relative_to(root).as_posix()} not checked ({e})")
    for w in warnings:
        print(w)
    if findings:
        print("GATE FAILED: the app's file export / save code will fail on Android (os error 2 or a missing folder).")
        print("\n".join(findings))
        return 1
    print(f"android-file-check: passed ({len(files)} source file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
