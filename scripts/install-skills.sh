#!/usr/bin/env bash
# Installs the factory's Claude Code skills (agent/skills/<name>/SKILL.md) as user skills (~/.claude/skills),
# so every Claude Code run on this machine can load them. Today: frontend-design (Anthropic's official
# claude-plugins-official/frontend-design 1.1.1, Apache-2.0, see its LICENSE.txt), used for every UI design.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)/agent/skills"
dest="${HOME}/.claude/skills"
mkdir -p "$dest"
for d in "$src"/*/; do
  name=$(basename "$d")
  rm -rf "${dest:?}/$name"
  cp -R "$d" "$dest/$name"
  echo "skill installed: $name"
done
