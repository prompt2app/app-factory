#!/usr/bin/env python3
"""PPT gate (app_kind=ppt, agent/PPT.md): what a run must leave behind.

Usage: verify-ppt.py <work dir>
Checks: app.json (name, slug), README.md, build.py, deck.pptx that python-pptx opens with 1–40 slides, 16:9,
every slide has some content, no text box that clearly runs off the page, and that LibreOffice renders it with the
same number of pages. Prints one line per problem (also to $RUNNER_TEMP/ppt-problems.txt); exit 1 when there is any.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

from pptx import Presentation
from pptx.util import Emu

work = sys.argv[1]
problems = []


def bad(msg):
    problems.append(msg)
    print(f"✗ {msg}")


try:
    app = json.load(open(os.path.join(work, "app.json"), encoding="utf-8"))
except (OSError, ValueError):
    app = {}
    bad("缺少 PPT 信息文件 app.json")
if not str(app.get("name") or "").strip():
    bad("PPT 没有标题（app.json 的 name）")
if not re.fullmatch(r"[a-z0-9-]{1,60}", str(app.get("slug") or "")):
    bad("app.json 的 slug 只能用小写字母、数字和 -")
for f in ("README.md", "build.py"):
    if not os.path.isfile(os.path.join(work, f)):
        bad(f"缺少 {f}")

deck = os.path.join(work, "deck.pptx")
n = 0
if not os.path.isfile(deck):
    bad("没有生成 deck.pptx")
else:
    try:
        prs = Presentation(deck)
        n = len(prs.slides)
        if n < 1:
            bad("PPT 一页都没有")
        if n > 40:
            bad(f"PPT 有 {n} 页，最多 40 页")
        w, h = prs.slide_width, prs.slide_height
        # Made on the user's template (agent/PPT.md「用户给了 PPT 模板」): its own page shape, e.g. 4:3.
        want, shape = 16 / 9, "16:9（宽 13.333 英寸、高 7.5 英寸）"
        tpl = os.path.join(os.path.dirname(deck), "assets", "template.pptx")
        if os.path.isfile(tpl):
            try:
                t = Presentation(tpl)
                if t.slide_width and t.slide_height:
                    want, shape = t.slide_width / t.slide_height, "和模板 assets/template.pptx 一样的比例"
            except Exception:
                pass
        if not w or not h or abs(w / h - want) > 0.02:
            bad("PPT 不是 " + shape)
        tol = Emu(int(0.15 * 914400))
        for i, s in enumerate(prs.slides, 1):
            if not len(s.shapes):
                bad(f"第 {i} 页是空白页")
                continue
            for sh in s.shapes:
                if sh.left is None or sh.width is None:
                    continue
                if sh.has_text_frame and sh.text_frame.text.strip():
                    if sh.left < -tol or sh.top < -tol or sh.left + sh.width > w + tol or sh.top + sh.height > h + tol:
                        bad(f"第 {i} 页有文字框超出了页面（{sh.text_frame.text.strip()[:20]}…）")
    except Exception as e:  # noqa: BLE001 - any failure to open is the finding
        bad(f"deck.pptx 打不开：{e}")

if n and not problems:
    render = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ppt-render.sh")
    out = tempfile.mkdtemp()
    r = subprocess.run(["bash", render, deck, out, "png", "320"], capture_output=True, text=True)
    pages = len([f for f in os.listdir(out) if f.startswith("slide-")])
    if r.returncode != 0:
        bad("PPT 转 PDF 失败：" + (r.stderr or r.stdout).strip()[:200])
    elif pages != n:
        bad(f"PPT 有 {n} 页，但只渲染出 {pages} 页")

if problems:
    t = os.environ.get("RUNNER_TEMP")
    if t:
        open(os.path.join(t, "ppt-problems.txt"), "w", encoding="utf-8").write("；".join(problems))
    sys.exit(1)
print(f"✓ PPT 检查通过：{n} 页")
