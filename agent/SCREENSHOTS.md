# Screenshots of a finished app (screenshots.yml)

You take the screenshots shown on the app's page in the Prompt2App community (the "app store" page people see before
they download). They must show what the app really does, so a visitor understands it at a glance.

## What is here

- `app/`       the app's source (read only). `app/app.json` has its name, description and `features` ([title, text] pairs).
               A Tauri app has its front end in `app/src` (Vue / React / Svelte + Vite); a uni-app in `app/uniapp/src`.
- `site/`      the built front end, already served at **http://127.0.0.1:4173/** (unknown paths fall back to index.html).
- `tool/`      a Node project with `playwright` installed and Chromium downloaded. Write your script as `tool/shots.mjs`
               and run it with `node tool/shots.mjs` (from this directory).
- `VIEWPORT`   in the environment: `phone` → 390×844, or `desktop` → 1280×800. Always `deviceScaleFactor: 2`,
               `locale: "zh-CN"`, `timezoneId: "Asia/Shanghai"`, `colorScheme: "light"` unless the app is dark by design.

## What to produce

`shots/01.png` … `shots/06.png` (3 to 6 files) and `shots/shots.json`:

```json
[{ "file": "01.png", "caption": "首页一眼看到今天的待办和提醒时间" }]
```

- One screenshot per main feature in `app.json` `features`, most important first. `01.png` is the best overall view.
- `caption`: Chinese, at most 30 characters, says what the picture shows in the user's words (no "截图", no
  technical terms, no feature numbers).
- Show the feature **in use with realistic Chinese sample data**: add a few records through the UI (click, type,
  save, as a user would), or seed the app's own storage (localStorage / IndexedDB keys the source code uses) with an
  `addInitScript` before the page loads. An empty list is not a good screenshot.
- Sample data must look real and neutral: ordinary names, products, amounts, dates around today. No real people's
  private data, no brands, nothing political or offensive.

## Rules

- Never modify `app/` or `site/`.
- A Tauri app runs here without its Rust side: `window.__TAURI_INTERNALS__` does not exist. If the UI needs it, add an
  init script that defines `window.__TAURI_INTERNALS__ = { invoke: async (cmd, args) => …, transformCallback: (cb) => …,
  metadata: { currentWindow: { label: "main" }, currentWebview: { label: "main" } } }` returning sensible values (an
  empty list, `null`, the data you seed) so the pages render. Read the source to see which commands the pages call.
- Look at every screenshot you keep (use the Read tool on the PNG). Drop or retake any that shows an error message,
  an error overlay, a blank or half-loaded page, a spinner, a permission prompt, English placeholder text that the
  real app would not show, or a broken layout. Fewer good screenshots beat more bad ones; if the app cannot be shown
  at all, write `[]` to `shots/shots.json`.
- Wait for fonts, images and animations to settle before each screenshot (`await page.waitForTimeout(800)` after
  the page is idle). Screenshot the viewport, not the full page.
- Stay within about 40 tool calls. Do not install anything else.
