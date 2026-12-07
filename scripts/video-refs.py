#!/usr/bin/env python3
"""AI生剧 (app_kind=video): keeps the user's photos of real people out of everything public (source zip, bin-video).

The user's uploads arrive as work/ref-<n>.<ext> (scripts/fetch-images.sh). The Worker lists them in the request
(「上传的素材（用户标注）」), one line each, and marks a photo of a real person with its fixed 「（真人照片，…）」, e.g.
  - ref-2.png：角色「小林」（真人照片，用户已确认本人或已获授权）
On those lines only that marker counts (they end with the user's note); any other line naming ref-N counts when it
says 「真人」 at all.
The AI keeps the uploads it used in refs/ (so a revise can reuse them), a real person's photo in refs/private/.
A revise does not get refs/private/ back: the Worker attaches the parent's uploads again.

Usage:
  video-refs.py scan <work> <request-file>
      Before the AI runs. Prints step outputs (key=value lines):
        real_sha   sha256 of each upload marked 「真人」
        real_hash  64-bit difference hashes of those photos (whole, and centre crops at 16:9 and 9:16), to find
                   resized / re-encoded / cropped copies
        ok_sha     sha256 of the other picture uploads and of the pictures already in refs/ (a revise: the parent's,
                   already public)
  video-refs.py prune <work>
      Before packaging, with REAL_SHA / REAL_HASH / OK_SHA from scan in the environment. Deletes refs/private/ and
      every other folder or link in refs/; in refs/ keeps only unchanged copies of uploads that are not marked
      「真人」 (ok_sha); in characters/, keyframes/ and refs/ deletes pictures that are, or look like, a 「真人」 photo.
  video-refs.py files <file-or-dir>...
      The same picture test for published files (bin-video/*.jpg): a match is deleted.
Only file names are printed. The step outputs are taken before the AI runs, so it cannot change them.
"""
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

PICTURE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
# The Worker's own marker (prompt2app-site src/video.js refText). Its lines end with the user's note, so on them only
# this counts: a note like 「真人实拍风格」 must not make a scene or style upload a real person.
WORKER_MARK = re.compile(r"（真人照片，(?:用户已确认本人或已获授权|不得公开，不得原样用作画面)）")
# Any other line that names ref-N (the user's own words) is taken the careful way.
REAL_MARK = re.compile(r"真人|real[ -]person|実在の人物", re.I)
KEPT_DIRS = ("characters", "keyframes", "refs")  # scripts/video-clean.py PICTURE_DIRS
NEAR = 10  # max differing bits of 64: unrelated pictures differ in about 32
MAX_HASHES = 96  # 12 uploads (MAX_VIDEO_FILES) x 3 crops x 2 orientations = 72


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def dhash(im):
    g = im.convert("L").resize((9, 8))
    px = g.tobytes()  # one byte per pixel (mode L), row by row
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (px[y * 9 + x] > px[y * 9 + x + 1])
    return bits


def centre_crop(im, aspect):
    w, h = im.size
    if w / h > aspect:
        nw = max(1, int(h * aspect))
        return im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    nh = max(1, int(w / aspect))
    return im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))


def picture_hashes(path, crops=False):
    """dHash of the picture as stored; with crops, also of its 16:9 and 9:16 centre crops, and all three again for
    the picture turned upright by its EXIF orientation (assemble.py still/ref turn it upright before using it)."""
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 80_000_000
    with Image.open(path) as im:
        im.seek(0)
        views = [im.convert("RGB")]
        if crops:
            try:
                upright = ImageOps.exif_transpose(im)
            except Exception:  # noqa: BLE001 - a broken EXIF block: the raw grid is still hashed
                upright = None
            if upright is not None and upright is not im:
                upright = upright.convert("RGB")
                if upright.size != views[0].size or upright.tobytes() != views[0].tobytes():
                    views.append(upright)
        out = []
        for v in views:
            out.append(dhash(v))
            if crops:
                out += [dhash(centre_crop(v, 16 / 9)), dhash(centre_crop(v, 9 / 16))]
    return out


def is_picture(p):
    return p.suffix.lower() in PICTURE_EXT


def uploads(work):
    for p in sorted(Path(work).iterdir()):
        m = re.fullmatch(r"ref-([0-9]{1,2})\.([a-z]+)", p.name)
        if m and p.is_file() and not p.is_symlink():
            yield int(m.group(1)), p


