#!/usr/bin/env python3
"""零代码模式 gate: what a 敲敲云 run must leave behind (agent/NOCODE.md).

Usage: verify-nocode.py <work dir>     Env: QQY_API, QQY_TOKEN, QQY_TENANT_ID, QQY_APP_ID (set when changing an app)

Checks: app.json (name, slug, qqy_app_id), README.md, qqy/replay.sh (bash syntax, builds with --create-app, no
token / absolute path / server ids in it), and that the app exists in the user's own 组织 with at least one 工作表.
Prints one line per problem; exit 1 when there is any.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

work = sys.argv[1]
problems = []


def bad(msg):
    problems.append(msg)
    print(f"✗ {msg}")


try:
    app = json.load(open(os.path.join(work, "app.json"), encoding="utf-8"))
except (OSError, ValueError) as e:
    app = {}
    bad("缺少系统信息文件 app.json")
app_id = str(app.get("qqy_app_id") or "")
if not re.fullmatch(r"[0-9]{1,30}", app_id):
    bad("没有记录敲敲云应用 ID（app.json 的 qqy_app_id）")
if not str(app.get("name") or "").strip():
    bad("系统没有名字（app.json 的 name）")
if not re.fullmatch(r"[a-z0-9-]{1,60}", str(app.get("slug") or "")):
    bad("app.json 的 slug 只能用小写字母、数字和 -")
want = os.environ.get("QQY_APP_ID") or ""
if want and app_id and app_id != want:
    bad(f"这次应该修改应用 {want}，但记录的是 {app_id}")

if not os.path.isfile(os.path.join(work, "README.md")):
    bad("缺少系统说明 README.md")

replay = os.path.join(work, "qqy", "replay.sh")
if not os.path.isfile(replay):
    bad("缺少重建脚本 qqy/replay.sh（导出部署包要用）")
else:
    text = open(replay, encoding="utf-8").read()
    if subprocess.run(["bash", "-n", replay], capture_output=True).returncode != 0:
        bad("重建脚本 qqy/replay.sh 有语法错误")
    if "--create-app" not in text:
        bad("重建脚本 qqy/replay.sh 没有创建应用（build_app.py --create-app）")
    token = os.environ.get("QQY_TOKEN") or ""
    if (token and token in text) or re.search(r"eyJ[A-Za-z0-9_-]{10,}\.", text):
        bad("重建脚本里写进了 token")
    if re.search(r"(^|[\s\"'=])/(home|tmp|Users|root|runner)/", text):
        bad("重建脚本用了绝对路径")
    if app_id and app_id in text:
        bad("重建脚本写死了这台服务器上的应用 ID（应从 app.json 读 APP_ID）")

if app_id and os.environ.get("QQY_API") and os.environ.get("QQY_TOKEN"):
    def get(path):
        req = urllib.request.Request(os.environ["QQY_API"] + path, headers={"User-Agent": "p2a-nocode/1.0",
            "X-Access-Token": os.environ["QQY_TOKEN"], "X-Tenant-Id": os.environ.get("QQY_TENANT_ID", ""), "X-Low-App-ID": app_id})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    try:
        r = get(f"/online/lowApp/queryById?id={app_id}")
        res = r.get("result") or {}
        if not r.get("success") or not res:
            bad(f"敲敲云里找不到应用 {app_id}")
        elif str(res.get("tenantId")) != os.environ.get("QQY_TENANT_ID"):
            bad(f"应用 {app_id} 不在用户自己的组织里")
        else:
            m = get(f"/online/lowAppMenu/queryMenus?appId={app_id}")
            menus = ((m.get("result") or {}).get("menuList") or []) if isinstance(m.get("result"), dict) else []
            forms = [x for x in menus if x.get("type") == "form"]
            boards = [x for x in menus if x.get("type") == "drag"]
            if not m.get("success"):
                bad(f"读不到应用 {app_id} 的菜单：{m.get('message')}")
            elif not forms:
                bad(f"应用「{res.get('appName')}」里还没有工作表")
            print(f"✓ 应用「{res.get('appName')}」：工作表 {len(forms)} 张，看板 {len(boards)} 个")
    except Exception as e:  # network trouble is reported, not fatal for the gate's own logic
        bad(f"连不上敲敲云，没法检查应用：{e}")

if problems:
    print(f"共 {len(problems)} 个问题")
    if os.environ.get("RUNNER_TEMP"):
        with open(os.path.join(os.environ["RUNNER_TEMP"], "nocode-problems.txt"), "w", encoding="utf-8") as f:
            f.write("；".join(problems))
    sys.exit(1)
print("✓ 检查通过")
