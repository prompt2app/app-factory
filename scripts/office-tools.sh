#!/usr/bin/env bash
# Install the office tools of the ppt / doc jobs (LibreOffice, CJK fonts, poppler, pandoc…): the packages are the
# arguments. The .debs live in $APT_DEBS, which the workflow restores and saves with actions/cache, so a run
# normally downloads next to nothing.
#
# The runner's mirror can be very slow (2026-12-02: two PPT runs sat 15 minutes on fonts-noto-cjk and failed before
# the AI started). So the download gets 2 minutes (a normal one takes under 30 s; on 2026-12-02 the stall came back at 12:14 UTC); then one more try against archive.ubuntu.com, keeping what was
# already downloaded. Only the download is under the short timeout: dpkg is never killed halfway.
set -euo pipefail
[ $# -gt 0 ] || { echo "usage: $0 package..." >&2; exit 2; }
debs="${APT_DEBS:-$HOME/apt-debs}"
mkdir -p "$debs/partial"
export DEBIAN_FRONTEND=noninteractive

# man-db re-indexes after every package install (minutes): skip it.
echo 'set man-db/auto-update false' | sudo debconf-communicate >/dev/null 2>&1 || true
sudo rm -f /var/lib/man-db/auto-update

apt=(sudo -E apt-get -q -o Acquire::Retries=3 -o Acquire::http::Timeout=30 -o Dir::Cache::archives="$debs")
echo "cached .debs: $(find "$debs" -maxdepth 1 -name '*.deb' | wc -l)"

fetch() { # $1 = seconds for the download
  timeout 120 "${apt[@]}" update && timeout "$1" "${apt[@]}" install -y --download-only --no-install-recommends "${@:2}"
}
date +%T
if ! fetch "${OFFICE_FETCH_TIMEOUT:-120}" "$@"; then
  echo "::warning::apt download slow or failing on the runner's mirror; trying archive.ubuntu.com"
  sudo sed -i 's#mirror+file:/etc/apt/apt-mirrors.txt#http://archive.ubuntu.com/ubuntu/#g' \
    /etc/apt/sources.list.d/*.sources /etc/apt/sources.list 2>/dev/null || true
  fetch 360 "$@"
fi
date +%T
# Everything is local now: install without a short timeout.
timeout 900 "${apt[@]}" install -y --no-install-recommends \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"
date +%T

# Keep the cache small and saveable: drop versions the mirror no longer has, apt's lock and partial files.
"${apt[@]}" autoclean >/dev/null 2>&1 || true
sudo rm -rf "$debs/partial" "$debs/lock"
sudo chown -R "$(id -u):$(id -g)" "$debs"
echo "cached .debs now: $(find "$debs" -maxdepth 1 -name '*.deb' | wc -l) ($(du -sh "$debs" | cut -f1))"
