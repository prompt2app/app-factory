#!/usr/bin/env python3
"""AI生剧 (app_kind=video): keeps only the drama's own material, in checked formats, before the workspace becomes
the public source zip. Runs after scripts/leak-check.py, which reads text only: anything compressed or encoded
inside a picture or clip would pass it, so here every kept file is a picture or clip in a known format with the
places that can carry other data stripped.

Usage:
  video-clean.py tree <work>     clean the workspace in place
  video-clean.py file <file>     clean one published file (final.mp4, poster.jpg): .mp4 re-muxed, pictures as below;
                                 an unusable file is deleted and the exit code is 1
  video-clean.py png <file.png>  strip one PNG (scripts/gen-image.sh uses it on every new picture, so a picture
                                 the tree clean meets later is already clean and keeps its bytes)

Kept:
  top level      app.json, README.md, REQUEST.md, script.md, storyboard.json (regular files)
  characters/    *.png, *.jpg, *.jpeg, *.webp
  keyframes/     the same
  people/        the same (AI宣传片: the AI-made presenter pictures a revise reuses)
  refs/          the same: the uploads the AI used (a revise reuses them), only the folder's own files; refs/private/
                 (photos of real people) and every other sub-folder is deleted. scripts/video-refs.py runs first and
                 keeps only unchanged copies of uploads that are not marked 「真人」.
  clips/         shot-<id>.mp4 that ffprobe reads as video (re-muxed: video + audio only, no metadata),
                 manifest.json and failed.json (parsed and written again in their known shape)
Everything else, sub-folders and links included, is deleted.
PNG: only the chunks that describe the picture are kept (no text, compressed text, ICC profile, unknown or private
chunks, nothing after IEND), and the pixel data must decompress to exactly the picture's size; a clean PNG keeps
its bytes (scripts of the rules pack key AI clips on the keyframe's hash). JPEG / WebP are encoded again without
metadata. Only file names are printed.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

TOP = {"app.json", "README.md", "REQUEST.md", "script.md", "storyboard.json"}
PICTURE_DIRS = ("characters", "keyframes", "refs", "people")  # sub-folders (refs/private) are removed; people/: AI宣传片
PICTURE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
SAFE_CHUNKS = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"sBIT", b"bKGD"}
SAFE_MAX = 1024  # bytes of any kept chunk other than IDAT
PNG_SIG = b"\x89PNG\r\n\x1a\n"
MAX_SIDE = 8192
CLIP_RE = re.compile(r"^shot-[0-9]{1,3}[a-z]?\.mp4$")
SHOT_RE = re.compile(r"^[0-9]{1,3}[a-z]?$")
JSON_MAX = 256 * 1024
REASON_MAX = 300
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


class Bad(Exception):
    pass


def png_chunks(data):
    if data[:8] != PNG_SIG:
        raise Bad("not a PNG")
    pos, out = 8, []
    while True:
        if pos + 12 > len(data):
            raise Bad("cut off")
        n, = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        if len(body) != n or pos + 12 + n > len(data):
            raise Bad("cut off")
        crc, = struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])
        if zlib.crc32(typ + body) & 0xFFFFFFFF != crc:
            raise Bad("bad CRC")
        out.append((typ, body, data[pos:pos + 12 + n]))
        pos += 12 + n
        if typ == b"IEND":
            return out, pos


def expected_raw(ihdr):
    w, h, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", ihdr)
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE) or ctype not in CHANNELS or depth not in (1, 2, 4, 8, 16):
        raise Bad("bad header")
    bits = CHANNELS[ctype] * depth
    if not interlace:
        return h * (1 + (w * bits + 7) // 8)
    total = 0
    for xs, ys, xstep, ystep in ADAM7:
        pw, ph = (w - xs + xstep - 1) // xstep, (h - ys + ystep - 1) // ystep
        if pw > 0 and ph > 0:
            total += ph * (1 + (pw * bits + 7) // 8)
    return total


def strip_png(data):
    """Returns the PNG with only the safe chunks, or raises Bad when its pixel data is not exactly the picture."""
    chunks, _end = png_chunks(data)
    if not chunks or chunks[0][0] != b"IHDR" or len(chunks[0][1]) != 13:
        raise Bad("no header")
    want = expected_raw(chunks[0][1])
    idat = b"".join(body for typ, body, _ in chunks if typ == b"IDAT")
    d = zlib.decompressobj()
    try:
        raw = d.decompress(idat, want + 1)
    except zlib.error:
        raise Bad("bad pixel data") from None
    if len(raw) != want or not d.eof or d.unused_data or d.unconsumed_tail:
        raise Bad("pixel data is not the picture")
    kept = [whole for typ, body, whole in chunks
            if typ in SAFE_CHUNKS and (typ == b"IDAT" or len(body) <= SAFE_MAX)]
    return PNG_SIG + b"".join(kept)


def reencode(path, fmt):
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im.load()
        if max(im.size) > MAX_SIDE:
            raise Bad("too large")
        # Turn it upright first: the EXIF orientation tag is dropped below, and a phone photo would end up on its side.
        im = ImageOps.exif_transpose(im)
        if fmt == "JPEG":
            im = im.convert("RGB")
        elif im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            im = im.convert("RGBA")
        else:
            im = im.copy()
        im.info = {}  # Pillow would otherwise write the source's ICC profile / EXIF / XMP back
        tmp = path.with_name(path.name + ".tmp")
        kw = {"quality": 92} if fmt in ("JPEG", "WEBP") else {}
        im.save(tmp, fmt, **kw)  # no exif / icc_profile / pnginfo passed: none is written
    os.replace(tmp, path)


def clean_png(path):
    """Returns a note when the file changed, None when it was already clean; raises Bad when it is unusable."""
    data = path.read_bytes()
    try:
        out = strip_png(data)
    except Bad:
        reencode(path, "PNG")  # something odd in the pixel data: a fresh encode of what it shows
        out = strip_png(path.read_bytes())
        path.write_bytes(out)
        return "encoded again"
    if out != data:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(out)
        os.replace(tmp, path)
        return "stripped"
    return None


def clean_picture(path):
    ext = path.suffix.lower()
    if ext == ".png":
        return clean_png(path)
    reencode(path, "JPEG" if ext in (".jpg", ".jpeg") else "WEBP")
    return "encoded again"


def clean_clip(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=120).stdout
        kinds = [s.get("codec_type") for s in json.loads(out or "{}").get("streams") or []]
    except (subprocess.SubprocessError, OSError, ValueError):
        raise Bad("unreadable") from None
    if "video" not in kinds:
        raise Bad("no video")
    tmp = path.with_name("_clean-" + path.name)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                        "-dn", "-sn", "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, timeout=300)
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise Bad("cannot re-mux")
    os.replace(tmp, path)
    return "re-muxed"


def short(v, n=REASON_MAX):
    return str(v)[:n]


def clean_json(path):
    if path.stat().st_size > JSON_MAX:
        raise Bad("too large")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Bad("not JSON") from None
    if path.name == "manifest.json":
        if not isinstance(data, dict):
            raise Bad("bad shape")
        out = {}
        for sid, v in list(data.items())[:200]:
            if SHOT_RE.match(str(sid)) and isinstance(v, dict) and re.fullmatch(r"[0-9a-f]{8,64}", str(v.get("key", ""))):
                e = {"key": str(v["key"])}
                for k in ("seconds", "at"):
                    if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool):
                        e[k] = v[k]
                out[str(sid)] = e
    else:  # failed.json
        if not isinstance(data, list):
            raise Bad("bad shape")
        out = [{"shot": str(x.get("shot")), "reason": short(x.get("reason") or "")}
               for x in data[:200] if isinstance(x, dict) and SHOT_RE.match(str(x.get("shot")))]
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return None


def remove(p, rel, why):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()
    print(f"clean: removed {rel} ({why})")


def clean_tree(work):
    work = Path(work)
    for p in sorted(work.iterdir()):
        name = p.name
        if p.is_symlink():
            remove(p, name, "link")
        elif name in TOP and p.is_file():
            continue
        elif name in PICTURE_DIRS + ("clips",) and p.is_dir():
            continue
        else:
            remove(p, name, "not part of the drama")
    priv = work / "refs" / "private"  # photos of real people: never public (the loop below drops it too)
    if (work / "refs").is_dir() and (priv.exists() or priv.is_symlink()):
        remove(priv, "refs/private", "private")
    for folder in PICTURE_DIRS + ("clips",):
        d = work / folder
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            rel = f"{folder}/{p.name}"
            if p.is_symlink() or not p.is_file():
                remove(p, rel, "not a file")
                continue
            try:
                if folder == "clips":
                    if CLIP_RE.match(p.name):
                        note = clean_clip(p)
                    elif p.name in ("manifest.json", "failed.json"):
                        note = clean_json(p)
                    else:
                        remove(p, rel, "not a clip")
                        continue
                elif p.suffix.lower() in PICTURE_EXT:
                    note = clean_picture(p)
                else:
                    remove(p, rel, "not a picture")
                    continue
            except Exception as err:  # noqa: BLE001 - anything unreadable goes
                p.unlink(missing_ok=True)
                p.with_name(p.name + ".tmp").unlink(missing_ok=True)
                print(f"clean: removed {rel} ({err if isinstance(err, Bad) else type(err).__name__})")
                continue
            if note:
                print(f"clean: {rel} {note}")
    return 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "tree" and Path(sys.argv[2]).is_dir():
        return clean_tree(sys.argv[2])
    if len(sys.argv) == 3 and sys.argv[1] == "file" and Path(sys.argv[2]).is_file():
        p = Path(sys.argv[2])
        try:
            note = clean_clip(p) if p.suffix.lower() == ".mp4" else clean_picture(p) if p.suffix.lower() in PICTURE_EXT else None
            if note is None and p.suffix.lower() not in PICTURE_EXT:
                raise Bad("unknown type")
        except Exception as err:  # noqa: BLE001
            p.unlink(missing_ok=True)
            print(f"clean: removed {p.name} ({err if isinstance(err, Bad) else type(err).__name__})")
            return 1
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "png" and Path(sys.argv[2]).is_file():
        try:
            clean_png(Path(sys.argv[2]))
        except Exception as err:  # noqa: BLE001 - the picture stays as it is; the tree clean decides later
            print(f"png clean skipped: {type(err).__name__}", file=sys.stderr)
        return 0
    print("usage: video-clean.py tree <work> | png <file.png>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
