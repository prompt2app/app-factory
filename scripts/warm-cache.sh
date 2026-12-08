#!/usr/bin/env bash
# Builds the factory's warm build caches (.github/workflows/warm-caches.yml). Runs only this repository's code and
# the template project; never an app's code. The caches are published as assets of the release factory-warm-cache
# and read back by scripts/fetch-warm-cache.sh in build-app.yml (restore only).
#
# Why not actions/cache: jobs of build-app.yml run AI-written code (build scripts, Gradle plugins, npm scripts) that
# can read the runner's ACTIONS_RUNTIME_TOKEN and save a poisoned cache entry under a key that does not exist yet.
# A release asset can only be written by a job granted contents: write, which no build-app.yml job running app code is.
#
#   scripts/warm-cache.sh build   <gen-linux|android|windows> <project-dir>
#       Makes the template project in <project-dir> and builds every variant into the same target dir (gen-linux:
#       $CARGO_TARGET_DIR; android / windows: <project-dir>/src-tauri/target, as their build-app.yml jobs do).
#       Cargo reuses a compiled dependency only when its version, features, profile, target and dependencies'
#       hashes all match, and the plugins an app adds change the features of shared crates, so several common
#       plugin sets (and, for the release builds, the release profiles apps use) are built.
#   scripts/warm-cache.sh pack    <gen-linux|android|windows> <target-dir> <out-dir>
#       Drops the template's own crate and everything that is not a reusable dependency from <target-dir>, then
#       writes <out-dir>/warm-<platform>-rustc-<version>-<hash>-<ISO week>-r<run id>.<part>.tar.zst for each part:
#       target (<target-dir>), cargo (~/.cargo registry index/cache + git db), and for gen-linux also pnpm (the
#       pnpm store) and npm (npm's _cacache). Archives over 1.5 GB are split into <name>.00, <name>.01, ...
#   scripts/warm-cache.sh publish <dir>
#       (warm-caches.yml publish job, contents: write) uploads every *.tar.zst(.NN) in <dir> to the release, records its
#       sha256 in the release body ("sha256 <hex> <asset>") and then deletes the older assets of the same platform.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$here/.." && pwd)"
TAG=factory-warm-cache

# "rustc 1.92.0 (ded5c06cf 2025-12-08)" -> "rustc-1.92.0-ded5c06cf" (scripts/fetch-warm-cache.sh matches on it).
rust_key() { rustc -V | sed -n 's/^rustc \([0-9][0-9.]*\)[^ ]* (\([0-9a-f]\{1,\}\) .*/rustc-\1-\2/p'; }

