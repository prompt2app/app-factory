#!/usr/bin/env python3
"""打包设置: applies what the user set in the 打包 dialog to a Tauri source zip, without AI.

Usage:  apply-pack-config.py <source.zip> <slug> <config.json> [<icon image>]

config.json: {"name": "...", "icon": true}   (each key optional)
  name  the app's display name: tauri.conf.json productName (installer, window list, Android launcher label) and
        app.json name (what the site shows).
  icon  the picture becomes app-icon.png and every icon is generated from it (`tauri icon`). An opaque picture is
        an edge-to-edge icon: the Android adaptive foreground is made full bleed here as well (tauri icon would
        shrink it into the middle and leave a ring of plain background colour on the launcher), and the
        adaptive background colour is taken from the picture's border. A picture with transparency keeps the
        tauri icon layout on a white background.

The zip is rewritten in place (same top folder). Prints one line per change; exits non-zero when nothing could
be applied, so the pack stops instead of shipping the old icon/name the user asked to change.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageStat

ICON = 1024
# Android adaptive icon foreground sizes (108 dp at mdpi .. xxxhdpi).
FOREGROUND = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}


def square_icon(path):
    """The picture centre-cropped to a square, ICON px. Returns (image, opaque)."""
    im = ImageOps.exif_transpose(Image.open(path))
    im = im.convert("RGBA")
    w, h = im.size
    side = min(w, h)
    im = im.crop(((w - side) // 2, (h - side) // 2, (w - side) // 2 + side, (h - side) // 2 + side))
    im = im.resize((ICON, ICON), Image.LANCZOS)
    opaque = im.getchannel("A").getextrema()[0] >= 250
    return (im.convert("RGB") if opaque else im), opaque


def border_colour(im):
    """Average colour of the outer 4 % of an opaque icon, as #RRGGBB."""
    s = im.width
    b = max(1, s // 25)
    mask = Image.new("L", im.size, 255)
    ImageDraw.Draw(mask).rectangle([b, b, s - 1 - b, s - 1 - b], fill=0)
    r, g, bl = (int(round(c)) for c in ImageStat.Stat(im.convert("RGB"), mask).mean[:3])
    return f"#{r:02X}{g:02X}{bl:02X}"


def full_bleed_foreground(icon, size):
    """Adaptive foreground: the launcher shows the middle 72 of 108 dp. The icon fills slightly more than that
    (no ring of background colour under any mask shape); the outer band is a blurred extension of it."""
    canvas = icon.resize((size, size), Image.LANCZOS).filter(ImageFilter.GaussianBlur(max(2, size // 24)))
    inner = round(size * 300 / 432)
    fg = icon.resize((inner, inner), Image.LANCZOS)
    mask = Image.new("L", (inner, inner), 0)
    d = ImageDraw.Draw(mask)
    feather = max(2, inner // 30)
    for i in range(feather):
        d.rectangle([i, i, inner - 1 - i, inner - 1 - i], outline=int(255 * (i + 1) / feather))
    d.rectangle([feather, feather, inner - 1 - feather, inner - 1 - feather], fill=255)
    off = (size - inner) // 2
    canvas.paste(fg, (off, off), mask)
    return canvas


def tauri_cli_spec(root):
    """npx package spec matching the project's @tauri-apps/cli major (2 when unknown)."""
    try:
        pkg = json.load(open(os.path.join(root, "package.json"), encoding="utf-8"))
        v = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}.get("@tauri-apps/cli", "")
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", v)
        if m:
            return f"@tauri-apps/cli@{m.group(0)}"
    except (OSError, ValueError):
        pass
    return "@tauri-apps/cli@2"


def apply_icon(root, picture):
    if not os.path.isfile(os.path.join(root, "src-tauri", "tauri.conf.json")):
        print("icon: not a Tauri project (no src-tauri/tauri.conf.json), skipped")
        return False
    icon, opaque = square_icon(picture)
    icon.save(os.path.join(root, "app-icon.png"), optimize=True)
    subprocess.run(["npx", "--yes", tauri_cli_spec(root), "icon", "app-icon.png"], cwd=root, check=True,
                   stdout=subprocess.DEVNULL)
    android = os.path.join(root, "src-tauri", "icons", "android")
    if os.path.isdir(android):
        colour = "#FFFFFF"
        if opaque:
            colour = border_colour(icon)
            for density, size in FOREGROUND.items():
                d = os.path.join(android, f"mipmap-{density}")
                if os.path.isdir(d):
                    full_bleed_foreground(icon, size).save(os.path.join(d, "ic_launcher_foreground.png"), optimize=True)
        values = os.path.join(android, "values")
        os.makedirs(values, exist_ok=True)
        with open(os.path.join(values, "ic_launcher_background.xml"), "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
                    f'  <color name="ic_launcher_background">{colour}</color>\n</resources>\n')
    print(f"icon: app-icon.png and all icons regenerated ({'edge to edge' if opaque else 'transparent, white background'})")
    return True


def set_json_key(path, key, value):
    """Sets one top-level string key, keeping the rest of the file as it is (indent and order)."""
    text = open(path, encoding="utf-8").read()
    data = json.loads(text)
    data[key] = value
    indent = 2
    m = re.search(r'\n([ \t]+)"', text)
    if m:
        indent = m.group(1) if "\t" in m.group(1) else len(m.group(1))
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=indent) + ("\n" if text.endswith("\n") else ""))


def apply_name(root, name):
    done = False
    conf = os.path.join(root, "src-tauri", "tauri.conf.json")
    if os.path.isfile(conf):
        set_json_key(conf, "productName", name)
        done = True
    appjson = os.path.join(root, "app.json")
    if os.path.isfile(appjson):
        set_json_key(appjson, "name", name)
        done = True
    print(f"name: {name}" if done else "name: no tauri.conf.json or app.json, skipped")
    return done


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    zip_path, slug, cfg_path = sys.argv[1:4]
    picture = sys.argv[4] if len(sys.argv) > 4 else ""
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    name = str(cfg.get("name") or "").strip()
    if name and (len(name) > 30 or re.search(r"[\x00-\x1f<>\"\\]", name)):
        print("::error::app name rejected")
        return 1
    want_icon = bool(cfg.get("icon"))
    if want_icon and not (picture and os.path.isfile(picture)):
        print("::error::icon requested but the picture was not downloaded")
        return 1

    if not name and not want_icon:
        print("nothing to apply")
        return 0
    work = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(zip_path) as z:
            for n in z.namelist():
                if n.startswith("/") or ".." in n.split("/"):
                    print("::error::unsafe path in source.zip")
                    return 1
            z.extractall(work)
        root = os.path.join(work, slug)
        changed = []
        if name and apply_name(root, name):
            changed.append("name")
        if want_icon and apply_icon(root, picture):
            changed.append("icon")
        if (name and "name" not in changed) or (want_icon and "icon" not in changed):
            print("::error::could not apply every setting")
            return 1
        out = zip_path + ".new"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for dirpath, _, files in os.walk(root):
                for f in sorted(files):
                    full = os.path.join(dirpath, f)
                    z.write(full, os.path.relpath(full, work))
        os.replace(out, zip_path)
        print("applied: " + ", ".join(changed))
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
