#!/usr/bin/env python3
"""Summarise one agent run for the benchmark: turns, tokens, cost.

Usage: summarize.py <claude|pi> <raw-log> <seconds> <build-ok> -> one JSON line on stdout.
claude: --output-format stream-json (final {"type":"result"} event).
pi:     --mode json (message_end events with assistant usage).
"""
import json
import sys

agent, path, seconds, build_ok = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4] == "true"
out = {"agent": agent, "seconds": round(seconds), "build_ok": build_ok,
       "turns": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "tool_calls": 0}

with open(path, encoding="utf-8", errors="replace") as f:
    for line in f:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        t = ev.get("type")
        if agent == "claude":
            if t == "assistant":
                for c in (ev.get("message") or {}).get("content") or []:
                    if c.get("type") == "tool_use":
                        out["tool_calls"] += 1
            if t == "result":
                u = ev.get("usage") or {}
                out["turns"] = ev.get("num_turns") or 0
                out["input"] = u.get("input_tokens", 0)
                out["output"] = u.get("output_tokens", 0)
                out["cache_read"] = u.get("cache_read_input_tokens", 0)
                out["cache_write"] = u.get("cache_creation_input_tokens", 0)
                out["cost_usd"] = round(ev.get("total_cost_usd") or 0, 4)
        else:
            if t == "turn_end":
                out["turns"] += 1
            if t == "tool_execution_start":
                out["tool_calls"] += 1
            if t == "message_end":
                m = ev.get("message") or {}
                if m.get("role") != "assistant":
                    continue
                u = m.get("usage") or {}
                out["input"] += u.get("input", 0)
                out["output"] += u.get("output", 0)
                out["cache_read"] += u.get("cacheRead", 0)
                out["cache_write"] += u.get("cacheWrite", 0)
                out["cost_usd"] = round(out["cost_usd"] + ((u.get("cost") or {}).get("total") or 0), 4)

print(json.dumps(out))