# Sets [profile.release] of src-tauri/Cargo.toml to the given TOML body (empty = no section, cargo's defaults).
set_release_profile() {
  node -e '
    const fs = require("fs"); const f = "src-tauri/Cargo.toml";
    const lines = fs.readFileSync(f, "utf8").split("\n"); const out = []; let skip = false;
    for (const l of lines) {
      if (/^\s*\[/.test(l)) skip = /^\s*\[profile\.release\]\s*$/.test(l);
      if (!skip) out.push(l);
    }
    let s = out.join("\n").replace(/\n*$/, "\n");
    if (process.argv[1].trim()) s += "\n[profile.release]\n" + process.argv[1].trim() + "\n";
    fs.writeFileSync(f, s);
  ' "$1"
}
release_profile() {
  node -e '
    const s = require("fs").readFileSync("src-tauri/Cargo.toml", "utf8").split("\n"); let on = false; const out = [];
    for (const l of s) { if (/^\s*\[/.test(l)) { on = /^\s*\[profile\.release\]\s*$/.test(l); continue; } if (on && l.trim() && !l.trim().startsWith("#")) out.push(l.trim()); }
    console.log(out.join("\n"));'
}

retry() { local i; for i in 1 2 3; do "$@" && return 0; echo "retry $i: $*" >&2; sleep $((i * 10)); done; return 1; }

# --- the template: templates/tauri-app when this checkout has it, else the official vanilla-ts one
make_project() {
  local dir="$1"
  rm -rf "$dir"
  if [ -f "$repo_root/templates/tauri-app/src-tauri/Cargo.toml" ]; then
    mkdir -p "$dir"
    cp -R "$repo_root/templates/tauri-app/." "$dir/"
    echo "warm: template = templates/tauri-app"
  else
    local parent; parent="$(dirname "$dir")"; mkdir -p "$parent"
    (cd "$parent" && retry pnpm create tauri-app@latest "$(basename "$dir")" --template vanilla-ts --manager pnpm \
      --identifier dev.prompt2app.app -y)
    printf 'onlyBuiltDependencies:\n  - esbuild\n' > "$dir/pnpm-workspace.yaml"
    echo "warm: template = pnpm create tauri-app (vanilla-ts)"
  fi
  rm -rf "$dir/node_modules" "$dir/dist" "$dir/src-tauri/target" "$dir/src-tauri/gen"
}

# Plugin sets (share of 45 real apps: dialog 56%, store 44%, fs 40%, http 31%, rusqlite 22%, notification 7%).
# The template's tauri-plugin-opener is in only 18% of them: "noopener" drops it (it changes the features of shared
# crates; measured 2026-12-08, an app without it recompiled 292 of the warm units).
# "<name>|<cargo add args>[;<more cargo add args>]|<npm packages>"; "-<crate>" removes a crate (and its init line).
variants_debug=(
  "base||"
  "noopener|-tauri-plugin-opener|"
  "dsf|tauri-plugin-dialog@2 tauri-plugin-store@2 tauri-plugin-fs@2|@tauri-apps/plugin-dialog @tauri-apps/plugin-store @tauri-apps/plugin-fs"
  "dsfh|tauri-plugin-dialog@2 tauri-plugin-store@2 tauri-plugin-fs@2 tauri-plugin-http@2|@tauri-apps/plugin-dialog @tauri-apps/plugin-store @tauri-apps/plugin-fs @tauri-apps/plugin-http"
  "dsfsql|tauri-plugin-dialog@2 tauri-plugin-store@2 tauri-plugin-fs@2;rusqlite --features bundled|@tauri-apps/plugin-dialog @tauri-apps/plugin-store @tauri-apps/plugin-fs"
  "notify|tauri-plugin-notification@2|@tauri-apps/plugin-notification"
)
variants_release=(
  "base||"
  "noopener|-tauri-plugin-opener|"
  "dsf|tauri-plugin-dialog@2 tauri-plugin-store@2 tauri-plugin-fs@2|@tauri-apps/plugin-dialog @tauri-apps/plugin-store @tauri-apps/plugin-fs"
  "dsfh|tauri-plugin-dialog@2 tauri-plugin-store@2 tauri-plugin-fs@2 tauri-plugin-http@2|@tauri-apps/plugin-dialog @tauri-apps/plugin-store @tauri-apps/plugin-fs @tauri-apps/plugin-http"
)
# Release profiles seen in real apps: none (cargo's defaults), the template's own, and the size-optimised one.
profile_s='codegen-units = 1
lto = true
opt-level = "s"
panic = "abort"
strip = true'

# Applies a variant on top of the pristine template (Cargo.toml, Cargo.lock and package.json are restored first, so
# the versions locked by the template stay as they are and only the plugin crates are added).
apply_variant() {
  local spec="$1" name cargo npm
  IFS='|' read -r name cargo npm <<< "$spec"
  cp "$pristine/Cargo.toml" src-tauri/Cargo.toml
  if [ -f "$pristine/Cargo.lock" ]; then cp "$pristine/Cargo.lock" src-tauri/Cargo.lock; else rm -f src-tauri/Cargo.lock; fi
  cp "$pristine/package.json" package.json
  cp "$pristine/lib.rs" src-tauri/src/lib.rs
  rm -rf src-tauri/capabilities && cp -R "$pristine/capabilities" src-tauri/capabilities
  rm -f pnpm-lock.yaml
  local add
  while IFS= read -r add; do
    # shellcheck disable=SC2086
    case "$add" in
      "") ;;
      -*) local crate="${add#-}"
          (cd src-tauri && cargo remove "$crate" >/dev/null) || return 1
          # Its use in lib.rs, e.g. `.plugin(tauri_plugin_opener::init())`.
          sed -i.bak "/$(printf '%s' "$crate" | tr - _)::/d" src-tauri/src/lib.rs && rm -f src-tauri/src/lib.rs.bak
          # And its permissions ("opener:default") in the capabilities, or tauri-build stops the app's build script.
          node -e '
            const fs = require("fs"), pre = process.argv[1].replace(/^tauri-plugin-/, "") + ":";
            for (const f of fs.readdirSync("src-tauri/capabilities")) {
              if (!f.endsWith(".json")) continue;
              const p = "src-tauri/capabilities/" + f, j = JSON.parse(fs.readFileSync(p, "utf8"));
              j.permissions = (j.permissions || []).filter((x) => !String(x.identifier || x).startsWith(pre));
              fs.writeFileSync(p, JSON.stringify(j, null, 2) + "\n");
            }' "$crate" || return 1 ;;
      *) (cd src-tauri && retry cargo add $add >/dev/null) || return 1 ;;
    esac
  done < <(printf '%s\n' "$cargo" | tr ';' '\n')
  # shellcheck disable=SC2086
  if [ -n "$npm" ]; then retry pnpm add $npm >/dev/null || return 1; fi
  node "$here/align-tauri.mjs" || return 1
  retry pnpm install --no-frozen-lockfile >/dev/null || return 1
  echo "::group::variant $name"
}

