#!/usr/bin/env python3
"""Document gate (app_kind=doc, agent/DOC.md): what a run must leave behind.

Usage: verify-doc.py <work dir>
Checks: app.json (name, slug), README.md, build.py, output.docx that python-docx opens and that has text, CHANGES.md
when the run edited an uploaded document, and that LibreOffice renders it. Prints one line per problem (also to
$RUNNER_TEMP/doc-problems.txt); exit 1 when there is any.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

from docx import Document

work = sys.argv[1]
problems = []


def bad(msg):
    problems.append(msg)
    print(f"✗ {msg}")


try:
    app = json.load(open(os.path.join(work, "app.json"), encoding="utf-8"))
except (OSError, ValueError):
    app = {}
    bad("缺少文档信息文件 app.json")
if not str(app.get("name") or "").strip():
    bad("文档没有标题（app.json 的 name）")
if not re.fullmatch(r"[a-z0-9-]{1,60}", str(app.get("slug") or "")):
    bad("app.json 的 slug 只能用小写字母、数字和 -")
for f in ("README.md", "build.py"):
    if not os.path.isfile(os.path.join(work, f)):
        bad(f"缺少 {f}")
edited = str(app.get("mode") or "") == "edit"
if edited and not os.path.isfile(os.path.join(work, "CHANGES.md")):
    bad("修改了文档但没有写修改说明 CHANGES.md")

out = os.path.join(work, "output.docx")
chars = 0
if not os.path.isfile(out):
    bad("没有生成 output.docx")
else:
    try:
        d = Document(out)
        text = "\n".join(p.text for p in d.paragraphs)
        for t in d.tables:
            for row in t.rows:
                text += "\n".join(c.text for c in row.cells)
        chars = len(re.sub(r"\s", "", text))
        if chars < 20:
            bad("output.docx 几乎是空的")
    except Exception as e:  # noqa: BLE001 - any failure to open is the finding
        bad(f"output.docx 打不开：{e}")

if chars and not problems:
    render = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ppt-render.sh")
    tmp = tempfile.mkdtemp()
    r = subprocess.run(["bash", render, out, tmp, "png", "200", "2"], capture_output=True, text=True)
    if r.returncode != 0:
        bad("文档转 PDF 失败：" + (r.stderr or r.stdout).strip()[:200])

if problems:
    t = os.environ.get("RUNNER_TEMP")
    if t:
        open(os.path.join(t, "doc-problems.txt"), "w", encoding="utf-8").write("；".join(problems))
    sys.exit(1)
print(f"✓ 文档检查通过：{chars} 字")
