"""Where the tokens go: headless jobs per stage and book, and the interactive sessions that drove them. No tokens.

    python tools/usage_report.py [--since 20261207] [--hours 5]

Jobs: from staging/_runs/<stage>-<source>-<time>/*.json (claude -p results). Sessions: from the Claude Code
transcripts of this project (~/.claude/projects/<project>/*.jsonl), one row per session and model.
Tokens = input + cache writes + cache reads + output; cache reads are listed separately because an agentic turn
re-reads the whole context. """
import json
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main():
    since = arg("--since")
    if arg("--hours"):
        since_ts = time.time() - float(arg("--hours")) * 3600
    else:
        since_ts = datetime.strptime(since, "%Y%m%d").timestamp() if since else 0
    jobs = defaultdict(lambda: [0, 0, 0, 0])  # sessions, turns, tokens, cache reads
    for d in (ROOT / "staging" / "_runs").glob("*/"):
        m = re.match(r"([a-z]+)-(.+?)-(\d{8}-\d{6})$", d.name)
        if not m or datetime.strptime(m.group(3), "%Y%m%d-%H%M%S").timestamp() < since_ts:
            continue
        for f in d.glob("*.json"):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            u = j.get("usage") or {}
            r = jobs[(m.group(1), m.group(2))]
            r[0] += 1
            r[1] += j.get("num_turns") or 0
            r[2] += sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                              "cache_read_input_tokens", "output_tokens"))
            r[3] += u.get("cache_read_input_tokens", 0)
    print(f"{'headless jobs (Sonnet)':52} {'sess':>5} {'turns':>6} {'tokens':>8} {'cacheR':>8}")
    tot = [0, 0, 0, 0]
    for (stage, sid), r in sorted(jobs.items(), key=lambda x: -x[1][2]):
        print(f"{stage + ' ' + sid:52} {r[0]:5} {r[1]:6} {r[2] / 1e6:7.2f}M {r[3] / 1e6:7.2f}M")
        tot = [a + b for a, b in zip(tot, r)]
    print(f"{'total':52} {tot[0]:5} {tot[1]:6} {tot[2] / 1e6:7.2f}M {tot[3] / 1e6:7.2f}M")

    rows = defaultdict(lambda: [0, 0, 0, 0])  # messages, tokens, cache reads, max context
    for f in PROJECT.glob("*.jsonl"):
        seen = set()
        for line in f.open(encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = r.get("message") or {}
            if r.get("type") != "assistant" or not msg.get("id") or msg["id"] in seen:
                continue
            seen.add(msg["id"])
            ts = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).timestamp() if r.get("timestamp") else 0
            if ts < since_ts:
                continue
            u = msg.get("usage") or {}
            ctx = sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            row = rows[(f.stem[:8], msg.get("model", "?"))]
            row[0] += 1
            row[1] += ctx + u.get("output_tokens", 0)
            row[2] += u.get("cache_read_input_tokens", 0)
            row[3] = max(row[3], ctx)
    print(f"\n{'interactive sessions':52} {'msgs':>5} {'maxctx':>6} {'tokens':>8} {'cacheR':>8}")
    for (sess, model), r in sorted(rows.items(), key=lambda x: -x[1][1]):
        if model.startswith("<"):
            continue
        print(f"{sess + ' ' + model:52} {r[0]:5} {r[3] / 1e3:5.0f}k {r[1] / 1e6:7.2f}M {r[2] / 1e6:7.2f}M")
    print(f"\nsince {datetime.fromtimestamp(since_ts, timezone.utc):%Y-%m-%d %H:%M} UTC")


if __name__ == "__main__":
    main()
