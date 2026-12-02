#!/usr/bin/env bash
# Renders a .pptx / .docx (any office file LibreOffice opens) to a PDF and one image per page (LibreOffice + poppler).
#
# Usage:  scripts/ppt-render.sh <deck.pptx|doc.docx> <out dir> [png|jpg] [width px] [max pages]
#   <out dir>/deck.pdf, <out dir>/slide-01.<ext>, slide-02.<ext>, ... (old slide images in <out dir> are removed)
# The agent uses PNG (default, 1280 wide) to look at its slides; publish uses JPG for the page's preview.
set -euo pipefail

deck="${1:?usage: ppt-render.sh <deck.pptx> <out dir> [png|jpg] [width]}"
out="${2:?usage: ppt-render.sh <deck.pptx> <out dir> [png|jpg] [width]}"
fmt="${3:-png}"
width="${4:-1280}"
maxp="${5:-}"; lim=(); [ -n "$maxp" ] && lim=(-l "$maxp")
[ -f "$deck" ] || { echo "no such file: $deck" >&2; exit 1; }
mkdir -p "$out"
rm -f "$out"/slide-*.png "$out"/slide-*.jpg "$out/deck.pdf"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
ext="${deck##*.}"
cp "$deck" "$tmp/deck.$ext"
# A private profile: a second soffice (or a crashed one) must not block this one.
timeout 180 soffice -env:UserInstallation="file://$tmp/profile" --headless --convert-to pdf --outdir "$tmp" "$tmp/deck.$ext" >/dev/null 2>&1 || true
[ -s "$tmp/deck.pdf" ] || { echo "LibreOffice could not convert $deck to PDF" >&2; exit 1; }
cp "$tmp/deck.pdf" "$out/deck.pdf"

if [ "$fmt" = "jpg" ]; then
  pdftoppm "${lim[@]}" -jpeg -jpegopt quality=82 -scale-to-x "$width" -scale-to-y -1 "$tmp/deck.pdf" "$tmp/s"
else
  pdftoppm "${lim[@]}" -png -scale-to-x "$width" -scale-to-y -1 "$tmp/deck.pdf" "$tmp/s"
fi
# pdftoppm numbers s-1 / s-01 / s-001 depending on the page count: rename to slide-NN.
n=0
for f in $(ls "$tmp"/s-*."${fmt/jpg/jpg}" 2>/dev/null | sort -t- -k2 -n); do
  n=$((n + 1))
  cp "$f" "$out/$(printf 'slide-%02d.%s' "$n" "$fmt")"
done
echo "rendered $n slides to $out ($fmt, ${width}px wide) + deck.pdf"