build() {
  local platform="$1" dir="$2" spec prof profs=() started
  make_project "$dir"
  cd "$dir"
  pristine="$RUNNER_TEMP/warm-pristine"; rm -rf "$pristine"; mkdir -p "$pristine"
  retry pnpm install --no-frozen-lockfile >/dev/null
  # The first resolution is kept for every variant: the same versions of the shared crates everywhere.
  [ -f src-tauri/Cargo.lock ] || (cd src-tauri && retry cargo generate-lockfile)
  cp src-tauri/Cargo.toml src-tauri/Cargo.lock package.json src-tauri/src/lib.rs "$pristine/"
  cp -R src-tauri/capabilities "$pristine/capabilities"
  started=$(date +%s)
  case "$platform" in
    gen-linux)
      : "${CARGO_TARGET_DIR:?gen-linux builds into CARGO_TARGET_DIR}"
      for spec in "${variants_debug[@]}"; do
        # A variant that cannot be set up (a crate renamed, the network) is skipped: the others still warm.
        apply_variant "$spec" || { echo "::warning::warm: could not set up variant: $spec"; continue; }
        pnpm build >/dev/null || echo "::warning::warm: pnpm build failed: $spec"
        # The generate job's gates (scripts/verify-app.sh): cargo build, cargo test, cargo clippy, and the Windows
        # type check (scripts/win-check.sh, x86_64-pc-windows-gnu).
        (cd src-tauri && cargo build && cargo test --no-run && cargo clippy) || echo "::warning::warm: variant failed: $spec"
        bash "$here/win-check.sh" "$PWD" || echo "::warning::warm: win-check failed: $spec"
        echo "::endgroup::"
      done
      ;;
    android|windows)
      if [ -n "${CARGO_TARGET_DIR:-}" ]; then echo "::error::$platform builds into src-tauri/target: unset CARGO_TARGET_DIR"; exit 1; fi
      # The template's own release profile first (new apps keep it), then cargo's defaults and the size-optimised one.
      prof=$(release_profile)
      if [ -n "$prof" ]; then profs=("$prof"); fi
      profs+=("")
      # Windows unpacks slowly (measured 2026-12-08: ~7 GB of target took 90-105 s on windows-latest, about what the
      # cache saves), so it gets the two profiles and plugin sets most apps use; Android unpacks 4.4 GB in ~12 s.
      local vars=("${variants_release[@]}")
      if [ "$platform" = windows ]; then vars=("${variants_release[@]:0:2}"); else profs+=("$profile_s"); fi
      local seen="" key
      for prof in "${profs[@]}"; do
        key="$(printf '%s' "$prof" | cksum | cut -d' ' -f1)"
        case " $seen " in *" $key "*) continue ;; esac
        seen="$seen $key"
        for spec in "${vars[@]}"; do
          apply_variant "$spec" || { echo "::warning::warm: could not set up variant: $spec"; continue; }
          set_release_profile "$prof"
          echo "release profile: ${prof:-cargo defaults}" | tr '\n' ' '; echo
          if [ "$platform" = android ]; then
            # Same commands as the android job of build-app.yml (the CLI sets the Rust flags and features).
            [ -d src-tauri/gen/android ] || retry pnpm tauri android init --ci >/dev/null
            retry pnpm tauri android build --apk --target aarch64 || echo "::warning::warm: variant failed: $spec"
          else
            # As the windows job, without the NSIS step (it runs after cargo and changes nothing in target/).
            pnpm tauri build --no-bundle || echo "::warning::warm: variant failed: $spec"
          fi
          echo "::endgroup::"
        done
      done
      ;;
    *) echo "unknown platform: $platform"; exit 1 ;;
  esac
  echo "warm: $platform built in $(( $(date +%s) - started ))s"
  if [ "$platform" = gen-linux ]; then
    # The uni-app template's packages (npm's cache), as the generate job and verify-app.sh install them.
    local uni="$RUNNER_TEMP/warm-uniapp"
    rm -rf "$uni"
    retry npx --yes degit dcloudio/uni-preset-vue#vite-ts "$uni"
    (cd "$uni" && retry npm install --no-audit --no-fund >/dev/null) || echo "::warning::warm: uni-app install failed"
  fi
}

