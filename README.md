# prompt2app app factory

Turns one sentence into a real application and its deliverables:
- **Tauri 2** project: Windows (`.exe` / `.msi`), macOS (universal `.dmg`) and Android (signed `.apk`).
- **uni-app** (Vue 3 + TypeScript) project: an **H5 website** (`<slug>-<version>-h5.zip`, static files, hash routing) and a
  **WeChat mini-program** package (`<slug>-<version>-weixin-miniprogram.zip`, to import into WeChat DevTools with the user's own AppID).
- The full source zip. Platforms ticked together share one design; web-only requests skip the Tauri project.

The `prompt2app.dev` Worker dispatches `.github/workflows/build-app.yml` through the GitHub REST API.
The workflow reports every stage back to the Worker, and the installers are published as a GitHub
release tagged `job-<id>` in this repository. The Worker streams the files to users, so users never
need to visit GitHub.

## Pipeline

| Job | Runner | What it does |
|---|---|---|
| `generate` | ubuntu | Claude Code (headless) writes the project from `agent/CLAUDE.md` + `REQUEST.md`. `scripts/verify-app.sh` runs every gate (pnpm build, cargo build/test/clippy). One repair attempt feeds the failing output back to Claude Code (`--continue`). A refusal writes `REFUSED.md` and is reported as `refused`. |
| `windows` | windows-latest | `pnpm tauri build` on the same source (only if requested). |
| `macos` | macos-latest | `pnpm tauri build --target universal-apple-darwin` (only if requested). |
| `android` | ubuntu | `tauri android build --apk`, then zipalign + apksigner. |
| `web` | ubuntu | Rebuilds the uni-app source: `npm run build:h5` and `npm run build:mp-weixin`, zips both (only if requested). |
| `publish` | ubuntu | Renames files (`<slug>-<version>-…`), creates or updates release `job-<id>`, and sends the final signed `done` callback with per-platform states. Runs even when a platform failed (partial success). |

Each callback goes through `scripts/callback.sh`: an HMAC-SHA256 over `"<unix time>.<nonce>.<body>"` with
`CALLBACK_SECRET`, sent as `X-P2A-Signature`. The Worker rejects timestamps older than 5 minutes and any
nonce it has already seen.

## Dev session (`dev-session.yml`)

While a user keeps an app's conversation page open, the Worker dispatches `.github/workflows/dev-session.yml`
(inputs `session_id`, `head_id`, `platforms`, `origin`). The `session` job prepares `work/` once (head source via
`scripts/fetch-source.sh`, dependencies, a git snapshot), then `scripts/session.py` long-polls the Worker
(`POST /api/factory/sessions/<sid>/next`, signed) and runs each change request as a revise round in the same
workspace: `scripts/revise-request.sh` writes `REQUEST.md`, Claude Code continues the same conversation
(`--continue` from the second run), the H5 site is built (one repair try), and the source zip / icon / H5 zip are
uploaded straight to the Worker (`POST /api/factory/jobs/<id>/files/<name>`, HMAC over
`<time>.<nonce>.POST <path> <sha256 of body>`) before the usual `done` callback (`"session": true`). Every 5 s
`alive` tells the machine whether the round was cancelled (the AI process group is killed and the code restored).
A refused, failed or cancelled round resets to the last good commit; the loop goes on. When the Worker says stop
(page left, idle, 5 h), `end` is sent and `rounds/<id>/` is uploaded as a 1-day artifact. The `publish` job (the
only one with `contents: write`, no AI code) turns each round into release `job-<id>` and sends `{"published":true}`.
No installers are built in a session; 打包 still uses `build-app.yml`.

`scripts/fetch-source.sh <job_id> <out.zip>` takes a source zip from release `job-<id>`, else from the Worker
(`GET /api/factory/jobs/<id>/source`, signed): rounds not yet published are still found by 打包 and normal revises.

## Private reference images

The Worker can attach up to 5 user images to a job (`image_count` input). They are **not** workflow inputs and
have no URL: `scripts/fetch-images.sh` downloads `ref-1.<ext>` … from `GET /api/factory/jobs/<id>/images/<n>`,
signed per request with `CALLBACK_SECRET` (HMAC over `<time>.<nonce>.GET <path>`, one-time nonce, 5 minute window)
and then reports `images_fetched`, after which the endpoint closes. Claude Code reads them as visual references
(`agent/CLAUDE.md`). They are removed before the source zip is built, and when a job has images no agent log is
published (the log goes to this public repository's run page); otherwise `scripts/scrub-log.py` shortens long strings first.

## One-time setup (after the repo is created on GitHub)

1. Push this repository to GitHub (the Worker's `FACTORY_REPO` var is `prompt2app/app-factory`).
2. Repository **secrets** (Settings → Secrets and variables → Actions):

| Name | Required | Value |
|---|---|---|
| `ANTHROPIC_BASE_URL` | when using a gateway | Gateway base URL (e.g. `https://api.ccaix.cc`). Leave empty for Anthropic directly. |
| `ANTHROPIC_AUTH_TOKEN` | yes, with a gateway | Bearer token issued by the gateway. |
| `ANTHROPIC_API_KEY` | alternative | Anthropic API key, used when no auth token is set. |
| `CALLBACK_SECRET` | yes | Random string, e.g. `openssl rand -hex 32`. Must equal the Worker secret of the same name. |
| `ANDROID_KEYSTORE_B64` | recommended | `base64 -i release.jks` of a keystore you keep forever. |
| `ANDROID_KEYSTORE_PASSWORD` | with the keystore | Keystore password. |

   Without the keystore each build signs with a throwaway key, so an app cannot be upgraded over an earlier install.

3. Repository **variable** (optional): `CLAUDE_MODEL`. Leave it unset to use the CLI default. Set it to pin an exact model id.
4. Enable Actions for the repository. Keep the default `GITHUB_TOKEN` permissions at read; only `publish` asks for write.

The Worker needs its own token: a fine-grained PAT on this repository with **Actions: read/write** and
**Contents: read/write** (used for `workflow_dispatch` and reading release assets).

## Running the workflow by hand

Actions → build-app → Run workflow, with a UUID as `job_id`, base64 of the request text as `request_b64`,
`platforms` (e.g. `windows,android`) and a `callback_url` you control. Without a live Worker, the callback
steps only log a warning and the build still completes.

## Local checks

```bash
actionlint .github/workflows/*.yml   # brew install actionlint
bash -n scripts/*.sh && python3 -m py_compile scripts/*.py
```

Gateway credentials for local experiments go in `.env.local` (gitignored, never commit):
`ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.

## Files

- `agent/CLAUDE.md`: the instructions Claude Code follows (quality bar, deliverables, refusal rules).
- `scripts/callback.sh`: signed status update to the Worker.
- `scripts/verify-app.sh`: verification gates, writes the failing output for the repair step.
- `scripts/publish.py`: artifacts → release → final callback.
- `scripts/session.py`, `scripts/revise-request.sh`, `scripts/publish_rounds.py`, `scripts/fetch-source.sh`: dev session.
- `.github/workflows/build-app.yml`: the pipeline.
- `.github/workflows/dev-session.yml`: the dev session (one long-running job per open conversation page).

## Build capacity decision (2026-11-30)

Internal beta uses **GitHub-hosted runners** on this public repository (free, unlimited minutes for public repos).
Known limits to revisit before opening to the public:
- Concurrency on the free plan (~20 jobs, ~5 macOS) → roughly 5 simultaneous app generations.
- GitHub's Actions terms disallow using Actions as a general-purpose service for third parties at scale; heavy public use risks throttling or suspension of the org.
- Plan when usage grows: self-hosted runners (Mac mini for macOS/iOS/Android, a Windows box or cloud VM for Windows, any Linux VM for the Claude step) — the workflow only needs `runs-on` changes.
