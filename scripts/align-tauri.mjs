#!/usr/bin/env node
// Makes the npm @tauri-apps/* packages match the Rust crates locked in src-tauri/Cargo.lock.
//
// `tauri build` refuses to run when an npm package and its Rust crate differ in major/minor
// ("Found version mismatched Tauri packages"). npm always takes the newest release, while Cargo
// may have to stay on an older one (tauri 2.13.0 came out before the plugins supported it, so
// Cargo kept 2.12.x and npm took 2.13.0). The Rust side is what the AI compiled and tested, so
// the npm side follows it: each mismatched package is set to ~<crate major.minor>.0.
//
// Run from the app directory, before `pnpm install`. Changes nothing when everything matches.
import fs from "node:fs";

const lockPath = "src-tauri/Cargo.lock";
if (!fs.existsSync(lockPath) || !fs.existsSync("package.json")) process.exit(0);

const crates = {};
for (const m of fs.readFileSync(lockPath, "utf8").matchAll(/^name = "([^"]+)"\nversion = "([^"]+)"/gm)) {
  crates[m[1]] = m[2];
}
const crateOf = (pkg) => {
  const short = pkg.slice("@tauri-apps/".length);
  if (short === "api" || short === "cli") return "tauri";
  if (short.startsWith("plugin-")) return "tauri-" + short;
  return null;
};
const minor = (v) => (v.match(/^(\d+)\.(\d+)/) || []).slice(1, 3).join(".");

const lock = fs.existsSync("pnpm-lock.yaml") ? fs.readFileSync("pnpm-lock.yaml", "utf8") : "";
// The version pnpm-lock.yaml resolved for a package, or "" when not locked.
const resolved = (name) => {
  const esc = name.replace(/[/@.-]/g, (c) => "\\" + c);
  const m = lock.match(new RegExp("^\\s+'?" + esc + "@(\\d+\\.\\d+\\.\\d+)", "m"));
  return m ? m[1] : "";
};

const pkg = JSON.parse(fs.readFileSync("package.json", "utf8"));
// Every @tauri-apps/* package that has a Rust crate in Cargo.lock: [section, name, range, want, mismatched].
const all = [];
for (const section of ["dependencies", "devDependencies"]) {
  for (const [name, range] of Object.entries(pkg[section] || {})) {
    if (!name.startsWith("@tauri-apps/")) continue;
    const crate = crateOf(name);
    const locked = crate && crates[crate];
    if (!locked) continue;
    const have = resolved(name);
    const want = "~" + minor(locked) + ".0";
    const ok = have ? minor(have) === minor(locked) : range === want;
    all.push({ section, name, range, want, ok, crate, locked });
  }
}
// Any mismatch means pnpm-lock.yaml is dropped and pnpm resolves again, which would move the packages that matched
// only through the lockfile to their newest release (2026-12-01: api/cli were fixed, plugin-dialog / plugin-fs then
// jumped to a minor the Rust side did not have). So once one package needs a change, all of them are pinned.
if (all.some((p) => !p.ok)) {
  for (const p of all) {
    if (p.range === p.want) continue;
    console.log(`align ${p.name}: ${p.range} -> ${p.want} (Rust ${p.crate} ${p.locked})`);
    pkg[p.section][p.name] = p.want;
  }
  fs.writeFileSync("package.json", JSON.stringify(pkg, null, 2) + "\n");
  // The lockfile may pin the newer version; let pnpm resolve again from package.json.
  fs.rmSync("pnpm-lock.yaml", { force: true });
}
