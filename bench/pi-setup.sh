#!/usr/bin/env bash
# Configures the pi coding agent (npm @mariozechner/pi-coding-agent) with the same Anthropic secrets Claude Code uses.
# ANTHROPIC_BASE_URL + ANTHROPIC_AUTH_TOKEN (gateway, Bearer) or ANTHROPIC_API_KEY (direct).
# pi's built-in model list has no claude-*-5-5 ids yet, so they are added to the anthropic provider here.
set -euo pipefail
mkdir -p "$HOME/.pi/agent"
python3 - <<'PY'
import json, os
base = (os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/")
token = os.environ.get("ANTHROPIC_AUTH_TOKEN")
provider = {
    "baseUrl": base,
    "api": "anthropic-messages",
    # pi reads the key from this env var name (value never written to disk).
    "apiKey": "ANTHROPIC_AUTH_TOKEN" if token else "ANTHROPIC_API_KEY",
    "models": [
        {"id": "claude-sonnet-5-5", "name": "claude-sonnet-5-5", "reasoning": True, "input": ["text", "image"],
         "contextWindow": 200000, "maxTokens": 64000,
         "cost": {"input": 3, "output": 15, "cacheRead": 0.3, "cacheWrite": 3.75}},
        {"id": "claude-opus-5-5", "name": "claude-opus-5-5", "reasoning": True, "input": ["text", "image"],
         "contextWindow": 200000, "maxTokens": 64000,
         "cost": {"input": 5, "output": 25, "cacheRead": 0.5, "cacheWrite": 6.25}},
    ],
}
if token:
    provider["authHeader"] = True  # gateway expects Authorization: Bearer <token>
path = os.path.expanduser("~/.pi/agent/models.json")
json.dump({"providers": {"anthropic": provider}}, open(path, "w"), indent=2)
print("pi models.json ->", base, "(bearer)" if token else "(x-api-key)")
PY