# --- pack
trim_target() {
  local t="$1" n
  bash "$here/cargo-cache-trim.sh" "$t" 1000 >/dev/null
  # The template's own crate (named "app" / "app_lib", or what pnpm create named it): never reused by an app.
  for n in app app_lib "${WARM_CRATE:-}" "${WARM_CRATE:+${WARM_CRATE}_lib}"; do
    [ -n "$n" ] || continue
    # Older layout: <name>-<16 hex> (.fingerprint/, build/) and <name>-<hash>.* / lib<name>-<hash>.* (deps/).
    h='????????????????'
    find "$t" -mindepth 3 -maxdepth 4 \( -path '*/deps/*' -o -path '*/.fingerprint/*' -o -path '*/build/*' \) \
      \( -name "$n-$h" -o -name "$n-$h.*" -o -name "lib$n-$h.*" \) -prune -exec rm -rf {} + 2>/dev/null || true
    # Cargo's newer build-dir layout (Rust 1.100 here): every unit lives in <profile>/build/<package>/<hash>/.
    find "$t" -mindepth 3 -maxdepth 4 -type d -path "*/build/$n" -prune -exec rm -rf {} + 2>/dev/null || true
  done
}

tar_zst() {  # <out> <dir> <paths...>
  local out="$1" dir="$2"; shift 2
  local have=() p
  for p in "$@"; do [ -e "$dir/$p" ] && have+=("$p"); done
  [ ${#have[@]} -gt 0 ] || { echo "warm: nothing to pack in $dir"; return 0; }
  tar -C "$dir" -cf - "${have[@]}" | zstd -q -T0 -10 --long=27 -o "$out"
  echo "warm: $(basename "$out") $(( $(wc -c < "$out") / 1048576 )) MB (from $(du -sm "$dir" | cut -f1) MB)"
  # A release asset must stay under 2 GiB: a bigger archive is uploaded as <name>.00, <name>.01, ... (each with its
  # own sha256 line); scripts/fetch-warm-cache.sh joins them in order.
  if [ "$(wc -c < "$out")" -gt $((1500 * 1048576)) ]; then
    split -b 1500m -d -a 2 "$out" "$out."
    rm -f "$out"
    ls -la "$out".*
  fi
}

pack() {
  local platform="$1" target="$2" out="$3" key week prefix cargo_home
  key=$(rust_key); [ -n "$key" ] || { echo "::error::cannot parse rustc -V"; exit 1; }
  week=$(date -u +%GW%V)
  prefix="warm-$platform-$key-$week-r${GITHUB_RUN_ID:-0}"
  mkdir -p "$out"
  cargo_home="${CARGO_HOME:-$HOME/.cargo}"
  command -v cygpath >/dev/null 2>&1 && { cargo_home=$(cygpath -u "$cargo_home"); target=$(cygpath -u "$target"); out=$(cygpath -u "$out"); }
  WARM_CRATE="$(sed -n 's/^name *= *"\(.*\)"/\1/p' "${WARM_PROJECT:-/nonexistent}/src-tauri/Cargo.toml" 2>/dev/null | head -1 | tr - _)" \
    trim_target "$target"
  echo "warm: target $(du -sm "$target" | cut -f1) MB after trimming"
  tar_zst "$out/$prefix.target.tar.zst" "$target" .
  tar_zst "$out/$prefix.cargo.tar.zst" "$cargo_home" registry/index registry/cache git/db
  if [ "$platform" = gen-linux ]; then
    local store npmc
    store=$(pnpm store path); npmc=$(npm config get cache)
    tar_zst "$out/$prefix.pnpm.tar.zst" "$store" .
    tar_zst "$out/$prefix.npm.tar.zst" "$npmc" _cacache
  fi
  ls -la "$out"
}

# --- publish (contents: write)
publish() {
  local dir="$1" repo="${GITHUB_REPOSITORY:?}" f name sha body platforms="" p old
  local notes="$RUNNER_TEMP/warm-notes.txt" lines="$RUNNER_TEMP/warm-sha.txt"
  if ! gh release view "$TAG" -R "$repo" >/dev/null 2>&1; then
    gh release create "$TAG" -R "$repo" --prerelease --latest=false --title "Factory warm build caches" \
      --notes "Warm build caches of the app factory (not an app). Built by .github/workflows/warm-caches.yml, read by scripts/fetch-warm-cache.sh."
  fi
  body=$(gh release view "$TAG" -R "$repo" --json body -q .body)
  printf '%s\n' "$body" | grep -E '^sha256 [0-9a-f]{64} ' > "$lines" || true
  for f in "$dir"/*.tar.zst "$dir"/*.tar.zst.[0-9][0-9]; do
    [ -f "$f" ] || continue
    name=$(basename "$f")
    sha=$(sha256sum < "$f" | cut -d' ' -f1)
    retry gh release upload "$TAG" -R "$repo" "$f" --clobber
    grep -v " $name\$" "$lines" > "$lines.new" || true; mv "$lines.new" "$lines"
    echo "sha256 $sha $name" >> "$lines"
    echo "uploaded: sha256 $sha $name"
    p=$(printf '%s' "$name" | sed -n 's/^warm-\(gen-linux\|android\|windows\)-.*/\1/p')
    case " $platforms " in *" $p "*) ;; *) platforms="$platforms $p" ;; esac
  done
  write_notes() {
    { echo "Warm build caches of the app factory (not an app release)."
      echo "Built every week from this repository's code only by .github/workflows/warm-caches.yml; read by scripts/fetch-warm-cache.sh, which checks each file against the sha256 line below."
      echo
      cat "$lines"; } > "$notes"
    retry gh release edit "$TAG" -R "$repo" --notes-file "$notes" >/dev/null
  }
  write_notes
  # Only the newest set per platform is kept: older assets of the platforms just uploaded go, with their lines.
  for p in $platforms; do
    gh release view "$TAG" -R "$repo" --json assets -q '.assets[].name' | grep "^warm-$p-" | grep -v -- "-r${GITHUB_RUN_ID}\." |
      while IFS= read -r old; do
        gh release delete-asset "$TAG" "$old" -R "$repo" -y && echo "deleted older asset $old"
        grep -v " $old\$" "$lines" > "$lines.new" || true; mv "$lines.new" "$lines"
      done || true
  done
  write_notes
  gh release view "$TAG" -R "$repo" --json body -q .body
}

cmd="${1:?usage: warm-cache.sh build|pack|publish ...}"; shift
case "$cmd" in
  build) build "$@" ;;
  pack) pack "$@" ;;
  publish) publish "$@" ;;
  *) echo "unknown command: $cmd"; exit 1 ;;
esac
