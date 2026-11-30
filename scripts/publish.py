#!/usr/bin/env python3
"""Collects the installers and source zip, publishes them as one GitHub release per job,
and reports the final state to the prompt2app Worker through scripts/callback.sh.

Runs at the end of the build-app workflow. Partial success is normal: if one platform
failed, the other installers and the source are still published and reported.

Environment:
  JOB_ID, SLUG, PLATFORMS (csv of requested platforms)
  WINDOWS_RESULT / MACOS_RESULT / ANDROID_RESULT (needs.<job>.result: success|failure|cancelled|skipped)
  GITHUB_REPOSITORY, GH_TOKEN (used by the gh CLI)
  ARTIFACT_DIR (default: artifacts, filled by actions/download-artifact)
"""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = Path(os.environ.get("ARTIFACT_DIR", "artifacts"))
OUT = Path("dist-release")
RESULT_VARS = {"windows": "WINDOWS_RESULT", "macos": "MACOS_RESULT", "android": "ANDROID_RESULT"}

# (artifact folder, file glob, friendly suffix, file kind for the Worker)
RULES = {
    "windows": [
        ("bin-windows", "*-setup.exe", "windows-x64-setup.exe", "windows-setup"),
        ("bin-windows", "*.msi", "windows-x64.msi", "windows-msi"),
    ],
    "macos": [("bin-macos", "*.dmg", "macos-universal.dmg", "macos-dmg")],
    "android": [("bin-android", "*.apk", "android.apk", "android-apk")],
}


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, **kw)


def read_meta(source_zip, slug):
    """Returns (app.json dict, version) from the source zip without extracting it."""
    with zipfile.ZipFile(source_zip) as z:
        names = z.namelist()
        app_name = next((n for n in names if n.count("/") == 1 and n.endswith("/app.json")), None)
        conf_name = next((n for n in names if n.endswith("src-tauri/tauri.conf.json") and n.count("/") == 2), None)
        if not app_name:
            raise RuntimeError("app.json missing from source.zip")
        app = json.loads(z.read(app_name).decode("utf-8"))
        version = "1.0.0"
        if conf_name:
            version = json.loads(z.read(conf_name).decode("utf-8")).get("version") or version
    return app, version


def platform_outcome(platform, result):
    if result == "skipped":
        return "skipped"
    return "ok" if result == "success" else "failed"


def collect(platform, slug, version):
    """Copies the platform's installers into OUT under friendly names."""
    found = []
    for folder, pattern, suffix, kind in RULES[platform]:
        for src in sorted((ARTIFACTS / folder).glob(pattern)):
            name = f"{slug}-{version}-{suffix}"
            shutil.copy2(src, OUT / name)
            found.append({"name": name, "kind": kind, "platform": platform, "size": src.stat().st_size})
    return found


def publish_release(job_id, slug, version, names):
    tag = f"job-{job_id}"
    repo = os.environ["GITHUB_REPOSITORY"]
    paths = [str(OUT / n) for n in names]
    exists = subprocess.run(["gh", "release", "view", tag, "--repo", repo], capture_output=True).returncode == 0
    if exists:
        run(["gh", "release", "upload", tag, *paths, "--clobber", "--repo", repo])
        return
    notes = f"{slug} {version}，由 prompt2app 自动生成。\n\n" + "\n".join(f"- {n}" for n in names)
    run([
        "gh", "release", "create", tag, *paths, "--repo", repo,
        "--title", f"{slug} {version} ({job_id[:8]})", "--notes", notes, "--latest=false",
    ])


def report(body):
    # The body goes through scripts/callback.sh so every update is signed the same way.
    subprocess.run([str(ROOT / "scripts" / "callback.sh"), json.dumps(body, ensure_ascii=False)], check=False)


def main():
    job_id = os.environ["JOB_ID"]
    slug = os.environ.get("SLUG") or "app"
    requested = [p for p in os.environ.get("PLATFORMS", "").split(",") if p in RULES]

    source = ARTIFACTS / "source" / "source.zip"
    if not source.exists():
        report({"status": "failed", "message": "源码包没有生成成功"})
        return 1
    app, version = read_meta(source, slug)
    slug = "".join(c for c in (app.get("slug") or slug).lower() if c.isalnum() or c == "-")[:60] or slug

    OUT.mkdir(exist_ok=True)
    shutil.copy2(source, OUT / f"{slug}-{version}-source.zip")
    files = [{"name": f"{slug}-{version}-source.zip", "kind": "source-zip", "platform": "", "size": source.stat().st_size}]

    platform_status = {}
    for platform in ("windows", "macos", "android"):
        if platform not in requested:
            continue
        outcome = platform_outcome(platform, os.environ.get(RESULT_VARS[platform], "failure"))
        found = collect(platform, slug, version) if outcome == "ok" else []
        if outcome == "ok" and not found:
            outcome = "failed"  # the job passed but produced no installer
        platform_status[platform] = outcome
        files.extend(found)

    try:
        publish_release(job_id, slug, version, [f["name"] for f in files])
    except (subprocess.CalledProcessError, OSError) as err:
        report({"status": "failed", "message": f"发布到 GitHub Release 失败：{err}"})
        return 1

    failed = [p for p, s in platform_status.items() if s == "failed"]
    message = ""
    if failed:
        message = "以下平台的安装包没有编译成功：" + "、".join(failed) + "。其余安装包和源码可以正常下载。"
    # Per-platform states travel inside the done callback: the Worker ignores updates after done.
    report({
        "status": "done",
        "message": message,
        "platform_states": platform_status,
        "app": app,
        "files": files,
        "version": version,
    })
    print(json.dumps({"release": f"job-{job_id}", "files": [f["name"] for f in files], "platforms": platform_status}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
