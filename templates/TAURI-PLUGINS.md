# Tauri 2 plugins: verified usage (read this instead of searching the web or ~/.cargo/registry)

Every line below was compiled on 2026-12-08 (tauri 2.13.0): `cargo clippy -- -D warnings` for macOS/Linux and for
`aarch64-linux-android`, `tsc --noEmit` for the TypeScript, and tauri-build accepted every permission name. Versions
were current then; `cargo add <crate>@2` / `pnpm add <pkg>` pick compatible ones.

## Adding a plugin (three places, always all three)

1. Rust: `cd src-tauri && cargo add tauri-plugin-<name>@2` (several names in one command), then `.plugin(...)` in
   `run()` in `src-tauri/src/lib.rs` (init call in the table).
2. JS: `pnpm add @tauri-apps/plugin-<name>` (several in one command).
3. Permissions: add the ids to `src-tauri/capabilities/default.json` `permissions`. A wrong id fails the build with
   "Permission … not found": copy the ids from this table.

Call plugins from the front end only behind `isTauri()` (from `@tauri-apps/api/core`) with a browser fallback (the
online preview runs the front end in a plain browser; see CLAUDE.md).

| Need | Rust crate / init in `run()` | Permissions | JS (`@tauri-apps/plugin-…`) |
|---|---|---|---|
| Open/save file dialogs, alerts, confirm | `tauri-plugin-dialog` / `.plugin(tauri_plugin_dialog::init())` | `dialog:default` | `import { open, save, ask, confirm, message } from "@tauri-apps/plugin-dialog"` — `await open({ multiple: false, filters: [{ name: "CSV", extensions: ["csv"] }] })`, `await save({ defaultPath: "export.csv" })`, `await ask("删除？", { title: "确认", kind: "warning" })` |
| Key-value settings / small data | `tauri-plugin-store` / `.plugin(tauri_plugin_store::Builder::new().build())` | `store:default` | `import { load } from "@tauri-apps/plugin-store"` — `const s = await load("settings.json", { defaults: {}, autoSave: true }); await s.set("k", v); await s.get<T>("k")` |
| Files | `tauri-plugin-fs` / `.plugin(tauri_plugin_fs::init())` | `fs:default` plus a scope, e.g. `fs:allow-appdata-read-recursive`, `fs:allow-appdata-write-recursive`, `fs:allow-document-read-recursive`, `fs:allow-document-write-recursive` | `import { readTextFile, writeTextFile, mkdir, exists, BaseDirectory } from "@tauri-apps/plugin-fs"` — `await writeTextFile("notes.txt", text, { baseDir: BaseDirectory.AppData })` (create the dir first: `mkdir("", { baseDir: BaseDirectory.AppData, recursive: true })`). A path the user picked with the dialog is readable without extra scope. |
| HTTP to other sites (no CORS) | `tauri-plugin-http` / `.plugin(tauri_plugin_http::init())` | `{ "identifier": "http:default", "allow": [{ "url": "https://api.example.com/*" }] }` (list every host) | `import { fetch } from "@tauri-apps/plugin-http"` — same API as `window.fetch` |
| System notifications | `tauri-plugin-notification` / `.plugin(tauri_plugin_notification::init())` | `notification:default` | `import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification"` — `let ok = await isPermissionGranted(); if (!ok) ok = (await requestPermission()) === "granted"; if (ok) sendNotification({ title, body })`. A timer that must notify: keep the timer in the app (end time in the store, recompute on start) and send when it fires; do **not** write a native Android plugin for this. |
| Open a URL / file in the default app | `tauri-plugin-opener` (already in the template) | `opener:default` | `import { openUrl, openPath, revealItemInDir } from "@tauri-apps/plugin-opener"` |
| OS / platform info | `tauri-plugin-os` / `.plugin(tauri_plugin_os::init())` | `os:default` | `import { platform, type, arch, locale } from "@tauri-apps/plugin-os"` — `platform()` is synchronous: `"windows" \| "macos" \| "linux" \| "android" \| "ios"` |
| Clipboard | `tauri-plugin-clipboard-manager` / `.plugin(tauri_plugin_clipboard_manager::init())` | `clipboard-manager:allow-read-text`, `clipboard-manager:allow-write-text` (its `default` grants nothing) | `import { writeText, readText } from "@tauri-apps/plugin-clipboard-manager"` |
| SQLite from JS | `cargo add tauri-plugin-sql@2 --features sqlite` / `.plugin(tauri_plugin_sql::Builder::new().build())` | `sql:default`, `sql:allow-execute` | `import Database from "@tauri-apps/plugin-sql"` — `const db = await Database.load("sqlite:app.db"); await db.execute("INSERT INTO t (name) VALUES ($1)", [name]); await db.select<Row[]>("SELECT * FROM t")` |
| SQLite in Rust | `cargo add rusqlite --features bundled`; open `app.path().app_data_dir()?.join("data.db")` (`use tauri::Manager;`) inside a `#[tauri::command]` returning `Result<_, String>` | — (your own command) | `invoke<T>("command_name", { … })` |
| Global shortcut (desktop only) | `cargo add tauri-plugin-global-shortcut@2 --target 'cfg(not(any(target_os = "android", target_os = "ios")))'` / `#[cfg(desktop)]` `.plugin(tauri_plugin_global_shortcut::Builder::new().build())` | in a desktop-only capability (below): `global-shortcut:allow-register`, `global-shortcut:allow-unregister`, `global-shortcut:allow-is-registered` | `import { register } from "@tauri-apps/plugin-global-shortcut"` — `await register("CommandOrControl+Shift+K", (e) => { if (e.state === "Pressed") … })` |
| Launch at login (desktop only) | same target line with `tauri-plugin-autostart@2` / `#[cfg(desktop)]` `.plugin(tauri_plugin_autostart::init(tauri_plugin_autostart::MacosLauncher::LaunchAgent, None))` | desktop capability: `autostart:allow-enable`, `autostart:allow-disable`, `autostart:allow-is-enabled` | `import { enable, disable, isEnabled } from "@tauri-apps/plugin-autostart"` |
| Location (Android/iOS only) | `cargo add tauri-plugin-geolocation@2 --target 'cfg(any(target_os = "android", target_os = "ios"))'` / `#[cfg(mobile)]` `.plugin(tauri_plugin_geolocation::init())` | mobile capability: `geolocation:allow-check-permissions`, `geolocation:allow-request-permissions`, `geolocation:allow-get-current-position` | `import { getCurrentPosition, checkPermissions, requestPermissions } from "@tauri-apps/plugin-geolocation"` — `let p = await checkPermissions(); if (p.location !== "granted") p = await requestPermissions(["location"]); const pos = await getCurrentPosition()` |

Platform-only plugins: put the crate under the `--target` shown, register it under `#[cfg(desktop)]` / `#[cfg(mobile)]`
(rebind: `let builder = tauri::Builder::default()…; #[cfg(desktop)] let builder = builder.plugin(…);`), and list its
permissions in a separate capability file that names the platforms, e.g. `src-tauri/capabilities/desktop.json`:

```json
{ "identifier": "desktop", "platforms": ["linux", "macOS", "windows"], "windows": ["main"],
  "permissions": ["global-shortcut:allow-register"] }
```

(`"platforms": ["android", "iOS"]` for mobile.) In the front end, check `platform()` before calling them.
