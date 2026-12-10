#!/usr/bin/env python3
"""Builds the theme kits: src/base-<group>.css + src/tokens/<id>.css -> <id>.css (web / Tauri) and <id>.uni.css (uni-app,
mini-program safe: :root -> page). Run after changing anything in src/:  python3 templates/themes/build.py"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
BAD = [(re.compile(r"(^|[}\s,])\*\s*[{,]"), "the * selector"), (re.compile(r"(^|[}\s,])(html|body)\s*[{,.:]"), "html / body selectors")]

def main():
    for tok in sorted((SRC / "tokens").glob("*.css")):
        tid = tok.stem
        group = tid.split("-")[0]
        base = (SRC / f"base-{group}.css").read_text(encoding="utf-8")
        tokens = tok.read_text(encoding="utf-8")
        head = f"/* Prompt2App 界面主题 {tid}（由 templates/themes/build.py 生成，改 src/ 后重新生成，不要直接改这个文件） */\n"
        # Tokens first (variables), then the shared components, then the theme's own rules again so they win.
        root, _, extra = tokens.partition("\n}\n")
        web = head + root + "\n}\n" + base + "\n/* ===== 主题自己的细节 ===== */\n" + extra
        for rx, what in BAD:
            if rx.search(web):
                raise SystemExit(f"{tid}: uses {what}, which does not work in a mini-program")
        (HERE / f"{tid}.css").write_text(web, encoding="utf-8")
        uni = re.sub(r":root\b", "page", web)
        (HERE / f"{tid}.uni.css").write_text(uni, encoding="utf-8")
        print(f"{tid}.css  {tid}.uni.css")

main()
