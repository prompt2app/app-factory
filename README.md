# prompt2app app factory

Turns one sentence into a real Tauri 2 application and its installers:
Windows (`.exe` / `.msi`), macOS (universal `.dmg`) and Android (signed `.apk`), plus the full source zip.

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
| `publish` | ubuntu | Renames files (`<slug>-<version>-…`), creates or updates release `job-<id>`, and sends the final signed `done` callback with per-platform states. Runs even when a platform failed (partial success). |

Each callback goes through `scripts/callback.sh`: an HMAC-SHA256 over `"<unix time>.<nonce>.<body>"` with
`CALLBACK_SECRET`, sent as `X-P2A-Signature`. The Worker rejects timestamps older than 5 minutes and any
nonce it has already seen.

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
actionlint .github/workflows/build-app.yml   # brew install actionlint
bash -n scripts/*.sh && python3 -m py_compile scripts/publish.py
```

Gateway credentials for local experiments go in `.env.local` (gitignored, never commit):
`ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.

## Files

- `agent/CLAUDE.md`: the instructions Claude Code follows (quality bar, deliverables, refusal rules).
- `scripts/callback.sh`: signed status update to the Worker.
- `scripts/verify-app.sh`: verification gates, writes the failing output for the repair step.
- `scripts/publish.py`: artifacts → release → final callback.
- `.github/workflows/build-app.yml`: the pipeline.
