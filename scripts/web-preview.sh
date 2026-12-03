#!/usr/bin/env bash
# Online web preview of a Tauri app (windows / macos / android apps have no uni-app H5 site): its Vite front end
# built for the browser, so the /app/ page can show the app in its right-hand preview pane like an H5 site.
# Used by build-app.yml (job webpreview) and scripts/session.py (dev session rounds).
#
#   web-preview.sh <project dir, dependencies installed> <slug> <absolute path of the zip to write>
#
# The zip holds <slug>-web/ (the site, with index.html) and README.txt, the layout src/sites.js unpacks.
# Exit 3: not a Vite project (nothing to preview, not an error); other non-zero: the build failed.
set -euo pipefail
dir=$1 slug=$2 out=$3
cd "$dir"
[ -f package.json ] || { echo "web-preview: no package.json in $dir"; exit 3; }
[ -x node_modules/.bin/vite ] || { echo "web-preview: not a Vite project (node_modules/.bin/vite missing)"; exit 3; }

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
site="$stage/$slug-web"
# --base ./ : relative asset paths, because the preview is served under /p/<job id>/, not at the domain root.
# Only the bundle (no type-check): the installers' own build checks the types.
CI=1 node_modules/.bin/vite build --base ./ --outDir "$site" --emptyOutDir --logLevel warn
test -f "$site/index.html"
printf '%s\n' "这是应用界面的网页预览版，用来在浏览器里看效果。" \
  "用到电脑或手机系统功能的地方（文件、通知、托盘等）在网页里可能用不了，完整功能请安装对应平台的安装包。" > "$stage/README.txt"
rm -f "$out"
(cd "$stage" && zip -qr -X "$out" . -x '*/.DS_Store')
echo "web-preview: $(du -h "$out" | cut -f1) $out"
