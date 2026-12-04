#!/usr/bin/env bash
# Online web preview of a WeChat mini-program (uni-app project, user did not ask for the H5 website): the same uni-app
# source built for H5, so the /app/ page can show it in its right-hand preview pane. File kind "web-preview": only for
# the preview, never listed for download or deployed as a website.
# Used by build-app.yml (job web, weixin without h5 / desktop) and scripts/session.py (dev session rounds).
#
#   uniapp-preview.sh <uniapp dir, dependencies installed> <slug> <absolute path of the zip to write>
#
# The zip holds <slug>-web/ (the site, with index.html) and README.txt, the layout src/sites.js unpacks.
# Exit 3: no uni-app project (nothing to preview, not an error); other non-zero: the build failed.
set -euo pipefail
dir=$1 slug=$2 out=$3
cd "$dir"
[ -f package.json ] && grep -q '"build:h5"' package.json || { echo "uniapp-preview: no uni-app project in $dir"; exit 3; }

rm -rf dist/build/h5
CI=1 npm run build:h5
test -f dist/build/h5/index.html

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp -R dist/build/h5 "$stage/$slug-web"
printf '%s\n' "这是小程序界面的网页预览版，用来在浏览器里看效果。" \
  "用到微信能力的地方（登录、支付、扫码等）在网页里可能用不了，完整功能请用微信开发者工具打开小程序包。" > "$stage/README.txt"
rm -f "$out"
(cd "$stage" && zip -qr -X "$out" . -x '*/.DS_Store')
echo "uniapp-preview: $(du -h "$out" | cut -f1) $out"