def scan(work, request_file):
    try:
        text = Path(request_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    lines = text.splitlines()
    real_sha, real_hash, ok_sha = [], [], []
    for n, p in uploads(work):
        name = re.compile(rf"(?<![\w-])ref-{n}\.[A-Za-z]+")
        worker_line = re.compile(rf"\s*-\s*ref-{n}\.[A-Za-z]+：")
        real = any(
            (WORKER_MARK if worker_line.match(line) else REAL_MARK).search(line)
            for line in lines
            if name.search(line)
        )
        s = sha(p)
        if real:
            real_sha.append(s)
            try:
                real_hash += [f"{h:016x}" for h in picture_hashes(p, crops=True)]
            except Exception:  # noqa: BLE001 - unreadable: the sha256 still matches unchanged copies
                pass
        elif is_picture(p):
            ok_sha.append(s)
    refs = Path(work) / "refs"
    if refs.is_dir() and not refs.is_symlink():
        ok_sha += [sha(p) for p in sorted(refs.iterdir()) if p.is_file() and not p.is_symlink() and is_picture(p)]
    ok_sha = [s for s in dict.fromkeys(ok_sha) if s not in real_sha]
    print("real_sha=" + " ".join(real_sha))
    print("real_hash=" + " ".join(real_hash[:MAX_HASHES]))
    print("ok_sha=" + " ".join(ok_sha))
    print(f"refs: {len(real_sha)} real-person photo(s), {len(ok_sha)} other picture(s)", file=sys.stderr)
    return 0


def env_set(name, pattern):
    return {v for v in os.environ.get(name, "").split() if re.fullmatch(pattern, v)}


class Real:
    def __init__(self):
        self.sha = env_set("REAL_SHA", r"[0-9a-f]{64}")
        self.hashes = [int(v, 16) for v in env_set("REAL_HASH", r"[0-9a-f]{16}")]

    def __bool__(self):
        return bool(self.sha or self.hashes)

    def matches(self, path):
        """True when the file is a 「真人」 upload or a picture that looks like one."""
        if self.sha and sha(path) in self.sha:
            return True
        if not self.hashes or not is_picture(path):
            return False
        try:
            mine = picture_hashes(path)[0]
        except Exception:  # noqa: BLE001 - not readable as a picture: scripts/video-clean.py drops it later
            return False
        return any(bin(mine ^ h).count("1") <= NEAR for h in self.hashes)


def remove(p, rel, why):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()
    print(f"refs: removed {rel} ({why})")


def prune(work):
    work = Path(work)
    real = Real()
    ok = env_set("OK_SHA", r"[0-9a-f]{64}") - real.sha
    refs = work / "refs"
    if refs.is_symlink() or (refs.exists() and not refs.is_dir()):
        remove(refs, "refs", "not a folder")
    elif refs.is_dir():
        for p in sorted(refs.iterdir()):
            rel = f"refs/{p.name}"
            if p.is_symlink() or not p.is_file():
                remove(p, rel, "private" if p.name == "private" else "not a file")
            elif not is_picture(p) or sha(p) not in ok:
                remove(p, rel, "not an unchanged upload")
        if not any(refs.iterdir()):
            refs.rmdir()
    if real:
        # Only the folders scripts/video-clean.py keeps (flat: it drops sub-folders); what is published from the
        # rest (out/poster.jpg) goes through "files".
        for folder in KEPT_DIRS:
            d = work / folder
            if not d.is_dir() or d.is_symlink():
                continue
            for p in sorted(d.iterdir()):
                if is_picture(p) and not p.is_symlink() and p.is_file() and real.matches(p):
                    remove(p, f"{folder}/{p.name}", "real-person photo")
    return 0


def files(args):
    real = Real()
    if not real:
        return 0
    for a in args:
        a = Path(a)
        for p in (sorted(a.iterdir()) if a.is_dir() else [a]):
            if p.is_file() and not p.is_symlink() and real.matches(p):
                remove(p, p.name, "real-person photo")
    return 0


def main():
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "scan" and Path(a[1]).is_dir():
        return scan(a[1], a[2])
    if len(a) == 2 and a[0] == "prune" and Path(a[1]).is_dir():
        return prune(a[1])
    if len(a) >= 2 and a[0] == "files":
        return files(a[1:])
    print("usage: video-refs.py scan <work> <request> | prune <work> | files <path>...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
